"""
Soccer game-day prop pipeline. Mirrors sports/cfb/checklist.py's structure (Bundle /
evaluate_offense / evaluate / build_report / print_report), with two real, documented
divergences:

  1. Every Bundle call is `league`-scoped (schedule/gate/standings/roster/stats/odds all
     take a league key) -- no other sport's Bundle has this extra dimension. One run always
     operates within one selected league (sports/soccer/__init__.py's --league flag), never
     across leagues.
  2. `evaluate_match_props()` replaces CFB's `evaluate_moneyline` with THREE team-level
     picks from ONE shared model call (core.match_result_probs / core.btts_prob /
     core.goal_grid, all fed by the same home_exp/away_exp pair) instead of one 2-way
     win-probability pick from log5/pythagorean_win_pct. match_result and btts reuse the
     "team" field as the pick's whole identity (a real team name, or "Draw", or the
     matchup string itself for btts -- there's no player, same team_only pattern already
     established for moneyline). correct_score has no natural team_only fit (each pick is
     ONE specific scoreline, not a team) -- it uses the ordinary team:player display slot
     with `player` holding the scoreline string (e.g. "2-1") and `team` holding the matchup
     itself, so it renders through the existing non-team-only template path unchanged.

Per-player goals/assists/shots reuse the exact Poisson N+ pattern every other sport already
uses (common.poisson.best_threshold on a season rate). goalscorer is evaluated in the SAME
per-player loop (same reasoning CFB/NFL fold anytime_td into evaluate_offense rather than a
separate function) but is Yes/No-shaped (n=1, poisson_p_at_least) and, per
sports/soccer/odds.py's NO_DEVIG_MARKETS, uses the RAW implied book probability instead of a
devigged consensus -- explicitly flagged `not_devigged` on the entry (see core.py /
odds.py docstrings for why: player_goal_scorer_anytime has no paired "No" price to devig
against, and summing every player's implied probability to normalize would be wrong since
they aren't mutually exclusive).
"""
from __future__ import annotations

from collections import defaultdict

from common import scoring
from common.names import norm_name
from common.narrative import simulation_narrative
from common.odds_math import american_to_implied, consensus_line, consensus_multiway, consensus_yesno, fair_probs
from common.poisson import best_threshold, edge, poisson_p_at_least
from common.simulate import simulate_match_poisson

from . import core, espn_api, injuries
from . import odds as soccer_odds
from .teams import espn_id, team_display

PROP_LABEL = {
    "goals": "Goals", "assists": "Assists", "shots": "Shots on Target",
    "goalscorer": "Anytime Goalscorer",
    "match_result": "Match Result", "btts": "Both Teams to Score", "correct_score": "Correct Score",
    "ml": "Moneyline",  # pure alias of match_result -- see evaluate_match_props's docstring note
    # -- added 2026-09-15 -- see CLAUDE.md's Soccer HUB section for the full rules/data-source
    # writeup on each of these 8.
    "double_chance": "Double Chance", "corners": "Total Corners", "either_to_assist": "Either to Assist",
    "either_to_score_first": "Either to Score First", "either_to_score": "Either Team to Score",
    "goal_method": "Goal Method (First Goal)", "asian_handicap": "Asian Handicap", "sgp": "Same Game Parlay",
    "total_goals": "Total Goals",  # -- added 2026-09-16, see core.py's total_goals_tier docstring
}
MIN_STARTS = 3  # early-season floor -- most leagues have only played 2-4 games as of this build
CORNERS_SAMPLE_GAMES = 10  # each team's own last-N completed matches sampled for corner rate --
# same "recent, not full-season" sampling every other rolling-form stat in this project uses.
GOAL_METHOD_SAMPLE_GAMES_PER_TEAM = 10  # each of today's playing teams contributes up to this
# many of their own recent completed matches to ONE shared, league-scoped first-goal-method
# distribution (see core.py's GOAL_METHODS docstring) -- deliberately NOT match-specific;
# a single match's own history is far too small a sample for a 5-way categorical split.
GOAL_METHOD_MIN_SAMPLE = 10  # below this many total classified matches, don't report at all --
# never present a 5-way distribution built from a handful of games as if it were reliable.


