"""
MLB tier cutoffs and matchup-factor functions. Every threshold here was calibrated
against real 2026 leaderboard distributions during the original build and is kept fixed
so runs stay comparable.

Verdict rubric (all hitter props):
  Base score from tier: Elite +2, Strong +1, Above Average 0, Average -1, Modest -2
  + Platoon (+1 opposite-handed / switch, -1 same-handed)
  + Pitcher vulnerability (+1 hittable, 0 middling, -1 quality)
  + Park (-1/0/+1)  + Weather (-1/0/+1)  + Recent form (-1/0/+1, optional)
  Total >= 4 Strong Play | 1..3 Consider | <= 0 Pass  (common.scoring.verdict)
  Injury gate runs BEFORE any of this and hard-blocks.

HR note: the fixed 55% Poisson confidence bar is right for Hits / H+R+RBI / RBI but too
strict for home runs (even elite bats sit ~20-30% per game), so the HR category reports
the season-baseline Poisson probability and relies on the matchup verdict rather than a
"clears 55%" threshold.
"""
from __future__ import annotations

# Moneyline is a team outcome, not a hitter/pitcher prop -- no natural "N+" (same treatment
# anytime_td gets in sports/nfl/core.py) and no player name to display at all (TEAM_ONLY_PROPS,
# a second flag beyond NO_THRESHOLD_PROPS -- see checklist.py's evaluate_moneyline and
# CLAUDE.md's Moneyline section for why it also skips the injury gate).
NO_THRESHOLD_PROPS = {"ml"}
TEAM_ONLY_PROPS = {"ml"}

# Bill James' Pythagorean expectation exponent commonly cited for baseball -- a refinement of
# James' original exponent-2 version. See common/team_rating.py's module docstring.
PYTHAGOREAN_EXPONENT = 1.83


def ml_tier(win_prob: float) -> str:
    """Buckets a team's model win probability into the same 5-tier vocabulary every other
    prop uses. Symmetric around a coin flip -- the underdog side of a game will usually land
    in Average/Modest and get filtered out by the verdict threshold, which is correct."""
    if win_prob >= 0.70: return "Elite"
    if win_prob >= 0.60: return "Strong"
    if win_prob >= 0.53: return "Above Average"
    if win_prob >= 0.45: return "Average"
    return "Modest"


# ---------------- tiers ----------------
def hr_tier(ab_per_hr: float | None) -> str:
    if ab_per_hr is None or ab_per_hr <= 0:
        return "Modest"
    if ab_per_hr <= 15: return "Elite"
    if ab_per_hr <= 19: return "Strong"
    if ab_per_hr <= 24: return "Above Average"
    if ab_per_hr <= 30: return "Average"
    return "Modest"


def hits_tier(h_per_g: float) -> str:
    if h_per_g >= 1.10: return "Elite"
    if h_per_g >= 0.98: return "Strong"
    if h_per_g >= 0.88: return "Above Average"
    if h_per_g >= 0.78: return "Average"
    return "Modest"


def hrr_tier(hrr_per_g: float) -> str:
    if hrr_per_g >= 2.35: return "Elite"
    if hrr_per_g >= 2.10: return "Strong"
    if hrr_per_g >= 1.90: return "Above Average"
    if hrr_per_g >= 1.70: return "Average"
    return "Modest"


def rbi_tier(rbi_per_g: float) -> str:
    # RBI is teammate-dependent and lower-frequency; calibrated one notch below Hits.
    if rbi_per_g >= 0.75: return "Elite"
    if rbi_per_g >= 0.62: return "Strong"
    if rbi_per_g >= 0.50: return "Above Average"
    if rbi_per_g >= 0.40: return "Average"
    return "Modest"


def k_tier(k_per_start: float) -> str:
    if k_per_start >= 7.5: return "Elite"
    if k_per_start >= 6.5: return "Strong"
    if k_per_start >= 5.5: return "Above Average"
    if k_per_start >= 4.5: return "Average"
    return "Modest"


# ---------------- factors ----------------
def platoon_factor(bats: str | None, opp_throws: str | None) -> int:
    if not bats or not opp_throws:
        return 0
    if bats == "S":
        return 1
    return 1 if bats != opp_throws else -1


LEAGUE_AVG_ERA = 4.16  # 2026 league average from the pitching leaderboard pull


def pitcher_vuln_from_era(era: float | None, hittable_margin: float = 0.35) -> int:
    """+1 if ERA is meaningfully above league average, -1 if meaningfully below, else 0."""
    if era is None:
        return 0
    if era >= LEAGUE_AVG_ERA + hittable_margin:
        return 1
    if era <= LEAGUE_AVG_ERA - hittable_margin:
        return -1
    return 0


def opp_k_vuln_from_team_k_pct(k_pct: float | None) -> int:
    if k_pct is None:
        return 0
    if k_pct >= 23.0: return 1
    if k_pct >= 20.0: return 0
    return -1


_LOG_KEY = {"hits": "H", "hr": "HR", "rbi": "RBI", "h": "H"}


def recent_form_factor(game_log: list[dict], stat: str, season_rate_per_g: float, last_n: int = 10) -> int:
    """Compare last-N per-game rate to season rate: +1 if >=125%, -1 if <=75%, else 0."""
    if not game_log or season_rate_per_g <= 0:
        return 0
    recent = game_log[-last_n:]
    if len(recent) < 5:
        return 0
    if stat == "hrr":
        total = sum(g.get("H", 0) + g.get("R", 0) + g.get("RBI", 0) for g in recent)
    else:
        key = _LOG_KEY.get(stat.lower(), stat.upper())
        total = sum(g.get(key, 0) for g in recent)
    rate = total / len(recent)
    ratio = rate / season_rate_per_g
    if ratio >= 1.25: return 1
    if ratio <= 0.75: return -1
    return 0
