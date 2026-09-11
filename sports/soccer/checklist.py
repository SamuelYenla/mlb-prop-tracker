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
}
MIN_STARTS = 3  # early-season floor -- most leagues have only played 2-4 games as of this build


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
            stat_field = "goals" if pk == "goalscorer" else {"goals": "goals", "assists": "assists",
                                                               "shots": "shots_on_target"}[pk]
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
            if pk == "goalscorer":
                p = poisson_p_at_least(rate, 1)
                extra.update({"n": 1, "p_model": p})
                q = props.get((norm_name(r["name"]), "goalscorer")) if props else None
                if q:
                    raw_probs = [x for x in (american_to_implied(o.get("price")) for o in q) if x is not None]
                    if raw_probs:
                        p_book = sum(raw_probs) / len(raw_probs)
                        edge_pts = round((p - p_book) * 100, 1)
                        extra.update({"book_line": None, "p_book": p_book, "edge_pts": edge_pts,
                                      "books": len(raw_probs), "not_devigged": True})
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
            out["btts"].append(entry)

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
            out["correct_score"].append(entry)


def evaluate(args):
    """Returns (game_headers, out, blocked) -- same shape as every other sport's evaluate."""
    b = Bundle(args)
    out = defaultdict(list)
    blocked = []
    game_headers = []

    player_props = [pk for pk in args.props if pk in ("goals", "assists", "shots", "goalscorer")]
    match_props = [pk for pk in args.props if pk in ("match_result", "btts", "correct_score", "ml")]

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
