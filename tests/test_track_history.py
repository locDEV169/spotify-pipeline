"""Track history executes the runtime SQL against a small in-memory dataset."""

import sqlite3

import pytest

from spotify_pipeline.api import create_app
from spotify_pipeline.pipeline.gold import dashboard as gold


class HistoryConnection:
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("ATTACH DATABASE ':memory:' AS music")
        self.db.execute("CREATE TABLE music.fact_chart (chart_date TEXT, chart_type TEXT, country TEXT, track_id TEXT, rank INTEGER)")
        self.db.execute("CREATE TABLE music.dim_track (track_id TEXT, track_name TEXT)")
        self.db.execute("INSERT INTO music.dim_track VALUES ('a', 'Alpha')")
        rows = [
            ("2026-11-05", "a", 5),
            ("2026-11-12", "b", 1),
            ("2026-11-19", "a", 3),
            ("2026-11-19", "b", 2),
            ("2026-11-19", "c", 4),
            ("2026-11-26", "a", 1),
        ]
        self.db.executemany(
            "INSERT INTO music.fact_chart VALUES (?, 'weekly_top_songs', 'global', ?, ?)", rows
        )
        # Another country/type must not affect the history or available weeks.
        self.db.execute("INSERT INTO music.fact_chart VALUES ('2026-10-01', 'weekly_top_songs', 'vn', 'a', 1)")
        self.db.execute("INSERT INTO music.fact_chart VALUES ('2026-10-08', 'weekly_top_artists', 'global', 'a', 1)")
        self.closed = False

    def run(self, sql, **params):
        if sql.startswith("START TRANSACTION"):
            return []
        return self.db.execute(sql, params).fetchall()

    def close(self):
        self.closed = True
        self.db.close()


def test_history_is_as_of_selected_week_and_keeps_missing_metadata(monkeypatch, contract):
    conn = HistoryConnection()
    monkeypatch.setattr(gold, "connect_postgres", lambda: conn)
    response = create_app().test_client().get("/api/tracks/history?week=2026-11-19")
    assert response.status_code == 200
    contract("/api/tracks/history", response)
    data = response.json
    assert data["weeks"] == ["2026-11-26", "2026-11-19", "2026-11-12", "2026-11-05"]
    assert data["tracks"] == [
        {"trackId": "b", "trackName": None, "rank": 2, "bestRankInHistory": 1,
         "weeksInHistory": 2, "firstSeenInHistory": "2026-11-12", "gapWeeks": 0, "hasReentry": False},
        {"trackId": "a", "trackName": "Alpha", "rank": 3, "bestRankInHistory": 3,
         "weeksInHistory": 2, "firstSeenInHistory": "2026-11-05", "gapWeeks": 1, "hasReentry": True},
        {"trackId": "c", "trackName": None, "rank": 4, "bestRankInHistory": 4,
         "weeksInHistory": 1, "firstSeenInHistory": "2026-11-19", "gapWeeks": 0, "hasReentry": False},
    ]
    assert conn.closed


def test_history_defaults_to_latest_week(monkeypatch):
    conn = HistoryConnection()
    monkeypatch.setattr(gold, "connect_postgres", lambda: conn)
    response = create_app().test_client().get("/api/tracks/history")
    assert response.status_code == 200
    assert response.json["week"] == "2026-11-26"
    assert response.json["tracks"][0]["weeksInHistory"] == 3
    assert response.json["tracks"][0]["bestRankInHistory"] == 1
    assert conn.closed


@pytest.mark.parametrize("week, expected", [("bad", 400), ("2026-01-01", 404)])
def test_history_rejects_invalid_or_missing_weeks(monkeypatch, week, expected):
    connections = []
    def connect():
        conn = HistoryConnection()
        connections.append(conn)
        return conn
    monkeypatch.setattr(gold, "connect_postgres", connect)
    response = create_app().test_client().get("/api/tracks/history", query_string={"week": week})
    assert response.status_code == expected
    assert all(conn.closed for conn in connections)
    if expected == 400:
        assert not connections


def test_missing_calendar_week_is_not_a_reentry_gap(monkeypatch):
    conn = HistoryConnection()
    conn.db.execute("DELETE FROM music.fact_chart WHERE chart_date = '2026-11-12'")
    monkeypatch.setattr(gold, "connect_postgres", lambda: conn)
    data = create_app().test_client().get("/api/tracks/history?week=2026-11-19").json
    alpha = next(track for track in data["tracks"] if track["trackId"] == "a")
    assert alpha["weeksInHistory"] == 2
    assert alpha["gapWeeks"] == 0
    assert alpha["hasReentry"] is False
