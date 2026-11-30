"""SPEC C13 — Coverage / summary report from Gold (CLI `run --report`)."""

from __future__ import annotations

from typing import Any

from spotify_pipeline.analytics.mood import mood_counts
from spotify_pipeline.analytics.movers import (
    entry_status_counts,
    movers_with_delta,
    top_movers,
)
from spotify_pipeline.db.postgres import connect_postgres
from spotify_pipeline.pipeline.gold.readers import (
    get_feature_coverage_report,
    query_mood_segments,
    query_movers,
    query_popularity_feature_pairs,
)
from spotify_pipeline.state.watermark import Watermark

_STALE_SQL = """
SELECT silver_stale FROM music.ops_pipeline_health
WHERE chart_date = CAST(:chart_date AS date)
  AND chart_type = :chart_type AND country = :country
"""


def _fmt_movers(rows: list[Any]) -> str:
    return ", ".join(f"#{m.rank} {m.track_name or m.track_id} ({m.rank_delta:+d})" for m in rows) or "none"


def render_report(watermark: Watermark, *, conn: Any | None = None) -> list[str]:
    """Read Gold for one watermark and return printable lines (no API calls)."""
    owns = conn is None
    db = conn or connect_postgres()
    try:
        report = get_feature_coverage_report(watermark, conn=db)
        movers = query_movers(watermark, conn=db)
        mood = query_mood_segments(watermark, conn=db)
        popularity = query_popularity_feature_pairs(watermark, conn=db)
        chart_date, chart_type, country = watermark.as_tuple()
        stale = db.run(
            _STALE_SQL, chart_date=chart_date, chart_type=chart_type, country=country
        )
    finally:
        if owns:
            db.close()

    cov = report.coverage
    lines = [f"Gold report {chart_type}/{country} @ {chart_date}"]
    if cov is None:
        lines.append("coverage: none (no Silver rows for this watermark)")
    else:
        lines.append(
            f"coverage: {cov.features_found_rows}/{cov.chart_rows} "
            f"features found ({cov.features_found_pct}%)"
        )
    if report.missing:
        lines.append(
            "missing features: "
            + ", ".join(f"#{m.rank} {m.track_name or m.track_id}" for m in report.missing)
        )
    climbers, fallers = top_movers(movers)
    lines.append(
        f"movers: {movers_with_delta(movers)} with rank_delta; "
        f"entry_status={entry_status_counts(movers)}"
    )
    lines.append(f"  climbers: {_fmt_movers(climbers)}")
    lines.append(f"  fallers: {_fmt_movers(fallers)}")
    lines.append(f"mood (features_found only): {mood_counts(mood)}")
    lines.append(
        f"popularity: skipped ({popularity.reason})"
        if popularity.skipped
        else f"popularity: {len(popularity.rows)} pairs"
    )
    if not stale:
        lines.append("WARN: no Bronze for this watermark; Gold may be empty")
    elif stale[0][0]:
        lines.append("WARN: Silver is older than the latest Bronze; run build-silver for fresh Gold")
    return lines
