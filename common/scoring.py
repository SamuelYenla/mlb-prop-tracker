"""The tier -> verdict scoring combiner, shared across every sport.

Each sport supplies its own tier functions (stat -> Elite/Strong/.../Modest) and its own
matchup-factor functions (platoon, opponent vulnerability, park, weather, form, ...); this
module just sums a tier's base score with however many factors a sport passes in and maps
the total to a verdict bucket.
"""
from __future__ import annotations

TIER_SCORE = {"Elite": 2, "Strong": 1, "Above Average": 0, "Average": -1, "Modest": -2}


def verdict(total: int) -> str:
    if total >= 4:
        return "Strong Play"
    if total >= 1:
        return "Consider"
    return "Pass"


def score(tier: str, *factors: int) -> tuple[int, str]:
    total = TIER_SCORE[tier] + sum(factors)
    return total, verdict(total)
