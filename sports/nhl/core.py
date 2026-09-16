"""
NHL tier cutoffs, prop-model registry, and matchup factors.

IMPORTANT, same honesty as NFL's/CFB's first builds: these tier cutoffs are NOT calibrated
against a real pulled leaderboard distribution -- they're well-known, order-of-magnitude
per-game NHL benchmarks (a 1.0+ pts/g full-season pace is a true star, a 30+ shots-against
workload is a clear starter's goalie job), not fabricated, but also not verified the rigorous
way MLB's were. Worse than NFL's original situation, closer to CFB's: as of this build
(2026-09-15) the 2026-27 season hasn't started at all (standings/now redirects to a
2026-04-17 date -- the END of last season, not a current one) -- `get_club_stats` falls back
to the last completed season (NHL_SEASON env var) until 2026-27 games accumulate. Recalibrate
once they do.

Matchup/recent-form factors are stubbed at 0 (neutral), same posture as CFB's -- no NHL
analog to nflverse's per-play EPA data has been identified or scoped in this build. Real,
separate follow-up work, not attempted here.

Every prop here is count-shaped (goals, assists, points, shots, blocked shots, power-play
points, saves) -- unlike NFL/CFB, hockey has no yardage-style continuous stat, so there is no
`normal`/`CONTINUOUS_PROPS`/assumed-variance concept at all in this module. One fewer model
family than NFL/CFB carry, a real simplification, not an oversight.
"""
from __future__ import annotations

# ---------------- prop model registry ----------------
# Everything here is "poisson" -- see module docstring.
PROP_MODEL = {
    "goals": "poisson", "assists": "poisson", "points": "poisson",
    "shots_on_goal": "poisson", "blocked_shots": "poisson", "power_play_points": "poisson",
    "goalscorer": "poisson", "saves": "poisson",
}

# goalscorer has no natural "N+" (it's "scored at least once", n=1, threshold hidden -- same
# shape as NFL's anytime_td / soccer's goalscorer). ml/goal_method are team-/match-level, not
# a player prop at all -- ml skips PROP_MODEL/RELEVANT_POSITIONS/TIER_FN entirely (see
# checklist.py's evaluate_moneyline) and never goes through the injury gate. goal_method
# keeps the team:player display slot with `player` holding the shot-type label (same
# reasoning soccer's correct_score isn't in TEAM_ONLY_PROPS either -- there IS an
# interesting "player" field here, just not a person).
NO_THRESHOLD_PROPS = {"goalscorer", "ml", "goal_method"}
TEAM_ONLY_PROPS = {"ml"}

# Uniform across F and D for every skater prop -- deliberately NOT a per-prop position
# restriction table like NFL's (QB-only pass_yds, etc.). A defenseman scoring goals/points
# is normal hockey, just lower-rate on average -- the tier function discounts that on its
# own; a position filter here would incorrectly exclude real, common defenseman production.
RELEVANT_POSITIONS = {
    "goals": ("F", "D"), "assists": ("F", "D"), "points": ("F", "D"),
    "shots_on_goal": ("F", "D"), "blocked_shots": ("F", "D"),
    "power_play_points": ("F", "D"), "goalscorer": ("F", "D"),
}  # Goalies never appear here -- they get their own evaluate_goalies, not a RELEVANT_POSITIONS
# entry, same reasoning MLB's hitter-only table never includes pitchers.

# Football Outsiders' NFL exponent, borrowed as an explicit placeholder -- NO independently
# verified/cited hockey-specific Pythagorean exponent was found during this build. A real
# published hockey-specific value (sabermetric literature does have one, sometimes called a
# "Point Pythagorean") should replace this once found and cited -- don't invent a decimal
# without a source, same hard rule that governs every other borrowed constant in this project.
PYTHAGOREAN_EXPONENT = 2.37


def ml_tier(win_prob: float) -> str:
    """Same win-probability bucketing every other sport's ml_tier uses -- sport-agnostic
    math, copied verbatim."""
    if win_prob >= 0.70: return "Elite"
    if win_prob >= 0.60: return "Strong"
    if win_prob >= 0.53: return "Above Average"
    if win_prob >= 0.45: return "Average"
    return "Modest"