class Bundle:
    def __init__(self, args):
        self.args = args
        self.league = args.league
        self.season = args.season
        self.schedule = espn_api.get_schedule(args.date, self.league)
        teams_in_play = sorted({t for g in self.schedule for t in (g["home"], g["away"])})
        want = set(args.teams) if args.teams else set(teams_in_play)
        self.eval_teams = [t for t in teams_in_play if t in want]
        if self.eval_teams:
            self.gate, self.unverified_teams = injuries.build_gate(self.eval_teams, self.league)
        else:
            self.gate, self.unverified_teams = None, set()
        self.odds_events = soccer_odds.get_events(self.league) if args.odds else []
        self.standings = espn_api.get_standings(self.league)
        self._roster_cache: dict[str, list[dict]] = {}
        self._stats_cache: dict = {}
        self._props_cache: dict[tuple, dict] = {}
        self._schedule_cache: dict[str, list[str]] = {}
        self._corner_cache: dict[str, dict | None] = {}
        self._goal_method_counts: dict[str, int] | None = None

    def recent_completed_events(self, team: str, max_games: int) -> list[str]:
        """Last `max_games` COMPLETED event ids from `team`'s own season schedule (feeds
        both Corners and Goal Method -- see espn_api.get_team_schedule). Cached per team
        per Bundle, not per (team, max_games) -- callers asking for a smaller max_games than
        an earlier call just get the same full list sliced, cheaper than a second fetch."""
        if team not in self._schedule_cache:
            try:
                sched = espn_api.get_team_schedule(espn_id(team, self.league), self.league)
            except Exception as e:
                print(f"[soccer] team schedule pull failed for {team} ({e})")
                sched = []
            self._schedule_cache[team] = [g["event_id"] for g in sched if g["completed"]]
        return self._schedule_cache[team][-max_games:]

    def team_corner_rate(self, team: str) -> dict | None:
        """-> {won_avg, conceded_avg, games} from this team's own last CORNERS_SAMPLE_GAMES
        completed matches, or None below core.CORNERS_MIN_SAMPLE_GAMES real samples -- never
        fabricate a rate from 1-2 games. A per-game boxscore fetch per sampled match (see
        espn_api.get_match_corners) -- the one prop in this build that costs real API calls
        proportional to games played, not a single standings/roster pull like everything
        else (see CLAUDE.md's Soccer HUB section)."""
        if team not in self._corner_cache:
            tid = espn_id(team, self.league)
            won = conceded = games = 0
            for eid in self.recent_completed_events(team, CORNERS_SAMPLE_GAMES):
                try:
                    c = espn_api.get_match_corners(eid, self.league)
                except Exception:
                    c = None
                if not c:
                    continue
                if c["home_id"] == tid:
                    won += c["home_corners"]; conceded += c["away_corners"]; games += 1
                elif c["away_id"] == tid:
                    won += c["away_corners"]; conceded += c["home_corners"]; games += 1
            self._corner_cache[team] = (
                {"won_avg": won / games, "conceded_avg": conceded / games, "games": games}
                if games >= core.CORNERS_MIN_SAMPLE_GAMES else None
            )
        return self._corner_cache[team]

    def league_goal_method_counts(self) -> dict[str, int]:
        """-> {method: count} pooled across every team in self.eval_teams' own recent
        completed matches (deduped by event id, since two of today's teams may share a
        historical meeting) -- ONE shared distribution for the whole slate, computed once
        per Bundle. See core.py's GOAL_METHODS docstring for why this is league-scoped, not
        match-specific."""
        if self._goal_method_counts is None:
            counts = {m: 0 for m in core.GOAL_METHODS}
            seen: set[str] = set()
            for team in self.eval_teams:
                for eid in self.recent_completed_events(team, GOAL_METHOD_SAMPLE_GAMES_PER_TEAM):
                    if eid in seen:
                        continue
                    seen.add(eid)
                    try:
                        method = espn_api.get_match_first_goal_method(eid, self.league)
                    except Exception:
                        continue
                    counts[method] = counts.get(method, 0) + 1
            self._goal_method_counts = counts
        return self._goal_method_counts

    def roster_for(self, team: str) -> list[dict]:
        if team not in self._roster_cache:
            try:
                self._roster_cache[team] = espn_api.get_team_roster(espn_id(team, self.league), self.league)
            except Exception as e:
                print(f"[soccer] roster pull failed for {team} ({e})")
                self._roster_cache[team] = []
        return self._roster_cache[team]

    def season_stats(self, player_id) -> dict | None:
        if player_id not in self._stats_cache:
            try:
                self._stats_cache[player_id] = espn_api.get_athlete_season_stats(player_id, self.season)
            except Exception:
                self._stats_cache[player_id] = None
        return self._stats_cache[player_id]

    def props_for_game(self, home: str, away: str, prop_keys: list[str]) -> dict:
        if not self.args.odds:
            return {}
        cache_key = (home, away, tuple(sorted(prop_keys)))
        if cache_key not in self._props_cache:
            ev = next((e for e in self.odds_events if e["home"] == home and e["away"] == away), None)
            if not ev:
                self._props_cache[cache_key] = {}
            else:
                try:
                    self._props_cache[cache_key] = soccer_odds.get_event_props(ev["event_id"], prop_keys, self.league)
                except Exception as e:
                    print(f"[odds] {home}/{away} props unavailable: {e}")
                    self._props_cache[cache_key] = {}
        return self._props_cache[cache_key]


