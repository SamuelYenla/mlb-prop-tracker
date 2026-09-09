"""
NFL tier cutoffs, prop-model registry, and matchup factors.

IMPORTANT, unlike MLB's sports/mlb/core.py: these tier cutoffs are NOT yet calibrated
against a real pulled leaderboard distribution -- they're well-known, order-of-magnitude
per-game benchmarks (a 275 yd/g passer is elite, a 40 yd/g rusher is replacement-level,
etc.), not fabricated, but also not verified the rigorous way MLB's were. Two reasons this
wasn't done properly yet: (1) the 2026 regular season hadn't started as of this build
(today's scoreboard showed Preseason, Week 1 kicks off 2026-09-10) so there IS no current-
season leaderboard to calibrate against -- `get_offense_rows` falls back to the prior
completed season (2025) until then; (2) recalibrating against a full-league pull is real
follow-up work, not a per-run decision. Revisit once 2026 games accumulate.

Matchup/recent-form factors were stubbed at 0 (neutral) through the 2026-09-03 build --
ESPN's gamelog endpoint was never wired up, and scoring anything without real data would be
fabricating a number the tool has no basis for (CLAUDE.md hard rule 2's spirit).

**Updated 2026-09-07**: both are now real, sourced from sports/nfl/nflverse.py's per-play
EPA data (see that module's docstring for the data source, the espn_id crosswalk verification,
and why it aggregates raw play-by-play instead of nflverse's stale pre-aggregated release).
`opponent_vuln`/`recent_form_factor` still return 0 whenever nflverse data isn't available for
the resolved season (e.g. before Week 1, or a player/team nflverse has no rows for) -- the
neutral fallback is unchanged, only the "real signal when we have it" half is new.
"""
from __future__ import annotations

# Game-to-game yardage variance ASSUMED as a flat fraction of the season mean -- NOT
# measured from real game logs (recent_form_factor below isn't wired to ESPN's gamelog
# endpoint yet, which is where real per-game variance would come from). 0.40 is in the
# commonly-cited range for NFL skill-position yardage coefficient-of-variation, but this
# is a placeholder, not a calibrated number -- revisit once game logs are wired up.
ASSUMED_YARDAGE_CV = 0.40

# ---------------- prop model registry ----------------
# "poisson" for count-shaped stats (TDs, INTs, receptions), "normal" for continuous
# yardage. Determines which of common.poisson / common.normal_model scores/prices a prop.
PROP_MODEL = {
    "pass_yds": "normal", "pass_td": "poisson", "int": "poisson",
    "rush_yds": "normal", "rush_td": "poisson",
    "rec_yds": "normal", "rec": "poisson", "rec_td": "poisson",
    "anytime_td": "poisson",
}

# Yardage props have no natural "N+" the way a Poisson count-stat does -- these display as
# "over/under a threshold" instead of "n+ Category". anytime_td has neither a count nor a
# useful line; it's just "scored a TD" (n=1, threshold hidden).
CONTINUOUS_PROPS = {"pass_yds", "rush_yds", "rec_yds"}
# Moneyline is a team outcome, not a player prop -- it skips PROP_MODEL/RELEVANT_POSITIONS/
# TIER_FN/threshold-search entirely (see checklist.py's evaluate_moneyline) and never goes
# through the injury gate (there's no individual player being recommended). It still needs
# the same "no natural N+" template treatment anytime_td gets, plus a second flag
# (TEAM_ONLY_PROPS) since it also has no player name to display at all.
NO_THRESHOLD_PROPS = {"anytime_td", "ml"}
TEAM_ONLY_PROPS = {"ml"}

RELEVANT_POSITIONS = {"pass_yds": ("QB",), "pass_td": ("QB",), "int": ("QB",),
                       "rush_yds": ("RB", "QB", "WR"), "rush_td": ("RB", "QB", "WR"),
                       "rec_yds": ("WR", "TE", "RB"), "rec": ("WR", "TE", "RB"),
                       "rec_td": ("WR", "TE", "RB"), "anytime_td": ("RB", "WR", "TE", "QB")}

