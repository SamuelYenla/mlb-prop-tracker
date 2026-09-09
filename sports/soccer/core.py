"""
Soccer's shared goal-expectancy model, per-player tier cutoffs, and prop-shape flags.

**Methodology**: independent-Poisson attack/defense goal model (a standard, widely-used
introductory football-analytics technique, lineage traced to Maher 1982 -- real, not
invented for this project). Each team's attack strength = its goals-for/game divided by the
league-average goals-for/game; defense strength = its goals-against/game divided by the
league-average goals-against/game. A team's expected goals in a given match = league-average
goals/game x its attack strength x the opponent's defense strength. Each team's goal count
in that match is then modeled as an independent Poisson variable with that expected value.
ONE shared model (`goal_grid` below) feeds match_result (3-way), btts, and correct_score;
per-player goalscorer/goals/assists/shots props reuse `common.poisson` directly, unaffected
by any of this -- same Yes/No and N+ pattern every other sport's Poisson props already use.

**Documented simplifications** (same honesty pattern as CFB's borrowed Pythagorean exponent /
NFL's ASSUMED_YARDAGE_CV -- real, not fabricated, explicit follow-up work):
  - No home/away split. One flat league-average goals/game feeds both teams' expected-goals
    calc, not separate home-average/away-average numbers. Home-field advantage is real and
    known to matter in soccer specifically, but splitting it out needs home/away-scoped
    standings data this build doesn't pull.
  - No Dixon-Coles low-score correlation correction. A well-known refinement to the plain
    independent-Poisson model, adjusting 0-0/1-0/0-1/1-1 probabilities for a real observed
    correlation plain independence doesn't capture. Requires fitting a correlation
    parameter across a full season of results -- real follow-up work, not attempted here.

Tier cutoffs throughout (both the per-player rate tiers and the match-probability tiers)
are calibrated against this model's OWN natural output distribution (e.g. two exactly
league-average teams produce a ~37%/26%/37% home/draw/away split and a ~53% BTTS
probability -- computed and verified during this build, not guessed), not against a real
pulled leaderboard the way MLB's are -- same "provisional, revisit once real data
accumulates" honesty as every other sport's first-build cutoffs.
"""
from __future__ import annotations

import math

from common.poisson import poisson_p_at_least

MAX_GOALS = 6  # grid cap -- P(7+ goals either side) is negligible for any realistic strength

# Match-level props have no player and no injury gate (same reasoning as every other sport's
# moneyline/anytime_td: there's no individual being recommended). NO_THRESHOLD_PROPS covers
# match_result/btts/goalscorer/correct_score/ml (none has a natural "N+" -- correct_score's
# `n` is always hardcoded to 1 and would render a meaningless "1+" in front of a scoreline
# like "3-0" if left out of this set, verified live and fixed). TEAM_ONLY_PROPS covers
# match_result/btts/ml specifically (no player name at all); correct_score keeps the ordinary
# team:player slot with `player` holding the scoreline itself (e.g. "3-0") since it's not a
# team-only pick -- each entry is one specific scoreline, not a team.
# "ml" is a pure alias of match_result -- see checklist.py's evaluate_match_props docstring
# note: same 3-way Home/Draw/Away entries, exposed under the `ml` prop key too so `--props ml`
# works the same way it does for MLB/NFL/CFB. No separate model, no separate tier function.
NO_THRESHOLD_PROPS = {"match_result", "btts", "goalscorer", "correct_score", "ml"}
TEAM_ONLY_PROPS = {"match_result", "btts", "ml"}

RELEVANT_POSITIONS = {
    "goals": ("F", "M"), "assists": ("F", "M", "D"), "shots": ("F", "M"),
    "goalscorer": ("F", "M", "D"),
}  # Goalkeepers excluded from every goal/assist/shot prop -- standard betting convention.


# ---------------- shared goal-expectancy model ----------------
def _poisson_pmf(lam: float, k: int) -> float:
    if lam <= 0:
        return 1.0 if k == 0 else 0.0
    return math.exp(-lam) * lam ** k / math.factorial(k)


def league_averages(standings: dict[str, dict]) -> tuple[float, float]:
    """-> (avg_goals_for_per_game, avg_goals_against_per_game) across every team with at
    least one game played. Kept as two separate averages (not assumed equal) since a
    partial-season snapshot -- teams with different games-played counts -- can make them
    diverge slightly; averaging honestly reflects the actual data pulled rather than
    assuming textbook symmetry."""
    total_for = total_against = total_games = 0
    for t in standings.values():
        gp = t.get("games_played", 0)
        if gp <= 0:
            continue
        total_for += t.get("scored", 0)
        total_against += t.get("allowed", 0)
        total_games += gp
    if total_games <= 0:
        return 1.3, 1.3  # neutral fallback -- no games played anywhere yet this season
    return total_for / total_games, total_against / total_games