def evaluate_offense(b: Bundle, game: dict, team: str, opp_team: str, prop_keys: list[str],
                      out: dict, blocked: list):
    matchup = f"{team_display(game['away'], b.league)} @ {team_display(game['home'], b.league)}"
    props = b.props_for_game(game["home"], game["away"], prop_keys)

    for r in b.roster_for(team):
        relevant = [pk for pk in prop_keys
                    if pk in core.RELEVANT_POSITIONS and r["position"] in core.RELEVANT_POSITIONS[pk]]
        if not relevant:
            continue
        chk = b.gate.check(r["name"], team)
        if chk["blocked"]:
            blocked.append((team_display(team, b.league), r["name"], chk["reason"]))
            continue
        stats = b.season_stats(r["player_id"])
        if not stats:
            continue
        starts = stats.get("starts", 0)
        if starts < MIN_STARTS:
            continue
        trusted = starts >= core.TRUSTED_SAMPLE_STARTS

        for pk in relevant:
            # -- 2026-09-15: either_to_score_first reuses the goals stat (documented proxy,
            # see core.py's TIER_FN comment); either_to_assist reuses the assists stat --
            # both are Yes/No-shaped like goalscorer, not a new stat field.
            stat_field = {
                "goals": "goals", "assists": "assists", "shots": "shots_on_target",
                "goalscorer": "goals", "either_to_score_first": "goals", "either_to_assist": "assists",
            }[pk]
            total_stat = stats.get(stat_field)
            if total_stat is None:
                continue
            rate = total_stat / starts
            tier = core.TIER_FN[pk](rate)
            form = core.recent_form_factor(None, pk, rate)

            # Odds/edge must be resolved BEFORE scoring now that edge_factor feeds the total
            # (see core.py's edge_factor docstring: without a second real factor alongside
            # `form`, Strong Play was mathematically unreachable for every soccer prop --
            # tier alone tops out at 2 against verdict()'s 4+ requirement). Previously this
            # block ran scoring.score first and only computed odds afterward for display.
            extra = {}
            edge_pts = None
            if pk in ("goalscorer", "either_to_score_first"):
                # either_to_score_first: real Odds API market (player_first_goal_scorer),
                # same one-sided NO_DEVIG shape as goalscorer -- see odds.py.
                p = poisson_p_at_least(rate, 1)
                extra.update({"n": 1, "p_model": p})
                q = props.get((norm_name(r["name"]), pk)) if props else None
                if q:
                    raw_probs = [x for x in (american_to_implied(o.get("price")) for o in q) if x is not None]
                    if raw_probs:
                        p_book = sum(raw_probs) / len(raw_probs)
                        edge_pts = round((p - p_book) * 100, 1)
                        extra.update({"book_line": None, "p_book": p_book, "edge_pts": edge_pts,
                                      "books": len(raw_probs), "not_devigged": True})
            elif pk == "either_to_assist":
                # Model-only, by explicit choice -- no confirmed Odds API market for an
                # "anytime assist" Yes/No prop (see CLAUDE.md's Soccer HUB section). No book
                # line, no edge, no edge_factor contribution -- tier + form only.
                p = poisson_p_at_least(rate, 1)
                extra.update({"n": 1, "p_model": p})
            else:
                bt = best_threshold(rate)
                if not bt:
                    continue
                extra.update({"n": bt[0], "p_model": bt[1]})
                q = props.get((norm_name(r["name"]), pk)) if props else None
                cons = consensus_line(q) if q else None
                if cons and cons.get("line") is not None:
                    e = edge(rate, cons["line"], cons["fair_over_prob"])
                    edge_pts = e["edge_pts"]
                    extra.update({"book_line": cons["line"], "p_book": cons["fair_over_prob"],
                                  "edge_pts": edge_pts, "books": cons["books"]})

            total, verd = scoring.score(tier, form, core.edge_factor(edge_pts, trusted))
            if verd == "Pass":
                continue

            entry = {"team": team_display(team, b.league), "player": r["name"], "verdict": verd, "total": total,
                     "tier": tier, "note": f"{starts} starts in {b.season}", "player_id": r["player_id"],
                     "team_abbr": team, "opp_abbr": opp_team, "game_time_utc": game.get("time_utc"),
                     "venue": game.get("venue"), "matchup": matchup, "headshot": r.get("headshot")}
            entry.update(extra)
            out[pk].append(entry)


def _attach_simulation(entry: dict, sim: dict | None, hits: int, side: str) -> None:
    """If a simulation batch was run for this match, attach entry['sim'] (trials/hits/
    hit_rate, see common/simulate.py) and entry['narrative'] (see common/narrative.py) --
    reuses the p_book/edge_pts already computed from the closed-form model above, rather
    than recomputing a second book comparison from the simulation."""
    if sim is None:
        return
    trials = sim["trials"]
    entry["sim"] = {"trials": trials, "hits": hits, "hit_rate": hits / trials}
    entry["narrative"] = simulation_narrative(side, hits / trials, trials,
                                               entry.get("p_book"), entry.get("edge_pts"))


