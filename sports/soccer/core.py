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
NO_THRESHOLD_PROPS = {
    "match_result", "btts", "goalscorer", "correct_score", "ml",
    # -- added 2026-09-15 -- either_to_assist/either_to_score_first are Yes/No-shaped (same
    # as goalscorer -- "at least once", not "N+"); the rest are all match-level probabilities.
    "double_chance", "either_to_score", "asian_handicap", "goal_method",
    "either_to_score_first", "either_to_assist", "sgp",
}
TEAM_ONLY_PROPS = {
    "match_result", "btts", "ml", "double_chance", "either_to_score", "asian_handicap",
    "goal_method", "total_goals",
}
# "sgp" is deliberately NOT in TEAM_ONLY_PROPS -- its `team` field is just the matchup, but
# the actual pick identity (which 2 legs got combined) lives in `player`, same reason
# correct_score isn't in this set either (see evaluate_match_props's correct_score comment).

RELEVANT_POSITIONS = {
    "goals": ("F", "M"), "assists": ("F", "M", "D"), "shots": ("F", "M"),
    "goalscorer": ("F", "M", "D"),
    # -- added 2026-09-15 -- same eligible positions as their underlying stat.
    "either_to_assist": ("F", "M", "D"), "either_to_score_first": ("F", "M", "D"),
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


# ---------------- 8 new props, added 2026-09-15 -- see CLAUDE.md's Soccer HUB section ----------------
def double_chance_probs(home_exp: float, away_exp: float) -> dict[str, float]:
    """-> {"1X": P(home or draw), "X2": P(draw or away), "12": P(home or away, i.e. not a
    draw)} -- a pure combination of the SAME match_result_probs the existing 3-way market
    already computes, not a new model. Verified computed (two exactly-average teams, this
    model's own standard calibration baseline): 1X/X2 ~63.2%, 12 ~73.5%."""
    p_home, p_draw, p_away = match_result_probs(home_exp, away_exp)
    return {"1X": p_home + p_draw, "X2": p_draw + p_away, "12": p_home + p_away}


def either_to_score_prob(home_exp: float, away_exp: float) -> float:
    """P(at least one team scores) = 1 - P(0-0) -- the complement of a scoreless draw, from
    the SAME goal grid every other match prop already uses. Naturally high for any realistic
    expected-goals pair (verified computed: ~92.6% for two exactly-average teams) -- this is
    a real prop some books offer, even though it rarely swings a match-result-style verdict
    on its own."""
    return 1.0 - correct_score_prob(home_exp, away_exp, 0, 0)


# Candidate Asian handicap lines tried per match, home-team perspective (negative = home
# favored). No Odds API market exists for soccer match-result Asian handicap (verified live
# against the-odds-api.com's betting-markets docs -- soccer's only handicap/spread variants
# are corners-specific) -- this reports OUR model's own fair line, not a posted one.
ASIAN_HANDICAP_LINES = (-2.0, -1.5, -1.0, -0.5, 0.0, 0.5, 1.0, 1.5, 2.0)


def asian_handicap_best_line(home_exp: float, away_exp: float, min_conf: float = 0.55
                              ) -> tuple[float, float, float] | None:
    """-> (line, cover_prob, push_prob) for the line, among ASIAN_HANDICAP_LINES, whose
    home-side cover probability is closest to (but still >=) min_conf -- same 55% confidence
    bar common.poisson.best_threshold already uses everywhere else in this project, applied
    here to pick "the fairest line worth reporting" instead of "the highest N that clears
    it". None if even the extreme lines don't clear it (a genuine early-season mismatch too
    lopsided for any of these lines to express cleanly)."""
    grid = goal_grid(home_exp, away_exp)
    best = None
    for line in ASIAN_HANDICAP_LINES:
        cover = sum(p for (h, a), p in grid.items() if (h - a) + line > 0)
        push = sum(p for (h, a), p in grid.items() if (h - a) + line == 0)
        if cover < min_conf:
            continue
        if best is None or cover < best[1]:  # closest-to-fair = smallest cover >= min_conf
            best = (line, cover, push)
    return best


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


def double_chance_tier(prob: float) -> str:
    # Two exactly-average teams show ~63% for 1X/X2, ~74% for 12 (verified computed above) --
    # "Average" is centered between those two common cases.
    if prob >= 0.85: return "Elite"
    if prob >= 0.78: return "Strong"
    if prob >= 0.70: return "Above Average"
    if prob >= 0.62: return "Average"
    return "Modest"


def either_to_score_tier(prob: float) -> str:
    # Naturally very high (two exactly-average teams: ~92.6%, verified computed above) --
    # this scale is compressed near the top the same way correct_score's is compressed near
    # the bottom, for the same reason: match this model's own natural output range, not an
    # arbitrary 0-100 scale that would put "Average" somewhere this prop never actually is.
    if prob >= 0.97: return "Elite"
    if prob >= 0.95: return "Strong"
    if prob >= 0.93: return "Above Average"
    if prob >= 0.90: return "Average"
    return "Modest"


def sgp_tier(joint_prob: float) -> str:
    # Same shape as asian_handicap_tier (a probability-of-hitting scale, not a rate-based
    # one) -- centered lower, since a joint probability of 2 already-Strong-Play legs still
    # regularly lands well under 55% even when each leg individually cleared a much higher
    # bar on its own (that IS the real cost of combining legs this module exists to show
    # honestly, not paper over).
    if joint_prob >= 0.55: return "Elite"
    if joint_prob >= 0.45: return "Strong"
    if joint_prob >= 0.35: return "Above Average"
    if joint_prob >= 0.25: return "Average"
    return "Modest"


def asian_handicap_tier(cover_prob: float) -> str:
    # asian_handicap_best_line() only ever returns a line that already clears the 55% bar --
    # so "Average" is centered right at that floor, not lower.
    if cover_prob >= 0.75: return "Elite"
    if cover_prob >= 0.68: return "Strong"
    if cover_prob >= 0.62: return "Above Average"
    if cover_prob >= 0.55: return "Average"
    return "Modest"


# ---------------- Total Goals (match-level, added 2026-09-16) ----------------
def total_goals_tier(total_exp: float) -> str:
    # Total goals in a match = home_exp + away_exp -- the sum of two independent Poisson
    # variables is itself Poisson with the combined mean (exact, given this module's own
    # documented independence assumption above -- not a new approximation). Two exactly-
    # average teams each contribute the neutral league_averages() fallback of 1.3 goals,
    # so ~2.6 combined -- "Average" is centered there, same calibration style as
    # match_result_tier/btts_tier above.
    if total_exp >= 3.4: return "Elite"
    if total_exp >= 3.0: return "Strong"
    if total_exp >= 2.6: return "Above Average"
    if total_exp >= 2.2: return "Average"
    return "Modest"


CORNERS_MIN_SAMPLE_GAMES = 3  # below this many completed games with usable corner data for
# BOTH teams, treat as insufficient sample (same "don't score off 1-2 data points" floor
# every other rate-based prop in this project already enforces, just proportionally lower
# since a match-level total blends two teams' samples rather than resting on one).


def corners_tier(total_corners_per_g: float) -> str:
    # Calibrated against a real, small, live-verified sample (n=3 EPL matches, avg 10.3
    # total corners/match -- 13, 8, 10) rather than a formula, since corners has no
    # closed-form model the way goals does; consistent with commonly-cited EPL corner
    # averages (~10-11/match), but a genuinely small sample -- revisit with a larger pull
    # once more of the season has been played, same "provisional" honesty as every other
    # first-build tier in this module.
    if total_corners_per_g >= 13.0: return "Elite"
    if total_corners_per_g >= 11.5: return "Strong"
    if total_corners_per_g >= 10.0: return "Above Average"
    if total_corners_per_g >= 8.5: return "Average"
    return "Modest"


# ---------------- Goal Method (first goal of the match only -- see checklist.py) ----------------
# ESPN's soccer boxscore has no header/free-kick/open-play breakdown anywhere (verified live:
# `_STAT_FIELDS`-equivalent match stats only break out penaltyKickGoals/penaltyKickShots) --
# but each goal event's own commentary `text` reliably names the method in practice (verified
# live against real 2026-09 matches: "Own Goal by <player>, <team>" always prefixes an own
# goal; "header from" appears for headed goals; "converts the penalty" for penalties; a plain
# "left/right footed shot from" for everything else). GOAL_METHODS below folds penalties into
# "shot" (the commentary literally calls it a shot) rather than a 6th bucket, matching the
# exact 5-way split requested: Header, Free Kick, Shot, Own Goal, No Goal (the last covering
# a scoreless match -- there's no first goal to classify). This is real classification of
# real match commentary text, not a fabricated distribution -- but it IS a keyword match on
# free-text commentary, so an unusual phrasing ESPN hasn't used in the verified sample could
# misclassify; espn_api.classify_first_goal_text is the single place that logic lives.
GOAL_METHODS = ("header", "free_kick", "shot", "own_goal", "no_goal")


def goal_method_probs(counts: dict[str, int]) -> dict[str, float] | None:
    """Pure tally -> probability, offline-testable. counts: {method: n} from classifying a
    sample of real recent matches' first goals (espn_api.classify_first_goal_text). None if
    the sample is empty -- never fabricate a distribution with zero real matches behind it."""
    total = sum(counts.get(m, 0) for m in GOAL_METHODS)
    if total <= 0:
        return None
    return {m: counts.get(m, 0) / total for m in GOAL_METHODS}


def goal_method_tier(prob: float) -> str:
    # A genuine 5-way categorical split over real match data -- "no_goal" alone is typically
    # ~5-10% of matches (most matches have SOME goal), "shot" typically dominates (~55-65%,
    # it's the default/most common method), header/free_kick/own_goal split the rest. Tiers
    # here describe how far a given method's rate sits above/below a rough 1-in-5 (20%)
    # baseline for "no strong lean either way" -- deliberately not recalibrated to each
    # method's own typical share, since the whole point of reporting all 5 side by side is to
    # show which one this match's real sample favors, not to grade each on its own curve.
    if prob >= 0.45: return "Elite"
    if prob >= 0.32: return "Strong"
    if prob >= 0.22: return "Above Average"
    if prob >= 0.14: return "Average"
    return "Modest"


TIER_FN = {
    "goals": goals_tier, "assists": assists_tier, "shots": shots_tier,
    "goalscorer": goals_tier,  # same underlying goals-per-game rate, just Yes/No-shaped
    "match_result": match_result_tier, "btts": btts_tier, "correct_score": correct_score_tier,
    # -- added 2026-09-15 --
    "either_to_assist": assists_tier,  # same underlying assists-per-game rate, Yes/No-shaped
    "either_to_score_first": goals_tier,  # documented proxy: anytime-goal rate standing in
    # for "scores the match's FIRST goal" -- no per-player "first goal" rate exists anywhere
    # in this codebase's data (same honesty as goalscorer reusing goals_tier one line above).
    "double_chance": double_chance_tier, "either_to_score": either_to_score_tier,
    "asian_handicap": asian_handicap_tier, "corners": corners_tier, "goal_method": goal_method_tier,
    "total_goals": total_goals_tier,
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