# ---------------- tiers (per-game rate -> Elite/Strong/Above Average/Average/Modest) ----------------
def goals_tier(goals_per_g: float) -> str:
    if goals_per_g >= 0.50: return "Elite"
    if goals_per_g >= 0.37: return "Strong"
    if goals_per_g >= 0.24: return "Above Average"
    if goals_per_g >= 0.15: return "Average"
    return "Modest"


def assists_tier(assists_per_g: float) -> str:
    if assists_per_g >= 0.60: return "Elite"
    if assists_per_g >= 0.45: return "Strong"
    if assists_per_g >= 0.30: return "Above Average"
    if assists_per_g >= 0.18: return "Average"
    return "Modest"


def points_tier(points_per_g: float) -> str:
    if points_per_g >= 1.00: return "Elite"
    if points_per_g >= 0.75: return "Strong"
    if points_per_g >= 0.55: return "Above Average"
    if points_per_g >= 0.35: return "Average"
    return "Modest"


def shots_tier(shots_per_g: float) -> str:
    if shots_per_g >= 3.5: return "Elite"
    if shots_per_g >= 2.8: return "Strong"
    if shots_per_g >= 2.2: return "Above Average"
    if shots_per_g >= 1.6: return "Average"
    return "Modest"


def blocked_shots_tier(blocked_per_g: float) -> str:
    if blocked_per_g >= 1.8: return "Elite"
    if blocked_per_g >= 1.3: return "Strong"
    if blocked_per_g >= 0.9: return "Above Average"
    if blocked_per_g >= 0.5: return "Average"
    return "Modest"


def power_play_points_tier(pp_points_per_g: float) -> str:
    if pp_points_per_g >= 0.35: return "Elite"
    if pp_points_per_g >= 0.25: return "Strong"
    if pp_points_per_g >= 0.15: return "Above Average"
    if pp_points_per_g >= 0.08: return "Average"
    return "Modest"


def saves_tier(saves_per_start: float) -> str:
    if saves_per_start >= 30: return "Elite"
    if saves_per_start >= 26: return "Strong"
    if saves_per_start >= 22: return "Above Average"
    if saves_per_start >= 18: return "Average"
    return "Modest"


TIER_FN = {
    "goals": goals_tier, "assists": assists_tier, "points": points_tier,
    "shots_on_goal": shots_tier, "blocked_shots": blocked_shots_tier,
    "power_play_points": power_play_points_tier,
    "goalscorer": goals_tier,  # same underlying goals-per-game rate, just Yes/No-shaped
    "saves": saves_tier,
}


# ---------------- Goal Method (real shotType field -- see nhl_api.py, zero NLP/text-classification risk) ----------------
def goal_method_probs(counts: dict[str, int]) -> dict[str, float] | None:
    """Pure tally -> probability, offline-testable. counts: {shot_type: n} pooled from real
    recent games (checklist.py's Bundle.league_goal_shot_type_counts). None if the sample is
    empty -- never fabricate a distribution with zero real goals behind it. Open-ended over
    whatever shot types actually appeared -- no fixed category list, since nhl_api.py's real
    observed values (wrist/slap/snap/deflected, and plausibly more not yet seen) aren't a
    closed set this module should hardcode."""
    total = sum(counts.values())
    if total <= 0:
        return None
    return {k: v / total for k, v in counts.items()}


def goal_method_tier(prob: float) -> str:
    # Same shape as soccer's goal_method_tier -- a "how far this category's real share sits
    # above/below a no-strong-lean baseline" scale, not recalibrated per shot type (the
    # whole point of reporting them side by side is showing which one THIS sample favors).
    if prob >= 0.45: return "Elite"
    if prob >= 0.32: return "Strong"
    if prob >= 0.22: return "Above Average"
    if prob >= 0.14: return "Average"
    return "Modest"


# ---------------- matchup factors (stubbed at 0, CFB's posture -- see module docstring) ----------------
def opponent_vuln(opp_team: str, prop_key: str) -> int:
    return 0


def recent_form_factor(game_log, prop_key: str, season_rate_per_g: float) -> int:
    return 0