def evaluate_match_props(b: Bundle, game: dict, prop_keys: list[str], out: dict):
    """Team-level: match_result (3 entries), btts (1 entry), correct_score (top-5 scorelines
    by model probability). No injury gate, no player -- same reasoning as every other sport's
    moneyline (sports/cfb/checklist.py's evaluate_moneyline docstring)."""
    home, away = game["home"], game["away"]
    home_rec, away_rec = b.standings.get(home), b.standings.get(away)
    if not home_rec or not away_rec:
        return  # no standings data for one/both teams this run -- never fabricate expected goals
    avg_for, avg_against = core.league_averages(b.standings)
    home_att, home_def = core.team_strengths(home_rec, avg_for, avg_against)
    away_att, away_def = core.team_strengths(away_rec, avg_for, avg_against)
    home_exp = core.expected_goals(home_att, away_def, avg_for)
    away_exp = core.expected_goals(away_att, home_def, avg_for)
    home_disp = team_display(home, b.league)
    away_disp = team_display(away, b.league)
    matchup = f"{away_disp} @ {home_disp}"
    note = f"expected-goals model (home {home_exp:.2f}, away {away_exp:.2f})"
    # One simulation batch feeds match_result/btts/correct_score below (see
    # common/simulate.py's module docstring on why: one consistent trial set beats three
    # isolated closed-form calls for THIS purpose -- the display narrative -- without
    # replacing the closed-form model/tier/edge/scoring path above, which is unchanged).
    sim = (simulate_match_poisson(home_exp, away_exp, trials=getattr(b.args, "sim_trials", 10_000))
           if getattr(b.args, "simulate", False) else None)
    # See core.py's edge_factor docstring -- a large edge only unlocks Strong Play once BOTH
    # teams have enough of a real season sample that this model is plausibly competitive
    # with the book, not just early-season noise dressed up as "value."
    trusted = (home_rec.get("games_played", 0) >= core.TRUSTED_SAMPLE_GAMES
               and away_rec.get("games_played", 0) >= core.TRUSTED_SAMPLE_GAMES)
    # Same Game Parlay candidates -- every Strong Play leg computed below that is itself a
    # function of (h, a) gets tagged with its own predicate here; the "sgp" block at the end
    # of this function runs the real correlated joint probability over whichever 2 look
    # strongest, instead of the naive independent product (see common/simulate.py's
    # simulate_joint_predicates docstring for the scope/limits of this).
    sgp_candidates: list = []  # [(label, predicate(h, a) -> bool, model_prob), ...]

    if "match_result" in prop_keys or "ml" in prop_keys:
        # "ml" is a pure alias of match_result -- same 3-way Home/Draw/Away goal-expectancy
        # model, exposed under the `ml` prop key too so `--props ml` works the same way it
        # does for MLB/NFL/CFB (naming consistency only, no new modeling: soccer's 3-way
        # market already covers what those sports call moneyline, unlike their strictly
        # 2-way version -- see CLAUDE.md's Soccer HUB section).
        p_home, p_draw, p_away = core.match_result_probs(home_exp, away_exp)
        props = b.props_for_game(home, away, ["match_result"])
        q = props.get((home, "match_result")) if props else None
        cons = consensus_multiway(q, ["home", "away", "draw"]) if q else None
        outcomes = [(home_disp, home, away, p_home, "home"), (away_disp, away, home, p_away, "away"),
                    ("Draw", None, None, p_draw, "draw")]
        for team_label, team_abbr, opp_abbr, prob, book_key in outcomes:
            tier = core.match_result_tier(prob)
            edge_pts = None
            book_extra = {}
            if cons and cons.get("fair_probs", {}).get(book_key) is not None:
                p_book = cons["fair_probs"][book_key]
                edge_pts = round((prob - p_book) * 100, 1)
                book_extra = {"book_line": None, "p_book": p_book, "edge_pts": edge_pts, "books": cons["books"]}
            # 0 = still-stubbed home-field factor (see core.py's module docstring on the
            # documented no-home-advantage simplification); edge_factor is real, added
            # 2026-09-08 -- note this alone still caps match-level props at score 3
            # (tier Elite=2 + edge 1), one short of Strong Play's 4+ without a second real
            # factor here (unlike player props, which also have `form`'s slot to fill).
            total, verd = scoring.score(tier, 0, core.edge_factor(edge_pts, trusted))
            if verd == "Pass":
                continue
            entry = {"team": team_label, "player": team_label, "verdict": verd, "total": total, "tier": tier,
                     "note": note, "player_id": None, "team_abbr": team_abbr, "opp_abbr": opp_abbr,
                     "game_time_utc": game.get("time_utc"), "venue": game.get("venue"), "matchup": matchup,
                     "headshot": None, "n": 1, "p_model": prob}
            entry.update(book_extra)
            sim_hits = {"home": sim["home_wins"], "away": sim["away_wins"], "draw": sim["draws"]}[book_key] if sim else 0
            side = "Draw" if book_key == "draw" else f"{team_label} to win"
            _attach_simulation(entry, sim, sim_hits, side)
            if verd == "Strong Play":
                pred = {"home": (lambda h, a: h > a), "away": (lambda h, a: h < a),
                        "draw": (lambda h, a: h == a)}[book_key]
                sgp_candidates.append((f"{team_label} ({PROP_LABEL['match_result']})", pred, prob))
            if "match_result" in prop_keys:
                out["match_result"].append(entry)
            if "ml" in prop_keys:
                out["ml"].append(dict(entry))  # separate dict per category -- never share a mutable entry across two report sections

    if "btts" in prop_keys:
        prob = core.btts_prob(home_exp, away_exp)
        tier = core.btts_tier(prob)
        props = b.props_for_game(home, away, ["btts"])
        q = props.get((home, "btts")) if props else None
        cons = consensus_yesno(q) if q else None
        edge_pts = None
        book_extra = {}
        if cons and cons.get("fair_yes_prob") is not None:
            p_book = cons["fair_yes_prob"]
            edge_pts = round((prob - p_book) * 100, 1)
            book_extra = {"book_line": None, "p_book": p_book, "edge_pts": edge_pts, "books": cons["books"]}
        total, verd = scoring.score(tier, core.edge_factor(edge_pts, trusted))
        if verd != "Pass":
            entry = {"team": matchup, "player": matchup, "verdict": verd, "total": total, "tier": tier,
                     "note": note, "player_id": None, "team_abbr": home, "opp_abbr": away,
                     "game_time_utc": game.get("time_utc"), "venue": game.get("venue"), "matchup": matchup,
                     "headshot": None, "n": 1, "p_model": prob}
            entry.update(book_extra)
            _attach_simulation(entry, sim, sim["btts_yes"] if sim else 0, "Both Teams to Score")
            if verd == "Strong Play":
                sgp_candidates.append((f"BTTS Yes ({matchup})", (lambda h, a: h >= 1 and a >= 1), prob))
            out["btts"].append(entry)

    if "total_goals" in prop_keys:
        # Total goals in the match = home_exp + away_exp (sum of two independent Poisson
        # variables is itself Poisson with the combined mean -- see core.total_goals_tier).
        # A genuine N+ threshold like corners, not a Yes/No pick -- reuses the exact
        # best_threshold pattern every rate-based prop in this project already uses, just
        # fed a match-level combined rate instead of a per-player one.
        total_exp = home_exp + away_exp
        tier = core.total_goals_tier(total_exp)
        bt = best_threshold(total_exp)
        if bt:
            n, p_model = bt
            props = b.props_for_game(home, away, ["total_goals"])
            q = props.get((home, "total_goals")) if props else None
            cons = consensus_line(q) if q else None
            edge_pts = None
            book_extra = {}
            if cons and cons.get("line") is not None:
                e = edge(total_exp, cons["line"], cons["fair_over_prob"])
                edge_pts = e["edge_pts"]
                book_extra = {"book_line": cons["line"], "p_book": cons["fair_over_prob"],
                              "edge_pts": edge_pts, "books": cons["books"]}
            total, verd = scoring.score(tier, core.edge_factor(edge_pts, trusted))
            if verd != "Pass":
                entry = {"team": matchup, "player": matchup, "verdict": verd, "total": total, "tier": tier,
                         "note": note, "player_id": None, "team_abbr": home, "opp_abbr": away,
                         "game_time_utc": game.get("time_utc"), "venue": game.get("venue"), "matchup": matchup,
                         "headshot": None, "n": n, "p_model": p_model}
                entry.update(book_extra)
                sim_hits = (sum(cnt for (h, a), cnt in sim["scorelines"].items() if h + a >= n)
                            if sim else 0)
                _attach_simulation(entry, sim, sim_hits, f"{n}+ Total Goals")
                if verd == "Strong Play":
                    sgp_candidates.append((f"{n}+ Total Goals ({matchup})",
                                            (lambda h, a, N=n: h + a >= N), p_model))
                out["total_goals"].append(entry)

    if "double_chance" in prop_keys:
        # Pure combination of the SAME 3-way probabilities computed above -- no new model.
        # Model-only for now, deliberately: The Odds API has a real "double_chance" market
        # key (confirmed via their public docs), but its 3 outcomes aren't mutually
        # exclusive (unlike match_result's home/draw/away) and don't match ANY shape already
        # parsed in this codebase (unlike corners' Over/Under or either_to_score_first's
        # one-sided player market, both close siblings of existing patterns) -- no
        # ODDS_API_KEY was available in this environment to see a real response and get the
        # parsing right, so this is deferred rather than guessed. See odds.py's docstring.
        dc = core.double_chance_probs(home_exp, away_exp)
        for outcome_key, prob in dc.items():
            tier = core.double_chance_tier(prob)
            total, verd = scoring.score(tier, core.edge_factor(None, trusted))
            if verd == "Pass":
                continue
            label = {"1X": f"{home_disp} or Draw", "X2": f"{away_disp} or Draw", "12": f"{home_disp} or {away_disp}"}[outcome_key]
            entry = {"team": label, "player": label, "verdict": verd, "total": total, "tier": tier,
                     "note": note, "player_id": None, "team_abbr": home, "opp_abbr": away,
                     "game_time_utc": game.get("time_utc"), "venue": game.get("venue"), "matchup": matchup,
                     "headshot": None, "n": 1, "p_model": prob}
            if verd == "Strong Play":
                dc_pred = {"1X": (lambda h, a: h >= a), "X2": (lambda h, a: h <= a),
                           "12": (lambda h, a: h != a)}[outcome_key]
                sgp_candidates.append((f"{label} ({PROP_LABEL['double_chance']})", dc_pred, prob))
            out["double_chance"].append(entry)

    if "either_to_score" in prop_keys:
        prob = core.either_to_score_prob(home_exp, away_exp)
        tier = core.either_to_score_tier(prob)
        total, verd = scoring.score(tier, core.edge_factor(None, trusted))
        if verd != "Pass":
            entry = {"team": matchup, "player": matchup, "verdict": verd, "total": total, "tier": tier,
                     "note": note, "player_id": None, "team_abbr": home, "opp_abbr": away,
                     "game_time_utc": game.get("time_utc"), "venue": game.get("venue"), "matchup": matchup,
                     "headshot": None, "n": 1, "p_model": prob}
            if verd == "Strong Play":
                sgp_candidates.append((f"Either to Score ({matchup})",
                                        (lambda h, a: not (h == 0 and a == 0)), prob))
            out["either_to_score"].append(entry)

    if "asian_handicap" in prop_keys:
        # Model-only -- no Asian handicap market for soccer match result anywhere in The Odds
        # API (verified live against their betting-markets docs; soccer's only handicap
        # variant there is corners-specific). Reports OUR model's own fairest line, not a
        # posted one -- see core.py's asian_handicap_best_line docstring.
        best = core.asian_handicap_best_line(home_exp, away_exp)
        if best:
            line, cover, push = best
            tier = core.asian_handicap_tier(cover)
            total, verd = scoring.score(tier, core.edge_factor(None, trusted))
            if verd != "Pass":
                # Always expressed as HOME's own line (cover/push above are both computed
                # from home's side) -- a positive line here means home is the side being
                # GIVEN a head start (the model leans away), not a reason to relabel it as
                # away's line; whichever team that favors is readable from the sign alone,
                # same as any standard handicap listing.
                label = f"{home_disp} {line:+.1f}"
                push_note = f", push {push*100:.0f}%" if push else ""
                entry = {"team": label, "player": label, "verdict": verd, "total": total, "tier": tier,
                         "note": f"{note}{push_note}", "player_id": None, "team_abbr": home, "opp_abbr": away,
                         "game_time_utc": game.get("time_utc"), "venue": game.get("venue"), "matchup": matchup,
                         "headshot": None, "n": 1, "p_model": cover}
                if verd == "Strong Play":
                    sgp_candidates.append((f"{label} ({PROP_LABEL['asian_handicap']})",
                                            (lambda h, a, L=line: (h - a) + L > 0), cover))
                out["asian_handicap"].append(entry)

    if "correct_score" in prop_keys:
        props = b.props_for_game(home, away, ["correct_score"])
        by_book = props.get((home, "correct_score")) if props else None
        book_fair = None
        if by_book:
            best_book = max(by_book.values(), key=len)  # the book pricing the most scorelines
            score_keys = list(best_book.keys())
            fair = fair_probs(list(best_book.values()))
            if fair:
                book_fair = dict(zip(score_keys, fair))
        grid = core.goal_grid(home_exp, away_exp)
        top5 = sorted(grid.items(), key=lambda kv: -kv[1])[:5]
        for (h, a), model_p in top5:
            tier = core.correct_score_tier(model_p)
            edge_pts = None
            book_extra = {}
            if book_fair and (h, a) in book_fair:
                p_book = book_fair[(h, a)]
                edge_pts = round((model_p - p_book) * 100, 1)
                book_extra = {"book_line": None, "p_book": p_book, "edge_pts": edge_pts, "books": 1}
            total, verd = scoring.score(tier, core.edge_factor(edge_pts, trusted))
            if verd == "Pass":
                continue
            # `player` is the scoreline in universal home-away order ("0-3" = home 0, away 3)
            # -- but every other prop's `matchup`/`team` field reads away-first ("Barcelona @
            # Valencia", matching this app's American-sports-style convention used
            # everywhere else). Pairing that with a home-first scoreline reads backwards
            # (verified live: "Barcelona @ Valencia: 0-3" invites misreading as Barcelona 0 /
            # Valencia 3). correct_score alone uses a home-first "home vs away" label instead
            # so the two halves of its own line agree with each other, without changing the
            # scoreline's universal digit order.
            score_matchup = f"{home_disp} vs {away_disp}"
            entry = {"team": score_matchup, "player": f"{h}-{a}", "verdict": verd, "total": total, "tier": tier,
                     "note": note, "player_id": None, "team_abbr": home, "opp_abbr": away,
                     "game_time_utc": game.get("time_utc"), "venue": game.get("venue"), "matchup": score_matchup,
                     "headshot": None, "n": 1, "p_model": model_p}
            entry.update(book_extra)
            _attach_simulation(entry, sim, sim["scorelines"].get((h, a), 0) if sim else 0, f"{h}-{a}")
            if verd == "Strong Play":
                sgp_candidates.append((f"{h}-{a} ({score_matchup})",
                                        (lambda hh, aa, h0=h, a0=a: hh == h0 and aa == a0), model_p))
            out["correct_score"].append(entry)

    if "sgp" in prop_keys and len(sgp_candidates) >= 2:
        # Cap at 2 legs from the SAME match, both Strong Play already -- same conservative
        # "1-2 leg" ceiling this project's other parlay guidance already uses, tightened
        # further here since combining legs invites over-reach even with real correlation
        # math backing it. Picks the 2 highest-marginal-probability candidates, not an
        # arbitrary pair -- see common/simulate.py's simulate_joint_predicates for what the
        # resulting joint probability does and doesn't capture.
        top2 = sorted(sgp_candidates, key=lambda c: -c[2])[:2]
        (label_a, pred_a, p_a), (label_b, pred_b, p_b) = top2
        joint = simulate_joint_predicates(home_exp, away_exp, [pred_a, pred_b],
                                           trials=getattr(b.args, "sim_trials", 10_000))
        naive = p_a * p_b
        tier = core.sgp_tier(joint["hit_rate"])
        total, verd = scoring.score(tier, 0)
        if verd != "Pass":
            entry = {
                "team": matchup, "player": f"{label_a} + {label_b}", "verdict": verd,
                "total": total, "tier": tier,
                "note": f"correlated joint probability from {joint['trials']} trials, vs. "
                        f"{naive*100:.1f}% if these 2 legs were independent",
                "player_id": None, "team_abbr": home, "opp_abbr": away, "game_time_utc": game.get("time_utc"),
                "venue": game.get("venue"), "matchup": matchup, "headshot": None, "n": 1,
                "p_model": joint["hit_rate"],
            }
            out["sgp"].append(entry)


