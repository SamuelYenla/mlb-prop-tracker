"""Team-strength math for moneyline (game-winner) picks -- shared across every sport.

Two well-established sabermetric/football-analytics formulas, both originating with Bill
James, not invented for this project:

  pythagorean_win_pct(scored, allowed, exponent) -- "Pythagorean expectation": a team's
  expected win rate from its points/runs scored vs. allowed. The exponent is sport-specific
  (baseball commonly cites ~1.83 as a refinement of James' original exponent-2 version;
  football commonly cites ~2.37, a figure associated with Football Outsiders' research) --
  each sport's core.py sets its own PYTHAGOREAN_EXPONENT constant; this module has no
  opinion on which value to use.

  log5(p_a, p_b) -- converts two teams' independent win expectations into a head-to-head
  win probability for team A. Also Bill James.

Deliberately NOT included: any home-field-advantage adjustment. That's a real, well-
documented effect, but without a verified sport-specific magnitude to cite (rather than a
number pulled from memory), adding one here would be exactly the kind of fabrication this
project's hard rules forbid. Stays at 0 (neutral) in each sport's checklist.py, same stub
pattern already used for opponent_vuln/recent_form_factor -- real follow-up work, not a
per-run decision.
"""
from __future__ import annotations


def pythagorean_win_pct(scored: float, allowed: float, exponent: float) -> float:
    """Expected win rate from points/runs scored vs. allowed. Returns 0.5 if both are 0
    (no games played yet -- no signal either way, not a division-by-zero crash)."""
    if scored <= 0 and allowed <= 0:
        return 0.5
    sp = scored ** exponent
    ap = allowed ** exponent
    return sp / (sp + ap)


def log5(p_a: float, p_b: float) -> float:
    """P(team A beats team B) given each team's independent win expectation. Clamped away
    from the exact 0/1 boundary to avoid a 0/0 division when both teams are undefeated or
    winless against each other's expectation."""
    p_a = min(max(p_a, 1e-6), 1 - 1e-6)
    p_b = min(max(p_b, 1e-6), 1 - 1e-6)
    denom = p_a + p_b - 2 * p_a * p_b
    return (p_a - p_a * p_b) / denom
