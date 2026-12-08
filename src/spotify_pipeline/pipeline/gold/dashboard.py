"""Gold read model for the dashboard API (read-only, one connection per call).

Reuses the Gold readers; the watermark is fixed server-side (weekly_top_songs /
global) and `week` is only accepted when it exists in Silver.
Audio features are exposed as the derived mood label only, never raw values.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from spotify_pipeline.analytics.mood import mood_counts
from spotify_pipeline.analytics.movers import entry_status_counts
from spotify_pipeline.db.postgres import connect_postgres
from spotify_pipeline.pipeline.gold.readers import (
    get_feature_coverage_report,
    query_feature_coverage,
    query_mood_segments,
    query_movers,
)
from spotify_pipeline.pipeline.silver.dashboard import _SQL_DIR, ChartNotFound
from spotify_pipeline.state.watermark import Watermark

_CHART_TYPE = "weekly_top_songs"
_COUNTRY = "global"


def _watermark(week: str) -> Watermark:
    return Watermark.parse(week, _CHART_TYPE, _COUNTRY)


@contextmanager
def _session(week: str | None) -> Iterator[tuple[Any, list[str], str]]:
    """READ ONLY snapshot yielding (conn, weeks newest-first, selected week)."""
    weeks_sql = (_SQL_DIR / "dashboard_available_weeks.sql").read_text(encoding="utf-8")
    conn = connect_postgres()
    try:
        conn.run("START TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        weeks = [str(row[0]) for row in conn.run(weeks_sql)]
        selected = week or (weeks[0] if weeks else None)
        if selected is None or selected not in weeks:
            raise ChartNotFound("No chart available for this week")
        yield conn, weeks, selected
    finally:
        conn.close()


def read_coverage(week: str | None) -> dict:
    with _session(week) as (conn, weeks, selected):
        report = get_feature_coverage_report(_watermark(selected), conn=conn)
    cov = report.coverage
    return {
        "week": selected,
        "weeks": weeks,
        "chartRows": cov.chart_rows if cov else 0,
        "featuresFoundRows": cov.features_found_rows if cov else 0,
        "featuresFoundPct": cov.features_found_pct if cov else None,
        "missing": [
            {"rank": m.rank, "trackId": m.track_id, "trackName": m.track_name}
            for m in report.missing
        ],
    }


def read_movers(week: str | None) -> dict:
    with _session(week) as (conn, weeks, selected):
        movers = query_movers(_watermark(selected), conn=conn)
    return {
        "week": selected,
        "weeks": weeks,
        "entryStatusCounts": entry_status_counts(movers),
        "movers": [
            {
                "trackId": m.track_id,
                "trackName": m.track_name,
                "rank": m.rank,
                "previousRank": m.prev_rank,
                "rankDelta": m.rank_delta,
                "entryStatus": m.entry_status,
            }
            for m in movers
        ],
    }


def read_mood(week: str | None) -> dict:
    with _session(week) as (conn, weeks, selected):
        wm = _watermark(selected)
        cov = query_feature_coverage(wm, conn=conn)
        mood = query_mood_segments(wm, conn=conn)
    return {
        "week": selected,
        "weeks": weeks,
        # Denominators: mood only covers tracks with features (coverage < 100%).
        "chartRows": cov.chart_rows if cov else 0,
        "featuresFoundRows": cov.features_found_rows if cov else 0,
        "counts": mood_counts(mood),
        "tracks": [
            {"trackId": r.track_id, "trackName": r.track_name, "mood": r.mood}
            for r in mood
        ],
    }


def read_mood_history() -> dict:
    # ponytail: one Gold read per week is fine for weeks accumulating 1/week;
    # switch to a single GROUP BY chart_date query if history grows past ~100 weeks.
    with _session(None) as (conn, weeks, _):
        history = []
        for week in reversed(weeks):
            wm = _watermark(week)
            cov = query_feature_coverage(wm, conn=conn)
            history.append(
                {
                    "week": week,
                    "chartRows": cov.chart_rows if cov else 0,
                    "featuresFoundRows": cov.features_found_rows if cov else 0,
                    "counts": mood_counts(query_mood_segments(wm, conn=conn)),
                }
            )
    return {"weeks": history}


def read_track_history(week: str | None) -> dict:
    sql = (_SQL_DIR / "dashboard_track_history.sql").read_text(encoding="utf-8")
    with _session(week) as (conn, weeks, selected):
        rows = conn.run(sql, week=selected)
    return {
        "week": selected,
        "weeks": weeks,
        "tracks": [
            {
                "trackId": track_id,
                "trackName": track_name,
                "rank": int(rank),
                "bestRankInHistory": int(best_rank),
                "weeksInHistory": int(count),
                "firstSeenInHistory": str(first_seen),
                "gapWeeks": int(gaps),
                "hasReentry": gaps > 0,
            }
            for track_id, track_name, rank, best_rank, count, first_seen, gaps in rows
        ],
    }