def evaluate_corners(b: Bundle, game: dict, out: dict):
    """Total match corners -- a real count stat (genuine N+ threshold, unlike every other
    new prop added 2026-09-15), but with NO closed-form model the way goals has: each team's
    own recent-completed-games corner rate (see Bundle.team_corner_rate) stands in for
    attack/defense strength, blended simply (no Bayesian shrinkage the way goals' model gets
    -- the sample here is already small enough, 10 games max, that adding a second layer of
    approximation on top isn't worth it for a first build). None from either team -> skip
    this game entirely rather than guess."""
    home, away = game["home"], game["away"]
    home_c, away_c = b.team_corner_rate(home), b.team_corner_rate(away)
    if not home_c or not away_c:
        return
    home_disp, away_disp = team_display(home, b.league), team_display(away, b.league)
    matchup = f"{away_disp} @ {home_disp}"
    lam = (home_c["won_avg"] + away_c["conceded_avg"]) / 2 + (away_c["won_avg"] + home_c["conceded_avg"]) / 2
    tier = core.corners_tier(lam)
    bt = best_threshold(lam)
    if not bt:
        return
    n, p_model = bt
    q = b.props_for_game(home, away, ["corners"]).get((home, "corners")) if b.args.odds else None
    cons = consensus_line(q) if q else None
    edge_pts = None
    book_extra = {}
    if cons and cons.get("line") is not None:
        e = edge(lam, cons["line"], cons["fair_over_prob"])
        edge_pts = e["edge_pts"]
        book_extra = {"book_line": cons["line"], "p_book": cons["fair_over_prob"],
                      "edge_pts": edge_pts, "books": cons["books"]}
    total, verd = scoring.score(tier, core.edge_factor(edge_pts, False))
    if verd == "Pass":
        return
    entry = {"team": matchup, "player": matchup, "verdict": verd, "total": total, "tier": tier,
             "note": f"corners model (home {home_c['won_avg']:.1f}/{home_c['conceded_avg']:.1f} "
             f"won/conceded over {home_c['games']}g, away {away_c['won_avg']:.1f}/{away_c['conceded_avg']:.1f} "
             f"over {away_c['games']}g)",
             "player_id": None, "team_abbr": home, "opp_abbr": away, "game_time_utc": game.get("time_utc"),
             "venue": game.get("venue"), "matchup": matchup, "headshot": None, "n": n, "p_model": p_model}
    entry.update(book_extra)
    out["corners"].append(entry)


