"""SPEC C13 — Rank delta movers from Gold (pure transforms over MoverRow)."""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # runtime import would cycle: pipeline.gold.build uses this module
    from spotify_pipeline.pipeline.gold.readers import MoverRow


def movers_with_delta(movers: list[MoverRow]) -> int:
    """Rows that have a rank_delta (new/re-entry rows do not)."""
    return sum(1 for m in movers if m.rank_delta is not None)


def entry_status_counts(movers: list[MoverRow]) -> dict[str, int]:
    """Count rows per raw Charts entry_status; a missing value is keyed "null"."""
    return dict(Counter(m.entry_status or "null" for m in movers))


def top_movers(
    movers: list[MoverRow], n: int = 5
) -> tuple[list[MoverRow], list[MoverRow]]:
    """(climbers, fallers): largest positive / negative rank_delta first."""
    moved = [m for m in movers if m.rank_delta]
    climbers = sorted(
        (m for m in moved if m.rank_delta > 0), key=lambda m: -m.rank_delta
    )
    fallers = sorted((m for m in moved if m.rank_delta < 0), key=lambda m: m.rank_delta)
    return climbers[:n], fallers[:n]
