"""Poisson-distribution math for count-shaped stats (hits, HRs, TDs, receptions, ...).

Shared across sports: any low-count, non-negative-integer stat with a roughly constant
per-game rate is reasonably modeled as Poisson. Continuous stats (e.g. NFL yardage) use
common/normal_model.py instead.
"""
from __future__ import annotations

import math


def poisson_p_at_least(lam: float, n: int) -> float:
    if lam <= 0:
        return 0.0
    cdf = sum(math.exp(-lam) * lam ** k / math.factorial(k) for k in range(n))
    return max(0.0, 1.0 - cdf)


def best_threshold(lam: float, min_conf: float = 0.55, max_n: int = 4) -> tuple[int, float] | None:
    """Highest N such that P(X >= N) >= min_conf. None if even 1+ doesn't clear."""
    best = None
    for n in range(1, max_n + 1):
        p = poisson_p_at_least(lam, n)
        if p >= min_conf:
            best = (n, p)
        else:
            break
    return best


def model_over_prob(lam: float, line: float) -> float:
    """P(X > line) for a half-point line, e.g. line 1.5 -> P(X >= 2)."""
    n = math.floor(line) + 1
    return poisson_p_at_least(lam, n)


def edge(lam: float, line: float, fair_over_prob: float | None) -> dict:
    """Model probability vs. vig-free book probability, in percentage points."""
    p_model = model_over_prob(lam, line)
    if fair_over_prob is None:
        return {"line": line, "p_model": p_model, "p_book": None, "edge_pts": None}
    return {"line": line, "p_model": p_model, "p_book": fair_over_prob,
            "edge_pts": round((p_model - fair_over_prob) * 100, 1)}