# Which nflverse EPA category (sports/nfl/nflverse.py) each prop's matchup/recent-form
# factor should read from. anytime_td has no single category (it sums rush_td + rec_td) --
# resolved by POSITION instead in checklist.py: QB/RB use "rushing" (anytime_td for those
# positions is overwhelmingly a rushing score), WR/TE use "receiving". A deliberate
# simplification, not hidden: a dual-threat RB's receiving score still gets the rushing
# number here, which is the right trade-off for a single small scoring factor, not a
# separate full model.
PROP_EPA_CATEGORY = {
    "pass_yds": "passing", "pass_td": "passing", "int": "passing",
    "rush_yds": "rushing", "rush_td": "rushing",
    "rec_yds": "receiving", "rec": "receiving", "rec_td": "receiving",
}
ANYTIME_TD_EPA_CATEGORY_BY_POSITION = {"QB": "rushing", "RB": "rushing", "WR": "receiving", "TE": "receiving"}

# Football Outsiders' commonly-cited Pythagorean exponent for the NFL (real, published,
# not invented for this project) -- see common/team_rating.py's module docstring.
PYTHAGOREAN_EXPONENT = 2.37


def ml_tier(win_prob: float) -> str:
    """Buckets a team's model win probability into the same 5-tier vocabulary every other
    prop uses. Symmetric around a coin flip -- the underdog side of a game will usually land
    in Average/Modest and get filtered out by the verdict threshold, which is the correct
    behavior (this is a decision-support signal, not a guarantee)."""
    if win_prob >= 0.70: return "Elite"
    if win_prob >= 0.60: return "Strong"
    if win_prob >= 0.53: return "Above Average"
    if win_prob >= 0.45: return "Average"
    return "Modest"


# ---------------- tiers (per-game rate -> Elite/Strong/Above Average/Average/Modest) ----------------
def pass_yds_tier(yds_per_g: float) -> str:
    if yds_per_g >= 275: return "Elite"
    if yds_per_g >= 240: return "Strong"
    if yds_per_g >= 210: return "Above Average"
    if yds_per_g >= 180: return "Average"
    return "Modest"


def pass_td_tier(td_per_g: float) -> str:
    if td_per_g >= 2.2: return "Elite"
    if td_per_g >= 1.8: return "Strong"
    if td_per_g >= 1.4: return "Above Average"
    if td_per_g >= 1.0: return "Average"
    return "Modest"


def int_tier(int_per_g: float) -> str:
    # higher rate = more likely to clear a 1+ INT prop, same "higher tier = more likely" convention
    if int_per_g >= 1.0: return "Elite"
    if int_per_g >= 0.7: return "Strong"
    if int_per_g >= 0.5: return "Above Average"
    if int_per_g >= 0.3: return "Average"
    return "Modest"


def rush_yds_tier(yds_per_g: float) -> str:
    if yds_per_g >= 90: return "Elite"
    if yds_per_g >= 70: return "Strong"
    if yds_per_g >= 55: return "Above Average"
    if yds_per_g >= 40: return "Average"
    return "Modest"


def rush_td_tier(td_per_g: float) -> str:
    if td_per_g >= 0.7: return "Elite"
    if td_per_g >= 0.5: return "Strong"
    if td_per_g >= 0.35: return "Above Average"
    if td_per_g >= 0.2: return "Average"
    return "Modest"


def rec_yds_tier(yds_per_g: float) -> str:
    if yds_per_g >= 75: return "Elite"
    if yds_per_g >= 60: return "Strong"
    if yds_per_g >= 45: return "Above Average"
    if yds_per_g >= 30: return "Average"
    return "Modest"


