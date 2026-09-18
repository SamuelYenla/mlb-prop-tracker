"""Tennis tier cutoffs, edge factor, and prop-shape flags.

Two match-level props for v1, both real, cited methodology -- no invented math (see
sports/tennis/elo.py's module docstring for the Elo methodology itself):
  `ml` (match winner) -- win probability from surface-adjusted Elo, tiered with the EXACT
    same cutoffs sports/mlb/core.py's `ml_tier` already uses (symmetric around a coin flip,
    same "underdog lands in Average/Modest and gets filtered" reasoning).
  `total_games` -- Over/Under on the match's total games, via common.normal_model on each
    player's own historical average match length (see elo.py's expected_total_games).

Both are match-level (no roster, no per-player stat, no injury gate) -- same reasoning as
every other sport's moneyline/match_result: there's no player being individually
recommended, so hard rule 1's injury gate doesn't apply (and, unlike every other sport, no
usable injury/withdrawal source was found for tennis at all -- see CLAUDE.md's Tennis
section for why per-player stat props like aces/double-faults are OUT of scope for this
build, not merely deferred casually).
"""
from __future__ import annotations

NO_THRESHOLD_PROPS = {"ml"}  # total_games keeps its N+/line-style display; ml is a 1-shot pick
TEAM_ONLY_PROPS = {"ml"}  # no separate "player" field needed -- the pick IS the player's name


def ml_tier(win_prob: float) -> str:
    """Identical cutoffs to sports/mlb/core.py's ml_tier -- same symmetric-around-a-coin-flip
    reasoning, kept consistent across every sport's win-probability-shaped pick."""
    if win_prob >= 0.70: return "Elite"
    if win_prob >= 0.60: return "Strong"
    if win_prob >= 0.53: return "Above Average"
    if win_prob >= 0.45: return "Average"
    return "Modest"


def total_games_tier(p_model: float) -> str:
    """p_model = P(actual total games clears the model's proposed threshold). Centered on
    common.normal_model's own 0.55 minimum-confidence convention, same spirit as every other
    continuous-stat prop in this project."""
    if p_model >= 0.70: return "Elite"
    if p_model >= 0.60: return "Strong"
    if p_model >= 0.55: return "Above Average"
    if p_model >= 0.50: return "Average"
    return "Modest"


TIER_FN = {"ml": ml_tier, "total_games": total_games_tier}


# ---------------- edge factor (real, not stubbed -- see soccer's core.py for the precedent) ----------------
# Same ±3 "real edge" convention as every other sport (README: "edge = model P(over) -
# vig-free book P(over) ... Treat < +3 as noise"), and the same soccer-established idea that
# a LARGE edge should only unlock Strong Play once there's enough real sample behind the
# model's own number to be plausibly competitive with the book -- otherwise a big "edge" is
# more likely thin-sample Elo noise than real mispricing. Tennis's real, available trust
# signal is each player's own Elo-rated match count from the offline build (sports/tennis/
# elo.py) -- not games-played-this-season like soccer's (tennis has no "season" the way a
# league does), but the same idea: enough REAL match history behind the rating to trust it.
TRUSTED_MATCH_COUNT = 20  # matches SURFACE_FULL_WEIGHT_MATCHES in elo.py -- the same point at
# which a player's surface-specific rating is already fully trusted over the blend fallback,
# not a separately-invented number.


def edge_factor(edge_pts: float | None, trusted: bool = False) -> int:
    if edge_pts is None:
        return 0
    if edge_pts >= 3:
        return 2 if (trusted and edge_pts >= 10) else 1
    if edge_pts <= -3:
        return -2 if (trusted and edge_pts <= -10) else -1
    return 0