SHRINKAGE_GAMES = 4  # pseudo-games of league-average performance blended into small samples --
# same early-season floor NFL's MIN_G=4/CFB's MIN_G=3 already use elsewhere in this project,
# not a new arbitrary number.


def team_strengths(team_rec: dict, league_avg_for: float, league_avg_against: float) -> tuple[float, float]:
    """-> (attack_strength, defense_strength), each 1.0 = exactly league average.

    Uses Bayesian/Laplace shrinkage toward the league average -- a standard, real technique
    for exactly this problem, not invented for this project (regression-to-the-mean for
    small samples is textbook sports-analytics practice). Found live 2026-09-08: without it,
    a team with a real but small-sample shutout (0 goals scored/allowed through only 3-4
    games -- confirmed live: 3 of 20 EPL teams currently have 0 scored, 1 has 0 allowed)
    collapses that side of the calculation to EXACTLY 0.0 (0 / gp = 0), which then
    multiplies the opponent's expected_goals to exactly 0 too -- an absurd, overconfident
    prediction from three games of small-sample noise, not a real signal. Blending
    SHRINKAGE_GAMES of league-average performance into the rate before dividing prevents
    that collapse while still letting a real, larger-sample difference show through (the
    blend's influence shrinks as games_played grows)."""
    gp = team_rec.get("games_played", 0)
    if gp <= 0 or league_avg_for <= 0 or league_avg_against <= 0:
        return 1.0, 1.0
    scored_rate = (team_rec.get("scored", 0) + SHRINKAGE_GAMES * league_avg_for) / (gp + SHRINKAGE_GAMES)
    allowed_rate = (team_rec.get("allowed", 0) + SHRINKAGE_GAMES * league_avg_against) / (gp + SHRINKAGE_GAMES)
    attack = scored_rate / league_avg_for
    defense = allowed_rate / league_avg_against
    return attack, defense


def expected_goals(attack_a: float, defense_b: float, league_avg: float) -> float:
    """Team A's expected goals against team B, given A's own attack strength and B's own
    defense strength."""
    return league_avg * attack_a * defense_b


def goal_grid(home_exp: float, away_exp: float, max_goals: int = MAX_GOALS) -> dict[tuple[int, int], float]:
    """-> {(home_goals, away_goals): probability} for every combination 0..max_goals each,
    independent Poisson. Doesn't sum to exactly 1.0 (the tail beyond max_goals is dropped,
    negligible for realistic expected-goals values) -- deliberately not renormalized, since
    doing so would subtly overstate every scoreline's probability."""
    grid = {}
    for h in range(max_goals + 1):
        ph = _poisson_pmf(home_exp, h)
        for a in range(max_goals + 1):
            grid[(h, a)] = ph * _poisson_pmf(away_exp, a)
    return grid


def match_result_probs(home_exp: float, away_exp: float) -> tuple[float, float, float]:
    """-> (p_home_win, p_draw, p_away_win) from the goal grid."""
    grid = goal_grid(home_exp, away_exp)
    p_home = sum(p for (h, a), p in grid.items() if h > a)
    p_draw = sum(p for (h, a), p in grid.items() if h == a)
    p_away = sum(p for (h, a), p in grid.items() if h < a)
    return p_home, p_draw, p_away


def btts_prob(home_exp: float, away_exp: float) -> float:
    """P(both teams score >= 1) -- independence assumption, documented above."""
    return poisson_p_at_least(home_exp, 1) * poisson_p_at_least(away_exp, 1)


def correct_score_prob(home_exp: float, away_exp: float, home_goals: int, away_goals: int) -> float:
    return _poisson_pmf(home_exp, home_goals) * _poisson_pmf(away_exp, away_goals)


# ---------------- tiers (calibrated against this model's own output, see module docstring) ----------------
def goals_tier(goals_per_g: float) -> str:
    if goals_per_g >= 0.65: return "Elite"
    if goals_per_g >= 0.45: return "Strong"
    if goals_per_g >= 0.30: return "Above Average"
    if goals_per_g >= 0.18: return "Average"
    return "Modest"


def assists_tier(assists_per_g: float) -> str:
    if assists_per_g >= 0.40: return "Elite"
    if assists_per_g >= 0.28: return "Strong"
    if assists_per_g >= 0.18: return "Above Average"
    if assists_per_g >= 0.10: return "Average"
    return "Modest"