def evaluate_goal_method(b: Bundle, game: dict, out: dict):
    """First-goal-method, ONE shared league-scoped distribution for the whole slate (see
    Bundle.league_goal_method_counts) applied to every game requested -- not match-specific.
    Model-only, no market/edge -- see core.py's GOAL_METHODS docstring."""
    probs = core.goal_method_probs(b.league_goal_method_counts())
    total_sampled = sum(b.league_goal_method_counts().values())
    if not probs or total_sampled < GOAL_METHOD_MIN_SAMPLE:
        return
    home, away = game["home"], game["away"]
    home_disp, away_disp = team_display(home, b.league), team_display(away, b.league)
    matchup = f"{away_disp} @ {home_disp}"
    labels = {"header": "Header", "free_kick": "Free Kick", "shot": "Shot",
              "own_goal": "Own Goal", "no_goal": "No Goal"}
    for method, prob in probs.items():
        tier = core.goal_method_tier(prob)
        total, verd = scoring.score(tier, core.edge_factor(None, False))
        if verd == "Pass":
            continue
        entry = {"team": labels[method], "player": labels[method], "verdict": verd, "total": total, "tier": tier,
                 "note": f"league-wide sample, {total_sampled} matches classified (not match-specific)",
                 "player_id": None, "team_abbr": home, "opp_abbr": away, "game_time_utc": game.get("time_utc"),
                 "venue": game.get("venue"), "matchup": matchup, "headshot": None, "n": 1, "p_model": prob}
        out["goal_method"].append(entry)


