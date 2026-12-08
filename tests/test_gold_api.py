"""Gold dashboard routes, analytics helpers and run --report (no network, no DB)."""

from datetime import date

import pytest
from flask import request

from spotify_pipeline.analytics import summary
from spotify_pipeline.analytics.mood import mood_counts
from spotify_pipeline.analytics.movers import top_movers
from spotify_pipeline.api import create_app
from spotify_pipeline.pipeline.gold import dashboard as gold
from spotify_pipeline.pipeline.gold.readers import (
    FeatureCoverageReport,
    FeatureCoverageResult,
    MissingFeatureRow,
    MoodRow,
    MoverRow,
    PopularityFeatureResult,
)
from spotify_pipeline.state.watermark import Watermark

WEEKS = (date(2026, 11, 19), date(2026, 11, 12))


class Conn:
    def __init__(self, rows=()):
        self.rows = rows
        self.closed = False
        self.calls = []

    def run(self, sql, **params):
        self.calls.append(sql)
        return [(d,) for d in WEEKS] if "DISTINCT chart_date" in sql else self.rows

    def close(self):
        self.closed = True


def _cov(week="2026-11-19", rows=50, found=32):
    return FeatureCoverageResult(
        watermark=(week, "weekly_top_songs", "global"),
        chart_rows=rows,
        features_found_rows=found,
        features_found_pct=round(100 * found / rows, 2),
    )


def _mood(track_id, energy, valence, mood):
    return MoodRow(track_id, track_id.upper(), energy, valence, 100.0, "reccobeats", mood)


@pytest.fixture
def conn(monkeypatch):
    c = Conn()
    monkeypatch.setattr(gold, "connect_postgres", lambda: c)
    return c


@pytest.fixture
def client(openapi_spec, contract):
    """Test client that checks every documented response against the OpenAPI spec."""
    app = create_app()
    app.testing = True

    @app.after_request
    def validate_contract(response):
        if request.path in openapi_spec["paths"] and response.status_code != 304:
            contract(request.path, response)
        return response

    return app.test_client()


GOLD_ROUTES = ["/api/coverage", "/api/movers", "/api/mood", "/api/tracks/history"]


@pytest.mark.parametrize("route", GOLD_ROUTES)
@pytest.mark.parametrize("week", ["nope", "2026-02-30", "20261112", "2026-11-12' OR 1=1"])
def test_invalid_week_never_opens_db(client, monkeypatch, route, week):
    monkeypatch.setattr(gold, "connect_postgres", lambda: pytest.fail("validate first"))
    assert client.get(route, query_string={"week": week}).status_code == 400


@pytest.mark.parametrize("route", [*GOLD_ROUTES, "/api/mood/history"])
def test_empty_storage_is_404(client, monkeypatch, route):
    empty = Conn()
    empty.run = lambda sql, **params: []
    monkeypatch.setattr(gold, "connect_postgres", lambda: empty)
    assert client.get(route).status_code == 404
    assert empty.closed


@pytest.mark.parametrize("route", GOLD_ROUTES)
def test_unavailable_week_is_404_and_closes_connection(client, conn, route):
    assert client.get(route, query_string={"week": "2026-01-01"}).status_code == 404
    assert conn.closed
    assert "READ ONLY" in conn.calls[0]


def test_coverage(client, conn, monkeypatch):
    report = FeatureCoverageReport(
        coverage=_cov(), missing=[MissingFeatureRow(1, "t1", "One", False)]
    )
    monkeypatch.setattr(gold, "get_feature_coverage_report", lambda wm, conn: report)
    data = client.get("/api/coverage").json
    assert data["week"] == "2026-11-19"
    assert data["featuresFoundPct"] == 64.0
    assert data["missing"] == [{"rank": 1, "trackId": "t1", "trackName": "One"}]
    assert "status" not in data  # coverage 80/50 rule is deferred
    assert conn.closed