def rec_tier(rec_per_g: float) -> str:
    if rec_per_g >= 6.0: return "Elite"
    if rec_per_g >= 5.0: return "Strong"
    if rec_per_g >= 4.0: return "Above Average"
    if rec_per_g >= 3.0: return "Average"
    return "Modest"


def rec_td_tier(td_per_g: float) -> str:
    if td_per_g >= 0.6: return "Elite"
    if td_per_g >= 0.4: return "Strong"
    if td_per_g >= 0.3: return "Above Average"
    if td_per_g >= 0.15: return "Average"
    return "Modest"


def anytime_td_tier(combined_td_per_g: float) -> str:
    # rush_td + rec_td per game -- roughly double a single-path TD tier since it's a union
    if combined_td_per_g >= 0.8: return "Elite"
    if combined_td_per_g >= 0.55: return "Strong"
    if combined_td_per_g >= 0.4: return "Above Average"
    if combined_td_per_g >= 0.25: return "Average"
    return "Modest"


TIER_FN = {
    "pass_yds": pass_yds_tier, "pass_td": pass_td_tier, "int": int_tier,
    "rush_yds": rush_yds_tier, "rush_td": rush_td_tier,
    "rec_yds": rec_yds_tier, "rec": rec_tier, "rec_td": rec_td_tier,
    "anytime_td": anytime_td_tier,
}


# ---------------- matchup factors (real nflverse EPA data -- see module docstring) ----------------
# Bucketing threshold: half a standard deviation of that season's OWN observed defense-EPA-
# allowed spread for the category (computed live in nflverse.get_epa_context, not a hardcoded
# absolute number) -- self-calibrating the same way Soccer HUB's tiers are calibrated against
# that model's own baseline output. Verified live 2026-09-07 against the full 2025 season:
# pass-defense EPA-allowed std ~0.121, rush-defense ~0.063 -- a 0.5-std bar is a "meaningfully
# different from average, not noise" line for both, not a coincidentally-round guess.
_Z_THRESHOLD = 0.5


def opponent_vuln(def_epa_allowed: float | None, league_avg_epa: float | None,
                   epa_std: float | None) -> int:
    """+1 if the opponent's defense allows meaningfully more EPA/play than league average for
    the relevant category (a vulnerable defense -- good for the offensive player), -1 if
    meaningfully less (a tough defense), 0 if in between OR any input is missing (nflverse
    data unavailable for this season/category -- never fabricate a number with no basis)."""
    if def_epa_allowed is None or league_avg_epa is None or not epa_std:
        return 0
    z = (def_epa_allowed - league_avg_epa) / epa_std
    if z >= _Z_THRESHOLD:
        return 1
    if z <= -_Z_THRESHOLD:
        return -1
    return 0


def recent_form_factor(weekly_epa: list[dict] | None, category: str,
                        season_avg_epa: float | None, epa_std: float | None) -> int:
    """+1 if a player's last-3-available-weeks EPA/play (for `category`) is meaningfully
    above their own season average, -1 if meaningfully below, 0 if in between, no games yet,
    or any input is missing. Reuses the SAME league-wide epa_std as opponent_vuln's z-score
    unit (a deliberate simplification -- a real per-player variance would need enough of that
    player's own games to be statistically meaningful, which isn't guaranteed early in a
    season; the league's own observed EPA spread is a reasonable, already-live-verified scale
    to measure "meaningfully different" against instead). Only called when `--form` is
    passed, matching every other sport's existing --form convention."""
    if not weekly_epa or season_avg_epa is None or not epa_std:
        return 0
    recent = [w[category] for w in weekly_epa[-3:] if w.get(category) is not None]
    if not recent:
        return 0
    recent_avg = sum(recent) / len(recent)
    z = (recent_avg - season_avg_epa) / epa_std
    if z >= _Z_THRESHOLD:
        return 1
    if z <= -_Z_THRESHOLD:
        return -1
    return 0