def shots_tier(sog_per_g: float) -> str:
    if sog_per_g >= 1.8: return "Elite"
    if sog_per_g >= 1.3: return "Strong"
    if sog_per_g >= 0.9: return "Above Average"
    if sog_per_g >= 0.5: return "Average"
    return "Modest"


def match_result_tier(win_prob: float) -> str:
    # Two exactly-average teams show ~37% for each of home/away (not 50% -- a draw is a
    # real third outcome splitting probability away) -- "Average" is centered there.
    if win_prob >= 0.60: return "Elite"
    if win_prob >= 0.50: return "Strong"
    if win_prob >= 0.40: return "Above Average"
    if win_prob >= 0.30: return "Average"
    return "Modest"


def btts_tier(prob: float) -> str:
    # Two exactly-average teams show ~53% BTTS -- "Average" is centered there.
    if prob >= 0.68: return "Elite"
    if prob >= 0.58: return "Strong"
    if prob >= 0.50: return "Above Average"
    if prob >= 0.40: return "Average"
    return "Modest"


def correct_score_tier(prob: float) -> str:
    # Even for two exactly-average teams, the single most-likely scoreline tops out
    # around ~13% (verified: 1-1 at 12.6%) -- correct-score probabilities are inherently
    # much lower than any other prop's, so this tier scale is proportionally lower too.
    if prob >= 0.15: return "Elite"
    if prob >= 0.10: return "Strong"
    if prob >= 0.07: return "Above Average"
    if prob >= 0.04: return "Average"
    return "Modest"


TIER_FN = {
    "goals": goals_tier, "assists": assists_tier, "shots": shots_tier,
    "goalscorer": goals_tier,  # same underlying goals-per-game rate, just Yes/No-shaped
    "match_result": match_result_tier, "btts": btts_tier, "correct_score": correct_score_tier,
}


# ---------------- matchup factors (stubbed neutral, same reasoning as every other sport) ----------------
def recent_form_factor(game_log, prop_key: str, season_rate_per_g: float) -> int:
    return 0


# ---------------- edge factor (real, added 2026-09-08) ----------------
# Found live: every soccer scoring call was `TIER_SCORE[tier] + 0` (form is stubbed above;
# match-level props pass a literal 0 for a still-stubbed home-field factor) -- TIER_SCORE
# tops out at 2 (Elite), but common.scoring.verdict() needs a total of 4+ for "Strong Play".
# Strong Play was therefore mathematically UNREACHABLE for every soccer prop, not merely
# rare. edge_pts is already computed for every prop's display/parlay-math (the devigged
# model-vs-book gap) but was never fed into the scored total.
#
# The +-3 "real edge" threshold is this project's own already-established convention, not a
# new number: README's data-sources table states "edge = model P(over) - vig-free book
# P(over) ... Treat < +3 as noise." A modest edge alone still only reaches tier(2)+edge(1)=3
# -- one short of Strong Play, since soccer's other factors (recent-form for player props,
# home-field for match-level) are still stubbed at 0. Getting to 4 needs edge graded up to
# +-2 for a LARGE edge (>=10/<=-10) -- but only once TRUSTED_SAMPLE_GAMES/STARTS worth of
# real season data exists. Found live 2026-09-08: 3-4 games into the EPL season, this
# goal-expectancy model showed a +40pt "edge" against Chelsea/Hull City odds -- a gap far
# more likely explained by the model having only 3 games of data (vs. a book pricing in
# squad quality/history the model has no access to) than by real mispricing. Grading a large
# early-season edge up to Strong-Play-enabling status would manufacture false confidence
# from thin-sample noise, exactly what this project's hard rules exist to prevent -- so a
# large edge only earns the extra point once both sides have a real enough sample that the
# model is plausibly competitive with the book.
TRUSTED_SAMPLE_GAMES = 8  # team games played -- ~21% of a 38-game top-flight season, the
# same "~25% of season" proportion NFL's MIN_G=4/17, CFB's MIN_G=3/12, and MLB's
# MIN_G_HITTER=40/162 already use elsewhere in this project, not a new arbitrary number.
TRUSTED_SAMPLE_STARTS = 8  # same reasoning, player-starts version -- well above MIN_STARTS=3
# (which only gates whether a player is shown at all, not whether a large edge is trusted).


def edge_factor(edge_pts: float | None, trusted: bool = False) -> int:
    if edge_pts is None:
        return 0
    if edge_pts >= 3:
        return 2 if (trusted and edge_pts >= 10) else 1
    if edge_pts <= -3:
        return -2 if (trusted and edge_pts <= -10) else -1
    return 0
