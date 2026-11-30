"""SPEC C13 — Mood segments where features_found=true (pure transforms)."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from spotify_pipeline.pipeline.gold.readers import MoodRow

MOODS = ("energetic", "tense", "chill", "sad", "unknown")


def mood_counts(rows: list[MoodRow]) -> dict[str, int]:
    """Tracks per mood label; every label is present (0 when empty)."""
    counts = dict.fromkeys(MOODS, 0)
    for row in rows:
        counts[row.mood] += 1
    return counts
