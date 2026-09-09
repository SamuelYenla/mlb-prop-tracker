"""
CFB tier cutoffs, prop-model registry, and matchup factors.

Same honesty caveat as sports/nfl/core.py, doubled: these tier cutoffs are well-known
order-of-magnitude CFB benchmarks (a 300 yd/g passer is elite, a 120 yd/g rusher is elite,
etc. -- college skill players routinely post bigger per-game numbers than NFL players,
against a much more uneven slate of competition), not fabricated, but NOT calibrated against
a real pulled leaderboard distribution. Unlike even NFL, this project has no real CFB season
sample to calibrate against yet at all (this build happened in Week 1). Revisit once games
accumulate -- see CLAUDE.md's CFB limitations section.

Matchup factors are intentionally stubbed at 0 (neutral) for the same reason NFL's are: no
real opponent-defense data has been pulled and calibrated. recent_form_factor is likewise
stubbed -- scoring anything here would be fabricating a number this tool has no basis for
(CLAUDE.md hard rule 2's spirit).

Games-played comes from sports.cfb.espn_api.games_played_so_far() (derived from the team's
own schedule), NOT a GP stat field -- CFB's season-stats endpoint has no such field
(verified live; see espn_api.py's module docstring).
"""
from __future__ import annotations

# Game-to-game yardage variance ASSUMED as a flat fraction of the season mean -- carried over
# from NFL's own placeholder value (0.40), not independently re-derived for CFB. If anything
# CFB variance likely runs HIGHER than NFL's (uneven schedules mix blowouts against weak
# non-conference opponents with real conference games), but that's an informed guess, not a
# measurement -- don't tune this without wiring real game-log data first.
ASSUMED_YARDAGE_CV = 0.40

# ---------------- prop model registry ----------------
# "poisson" for count-shaped stats (TDs, INTs, receptions), "normal" for continuous yardage.
PROP_MODEL = {
    "pass_yds": "normal", "pass_td": "poisson", "int": "poisson",
    "rush_yds": "normal", "rush_td": "poisson",
    "rec_yds": "normal", "rec": "poisson", "rec_td": "poisson",
    "anytime_td": "poisson",
}

CONTINUOUS_PROPS = {"pass_yds", "rush_yds", "rec_yds"}
# Moneyline is a team outcome, not a player prop -- it skips PROP_MODEL/RELEVANT_POSITIONS/
# TIER_FN/threshold-search entirely (see checklist.py's evaluate_moneyline) and never goes
# through the injury gate (there's no individual player being recommended). It still needs
# the "no natural N+" template treatment anytime_td gets, plus a second flag
# (TEAM_ONLY_PROPS) since it also has no player name to display at all.
NO_THRESHOLD_PROPS = {"anytime_td", "ml"}
TEAM_ONLY_PROPS = {"ml"}

RELEVANT_POSITIONS = {"pass_yds": ("QB",), "pass_td": ("QB",), "int": ("QB",),
                       "rush_yds": ("RB", "QB", "WR"), "rush_td": ("RB", "QB", "WR"),
                       "rec_yds": ("WR", "TE", "RB"), "rec": ("WR", "TE", "RB"),
                       "rec_td": ("WR", "TE", "RB"), "anytime_td": ("RB", "WR", "TE", "QB")}

# NFL's exponent (Football Outsiders' commonly-cited 2.37) borrowed here -- CFB has no
# equivalently well-established published exponent of its own. This is explicitly
# unverified-for-CFB-specifically, the same honesty pattern used for ASSUMED_YARDAGE_CV
# above: not fabricated, but not independently derived either. See common/team_rating.py.
PYTHAGOREAN_EXPONENT = 2.37


def ml_tier(win_prob: float) -> str:
    """Buckets a team's model win probability into the same 5-tier vocabulary every other
    prop uses. Symmetric around a coin flip -- the underdog side of a game will usually land
    in Average/Modest and get filtered out by the verdict threshold, which is correct."""
    if win_prob >= 0.70: return "Elite"
    if win_prob >= 0.60: return "Strong"
    if win_prob >= 0.53: return "Above Average"
    if win_prob >= 0.45: return "Average"
    return "Modest"


# ---------------- tiers (per-game rate -> Elite/Strong/Above Average/Average/Modest) ----------------
def pass_yds_tier(yds_per_g: float) -> str:
    if yds_per_g >= 300: return "Elite"
    if yds_per_g >= 260: return "Strong"
    if yds_per_g >= 225: return "Above Average"
    if yds_per_g >= 190: return "Average"
    return "Modest"


def pass_td_tier(td_per_g: float) -> str:
    if td_per_g >= 2.6: return "Elite"
    if td_per_g >= 2.1: return "Strong"
    if td_per_g >= 1.6: return "Above Average"
    if td_per_g >= 1.1: return "Average"
    return "Modest"


def int_tier(int_per_g: float) -> str:
    if int_per_g >= 1.1: return "Elite"
    if int_per_g >= 0.8: return "Strong"
    if int_per_g >= 0.55: return "Above Average"
    if int_per_g >= 0.35: return "Average"
    return "Modest"


def rush_yds_tier(yds_per_g: float) -> str:
    if yds_per_g >= 120: return "Elite"
    if yds_per_g >= 95: return "Strong"
    if yds_per_g >= 75: return "Above Average"
    if yds_per_g >= 55: return "Average"
    return "Modest"


def rush_td_tier(td_per_g: float) -> str:
    if td_per_g >= 0.9: return "Elite"
    if td_per_g >= 0.65: return "Strong"
    if td_per_g >= 0.45: return "Above Average"
    if td_per_g >= 0.25: return "Average"
    return "Modest"


def rec_yds_tier(yds_per_g: float) -> str:
    if yds_per_g >= 90: return "Elite"
    if yds_per_g >= 72: return "Strong"
    if yds_per_g >= 55: return "Above Average"
    if yds_per_g >= 38: return "Average"
    return "Modest"


def rec_tier(rec_per_g: float) -> str:
    if rec_per_g >= 6.5: return "Elite"
    if rec_per_g >= 5.5: return "Strong"
    if rec_per_g >= 4.3: return "Above Average"
    if rec_per_g >= 3.2: return "Average"
    return "Modest"


def rec_td_tier(td_per_g: float) -> str:
    if td_per_g >= 0.7: return "Elite"
    if td_per_g >= 0.5: return "Strong"
    if td_per_g >= 0.35: return "Above Average"
    if td_per_g >= 0.2: return "Average"
    return "Modest"


def anytime_td_tier(combined_td_per_g: float) -> str:
    if combined_td_per_g >= 0.95: return "Elite"
    if combined_td_per_g >= 0.65: return "Strong"
    if combined_td_per_g >= 0.45: return "Above Average"
    if combined_td_per_g >= 0.3: return "Average"
    return "Modest"


TIER_FN = {
    "pass_yds": pass_yds_tier, "pass_td": pass_td_tier, "int": int_tier,
    "rush_yds": rush_yds_tier, "rush_td": rush_td_tier,
    "rec_yds": rec_yds_tier, "rec": rec_tier, "rec_td": rec_td_tier,
    "anytime_td": anytime_td_tier,
}


# ---------------- matchup factors (stubbed neutral -- see module docstring) ----------------
def opponent_vuln(opp_team: str, prop_key: str) -> int:
    return 0


def recent_form_factor(game_log, prop_key: str, season_rate_per_g: float) -> int:
    return 0
