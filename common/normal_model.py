"""Normal-distribution math for continuous stats (NFL passing/rushing/receiving yards, ...).

Unlike a count stat (see common/poisson.py), yardage has no natural "N+" the tool can
invent -- real yardage props are anchored to a line. This still gives sports a way to
propose their own threshold at a target confidence when no book line is available, the
continuous analog of poisson.best_threshold.
"""
from __future__ import annotations

import math


def _norm_cdf(x: float, mean: float, sd: float) -> float:
    if sd <= 0:
        return 1.0 if x < mean else 0.0
    return 0.5 * (1 + math.erf((x - mean) / (sd * math.sqrt(2))))


def p_over(mean: float, sd: float, line: float) -> float:
    """P(X > line) assuming X ~ Normal(mean, sd)."""
    return 1.0 - _norm_cdf(line, mean, sd)


def best_threshold_continuous(mean: float, sd: float, min_conf: float = 0.55,
                               round_to: float = 0.5) -> tuple[float, float] | None:
    """Highest value X (rounded to round_to) such that P(actual >= X) >= min_conf.

    Bisects on p_over rather than inverting the CDF directly -- keeps this stdlib-only,
    consistent with the Poisson math never reaching for scipy.
    """
    if sd <= 0 or mean <= 0:
        return None
    lo, hi = max(0.0, mean - 4 * sd), mean + 4 * sd
    for _ in range(60):
        mid = (lo + hi) / 2
        if p_over(mean, sd, mid) >= min_conf:
            lo = mid
        else:
            hi = mid
    x = round(lo / round_to) * round_to
    p = p_over(mean, sd, x)
    if p < min_conf:
        x -= round_to
        p = p_over(mean, sd, x)
    if x <= 0:
        return None
    return (x, p)


def edge_normal(mean: float, sd: float, line: float, fair_over_prob: float | None) -> dict:
    """Model probability vs. vig-free book probability, in percentage points -- the
    continuous-stat sibling of common.poisson.edge."""
    p_model = p_over(mean, sd, line)
    if fair_over_prob is None:
        return {"line": line, "p_model": p_model, "p_book": None, "edge_pts": None}
    return {"line": line, "p_model": p_model, "p_book": fair_over_prob,
            "edge_pts": round((p_model - fair_over_prob) * 100, 1)}