def test_movers_keep_new_entry_with_null_delta(client, conn, monkeypatch):
    movers = [
        MoverRow("a", "A", 1, 2, 1, None, "MOVED_UP"),
        MoverRow("b", "B", 2, None, None, None, "NEW_ENTRY"),  # assumed value
    ]
    monkeypatch.setattr(gold, "query_movers", lambda wm, conn: movers)
    data = client.get("/api/movers?week=2026-11-12").json
    assert data["week"] == "2026-11-12"
    assert data["entryStatusCounts"] == {"MOVED_UP": 1, "NEW_ENTRY": 1}
    assert data["movers"][1] == {
        "trackId": "b", "trackName": "B", "rank": 2,
        "previousRank": None, "rankDelta": None, "entryStatus": "NEW_ENTRY",
    }


def test_mood_exposes_labels_only(client, conn, monkeypatch):
    monkeypatch.setattr(gold, "query_feature_coverage", lambda wm, conn: _cov())
    monkeypatch.setattr(
        gold, "query_mood_segments", lambda wm, conn: [_mood("a", 0.9, 0.8, "energetic")]
    )
    data = client.get("/api/mood").json
    assert data["counts"] == {"energetic": 1, "tense": 0, "chill": 0, "sad": 0, "unknown": 0}
    assert data["tracks"] == [{"trackId": "a", "trackName": "A", "mood": "energetic"}]
    assert (data["chartRows"], data["featuresFoundRows"]) == (50, 32)


def test_mood_history_is_oldest_first_with_denominators(client, conn, monkeypatch):
    monkeypatch.setattr(
        gold, "query_feature_coverage", lambda wm, conn: _cov(wm.chart_date, 50, 30)
    )
    monkeypatch.setattr(
        gold, "query_mood_segments", lambda wm, conn: [_mood("a", 0.1, 0.1, "sad")]
    )
    weeks = client.get("/api/mood/history").json["weeks"]
    assert [w["week"] for w in weeks] == ["2026-11-12", "2026-11-19"]
    assert weeks[0]["counts"]["sad"] == 1 and weeks[0]["featuresFoundRows"] == 30


def test_db_error_is_generic_503(client, monkeypatch):
    def boom():
        raise RuntimeError("postgresql://user:secret@host")

    monkeypatch.setattr(gold, "connect_postgres", boom)
    response = client.get("/api/movers")
    assert response.status_code == 503
    assert b"secret" not in response.data


def test_headers_etag_and_json_404(client):
    first = client.get("/api/health")
    assert first.headers["X-Content-Type-Options"] == "nosniff"
    assert "max-age" in first.headers["Cache-Control"]
    again = client.get("/api/health", headers={"If-None-Match": first.headers["ETag"]})
    assert again.status_code == 304
    missing = client.get("/api/nope")
    assert missing.status_code == 404 and missing.json == {"error": "Not found"}


def test_top_movers_and_mood_counts():
    rows = [
        MoverRow("a", "A", 1, 5, 4, None, "MOVED_UP"),
        MoverRow("b", "B", 9, 3, -6, None, "MOVED_DOWN"),
        MoverRow("c", "C", 4, None, None, None, "NEW_ENTRY"),
    ]
    climbers, fallers = top_movers(rows)
    assert [m.track_id for m in climbers] == ["a"]
    assert [m.track_id for m in fallers] == ["b"]
    assert mood_counts([_mood("a", 0.1, 0.1, "sad")])["sad"] == 1


@pytest.mark.parametrize("stale_rows, warn", [([(True,)], "older than"), ([], "no Bronze")])
def test_render_report_warns_when_silver_stale(monkeypatch, stale_rows, warn):
    wm = Watermark.parse("2026-11-19", "weekly_top_songs", "global")
    monkeypatch.setattr(
        summary, "get_feature_coverage_report",
        lambda w, conn: FeatureCoverageReport(coverage=_cov(), missing=[]),
    )
    monkeypatch.setattr(summary, "query_movers", lambda w, conn: [])
    monkeypatch.setattr(summary, "query_mood_segments", lambda w, conn: [])
    monkeypatch.setattr(
        summary, "query_popularity_feature_pairs",
        lambda w, conn: PopularityFeatureResult(rows=[], skipped=True, reason="none"),
    )
    lines = summary.render_report(wm, conn=Conn(rows=stale_rows))
    assert any("coverage: 32/50" in line for line in lines)
    assert any(line.startswith("WARN") and warn in line for line in lines)