def evaluate(args):
    """Returns (game_headers, out, blocked) -- same shape as every other sport's evaluate."""
    b = Bundle(args)
    out = defaultdict(list)
    blocked = []
    game_headers = []

    player_props = [pk for pk in args.props
                    if pk in ("goals", "assists", "shots", "goalscorer",
                              "either_to_assist", "either_to_score_first")]
    match_props = [pk for pk in args.props
                   if pk in ("match_result", "btts", "correct_score", "ml",
                             "double_chance", "either_to_score", "asian_handicap", "sgp",
                             "total_goals")]
    corners_requested = "corners" in args.props
    goal_method_requested = "goal_method" in args.props

    games = [g for g in b.schedule if not args.teams or g["home"] in args.teams or g["away"] in args.teams]
    for g in games:
        try:
            h2h = espn_api.get_head_to_head(g["home"], g["away"], b.league)
        except Exception as e:
            print(f"[soccer] head-to-head unavailable for {g['away']}/{g['home']} ({e})")
            h2h = []
        game_headers.append({"away": team_display(g["away"], b.league), "home": team_display(g["home"], b.league),
                              "venue": g.get("venue"), "away_sp": None, "home_sp": None, "h2h": h2h})
        if player_props:
            for team, opp in ((g["home"], g["away"]), (g["away"], g["home"])):
                if args.teams and team not in args.teams:
                    continue
                if team in b.unverified_teams:
                    blocked.append((team_display(team, b.league), "(entire team)",
                                     "RotoWire injury feed unavailable this run -- excluded, no coverage"))
                    continue
                evaluate_offense(b, g, team, opp, player_props, out, blocked)
        if match_props:
            evaluate_match_props(b, g, match_props, out)
        if corners_requested:
            evaluate_corners(b, g, out)
        if goal_method_requested:
            evaluate_goal_method(b, g, out)

    return game_headers, out, blocked


def build_report(args, out, blocked):
    min_score_note = f"(showing only legs with Total Score >= {args.min_score})" if args.min_score > 1 else None
    categories = []
    parlay_legs = []
    for pk in args.props:
        rows = sorted(out.get(pk, []), key=lambda r: (-r["total"], -(r.get("p_model") or 0)))
        rows = [r for r in rows if r["total"] >= args.min_score]
        if not rows:
            continue
        categories.append({"key": pk, "label": PROP_LABEL[pk], "rows": rows,
                            "no_threshold": pk in core.NO_THRESHOLD_PROPS,
                            "team_only": pk in core.TEAM_ONLY_PROPS})
        for r in rows:
            if r.get("p_model") is not None:
                tag = PROP_LABEL[pk] if pk in core.NO_THRESHOLD_PROPS else f"{r['n']}+ {PROP_LABEL[pk]}"
                leg_name = r["team"] if pk in core.TEAM_ONLY_PROPS else f"{r['team']}: {r['player']}"
                parlay_legs.append((f"{leg_name} {tag}", r["p_model"]))

    parlay = None
    if args.parlay_math and parlay_legs:
        joint = 1.0
        for _, p in parlay_legs:
            joint *= p
        fair_american = (100 / joint - 100) if joint > 0 else float("inf")
        parlay = {"legs": len(parlay_legs), "joint_pct": joint * 100, "fair_american": fair_american}

    blocked_out = [{"team": team, "player": name, "reason": reason}
                   for team, name, reason in sorted(set(blocked))]

    return {"min_score_note": min_score_note, "categories": categories, "parlay": parlay, "blocked": blocked_out}


def print_report(game_headers, report, args):
    for gh in game_headers:
        print(f"\n== {gh['away']} @ {gh['home']} ({gh['venue']}) ==")

    print("\n" + "=" * 60)
    if report["min_score_note"]:
        print(report["min_score_note"])
    for cat in report["categories"]:
        print(f"\n**{cat['label']}**")
        for r in cat["rows"]:
            tag = cat["label"] if cat["no_threshold"] else f"{r['n']}+ {cat['label']}"
            line = f"{r['team']} {tag}" if cat["team_only"] else f"{r['team']}: {r['player']} {tag}"
            extras = [r["verdict"], f"score {r['total']}"]
            if r.get("p_model") is not None:
                extras.append(f"model {r['p_model']*100:.0f}%")
            if r.get("book_line") is not None:
                extras.append(f"book line {r['book_line']} @ {r['p_book']*100:.0f}% fair")
            elif r.get("p_book") is not None:
                label = "book (NOT devigged)" if r.get("not_devigged") else "book"
                extras.append(f"{label} {r['p_book']*100:.0f}%")
            if r.get("edge_pts") is not None:
                extras.append(f"edge {r['edge_pts']:+.1f} pts")
            print(f"{line}   [{' | '.join(extras)}]")
    if report["parlay"]:
        p = report["parlay"]
        print(f"\n**Parlay math** -- {p['legs']} legs above, treated as independent:")
        print(f"  joint model probability = {p['joint_pct']:.2f}%   ->  fair odds about +{p['fair_american']:,.0f}")
        print("  Each leg is far from certain on its own; multiplied deep that is a lottery ticket regardless of pick quality.")
        print("  Same-game legs are also correlated (they win and lose together), which this simple product ignores.")
    if report["blocked"]:
        print("\n**Not in Lineup / Blocked (injury gate)**")
        for b in report["blocked"]:
            print(f"{b['team']}: {b['player']} -- {b['reason']}")
