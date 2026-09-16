"""
NHL game-day prop pipeline. Mirrors sports/nfl/checklist.py's structure (Bundle /
evaluate_skaters / evaluate_moneyline / evaluate / build_report / print_report), with real,
documented divergences:

  1. Goalies are NEVER routed through RELEVANT_POSITIONS/evaluate_skaters -- they get their
     own evaluate_goalies, the same way MLB's probable pitcher is evaluated separately from
     its hitter loop (a distinct role, not a position filter on a shared loop).
  2. Two genuinely new data-cost profiles beyond the cheap one-call-per-team club_stats:
     Power Play Points needs one extra per-player landing-page call (only when that prop is
     requested), and Blocked Shots needs a per-player recent-completed-games boxscore
     aggregation (the same real cost profile as sports/soccer/checklist.py's Corners prop --
     no season aggregate exists anywhere for this stat, see nhl_api.py's docstring).
  3. Goal Method reuses soccer's exact "pool real per-game reads across today's playing
     teams' recent completed games into ONE shared distribution" design
     (evaluate_goal_method/league_goal_shot_type_counts here == soccer's
     evaluate_goal_method/league_goal_method_counts) -- fed by NHL.com's real structured
     shotType field instead of soccer's text-classified commentary, so there's no
     classification-error risk here, just the same small-sample-per-match reasoning for why
     it's pooled rather than match-specific.
  4. goalscorer's book-line handling is ADAPTIVE, not a hardcoded NO_DEVIG_MARKETS entry (see
     sports/nhl/odds.py's module docstring for why): if a real no_price shows up in the
     pulled quotes, devig normally via consensus_yesno; if not, fall back to soccer's raw-
     implied not_devigged approach. Works correctly either way without guessing NHL's real
     market shape in advance.
"""
from __future__ import annotations

from collections import defaultdict

from common import scoring
from common.names import norm_name
from common.odds_math import american_to_implied, consensus_line, consensus_yesno
from common.poisson import best_threshold, edge, poisson_p_at_least
from common.team_rating import log5, pythagorean_win_pct

from . import core, injuries, nhl_api
from . import odds as nhl_odds
from .teams import team_display

PROP_LABEL = {
    "goals": "Goals", "assists": "Assists", "points": "Points",
    "shots_on_goal": "Shots on Goal", "blocked_shots": "Blocked Shots",
    "power_play_points": "Power Play Points", "goalscorer": "Anytime Goalscorer",
    "saves": "Saves", "goal_method": "Goal Method", "ml": "Moneyline",
}
MIN_G = 20  # ~25% of an 82-game season, same proportion convention every other sport's floor uses
MIN_GS = 3  # goalie starts floor, matching soccer's MIN_STARTS for an even-scarcer-appearances role
BLOCKED_SHOTS_SAMPLE_GAMES = 10  # a player's own last-N completed team games sampled for their
# blocked-shots rate -- same "recent, not full-season" sampling soccer's Corners prop uses.
BLOCKED_SHOTS_MIN_SAMPLE_GAMES = 3  # below this many real games actually played (not just on
# the schedule -- a scratched/injured player's own games list can be thinner), skip the prop
# entirely rather than estimate from 1-2 games.
GOAL_METHOD_SAMPLE_GAMES_PER_TEAM = 10  # each of today's playing teams contributes up to this
# many of their own recent completed games to ONE shared, pooled shot-type distribution.
GOAL_METHOD_MIN_SAMPLE = 15  # below this many total classified goals, don't report at all --
# hockey's higher scoring rate than soccer means this floor can be a bit higher for the same
# "never present a thin categorical split as if it were reliable" reasoning.


class Bundle:
    def __init__(self, args):
        self.args = args
        self.season = args.season
        self.season_key = args.season * 10000 + (args.season + 1)  # NHL.com's own season-key
        # format is the combined start+end year, e.g. 20252026 for the season that started in
        # 2025 -- args.season stays a bare start year for consistency with every other sport's
        # --season flag; this module converts at the point of use, not at the CLI boundary.
        self.schedule = nhl_api.get_schedule(args.date)
        teams_in_play = sorted({t for g in self.schedule for t in (g["home"], g["away"])})
        want = set(args.teams) if args.teams else set(teams_in_play)
        self.eval_teams = [t for t in teams_in_play if t in want]
        if self.eval_teams:
            self.gate, self.unverified_teams = injuries.build_gate(self.eval_teams)
        else:
            self.gate, self.unverified_teams = None, set()
        self.odds_events = nhl_odds.get_events() if args.odds else []
        self.standings = nhl_api.get_standings() if "ml" in args.props else {}
        self._roster_cache: dict[str, list[dict]] = {}
        self._club_stats_cache: dict[str, dict] = {}
        self._pp_points_cache: dict[int, int | None] = {}
        self._team_schedule_cache: dict[str, list[str]] = {}
        self._boxscore_cache: dict[str, dict[int, int]] = {}
        self._goal_types_cache: dict[str, list[str]] = {}
        self._goal_method_counts: dict[str, int] | None = None
        self._props_cache: dict[tuple, dict] = {}

    def roster_for(self, team: str) -> list[dict]:
        if team not in self._roster_cache:
            try:
                self._roster_cache[team] = nhl_api.get_team_roster(team)
            except Exception as e:
                print(f"[nhl] roster pull failed for {team} ({e})")
                self._roster_cache[team] = []
        return self._roster_cache[team]

    def club_stats_for(self, team: str) -> dict:
        if team not in self._club_stats_cache:
            try:
                self._club_stats_cache[team] = nhl_api.get_club_stats(team, self.season_key)
            except Exception as e:
                print(f"[nhl] club stats pull failed for {team} ({e})")
                self._club_stats_cache[team] = {"skaters": {}, "goalies": {}}
        return self._club_stats_cache[team]

    def power_play_points_for(self, player_id) -> int | None:
        if player_id not in self._pp_points_cache:
            try:
                self._pp_points_cache[player_id] = nhl_api.get_power_play_points(player_id)
            except Exception:
                self._pp_points_cache[player_id] = None
        return self._pp_points_cache[player_id]

    def recent_completed_games(self, team: str, max_games: int) -> list[str]:
        if team not in self._team_schedule_cache:
            try:
                sched = nhl_api.get_team_schedule(team, self.season_key)
            except Exception as e:
                print(f"[nhl] team schedule pull failed for {team} ({e})")
                sched = []
            self._team_schedule_cache[team] = [g["game_id"] for g in sched if g["completed"]]
        return self._team_schedule_cache[team][-max_games:]

    def boxscore_for(self, game_id: str) -> dict[int, int]:
        if game_id not in self._boxscore_cache:
            try:
                self._boxscore_cache[game_id] = nhl_api.get_boxscore_blocked_shots(game_id)
            except Exception:
                self._boxscore_cache[game_id] = {}
        return self._boxscore_cache[game_id]

    def player_blocked_shots_rate(self, player_id, team: str) -> dict | None:
        """-> {"per_g": float, "games": int} from this player's own last
        BLOCKED_SHOTS_SAMPLE_GAMES completed TEAM games -- only counting games where this
        specific player actually has a boxscore row (a scratch/call-up's own real appearance
        count can be thinner than the team's schedule alone suggests). None below
        BLOCKED_SHOTS_MIN_SAMPLE_GAMES real appearances -- never estimate from 1-2 games."""
        total = games = 0
        for game_id in self.recent_completed_games(team, BLOCKED_SHOTS_SAMPLE_GAMES):
            box = self.boxscore_for(game_id)
            if player_id in box:
                total += box[player_id]
                games += 1
        if games < BLOCKED_SHOTS_MIN_SAMPLE_GAMES:
            return None
        return {"per_g": total / games, "games": games}

    def league_goal_shot_type_counts(self) -> dict[str, int]:
        """-> {shot_type: count} pooled across every team in self.eval_teams' own recent
        completed games (deduped by game id, since two of today's teams may share a
        historical meeting). ONE shared distribution for the whole slate, computed once per
        Bundle -- see core.py's goal_method_probs docstring for why this is pooled, not
        match-specific."""
        if self._goal_method_counts is None:
            counts: dict[str, int] = {}
            seen: set[str] = set()
            for team in self.eval_teams:
                for game_id in self.recent_completed_games(team, GOAL_METHOD_SAMPLE_GAMES_PER_TEAM):
                    if game_id in seen:
                        continue
                    seen.add(game_id)
                    if game_id not in self._goal_types_cache:
                        try:
                            self._goal_types_cache[game_id] = nhl_api.get_game_goal_shot_types(game_id)
                        except Exception:
                            self._goal_types_cache[game_id] = []
                    for shot_type in self._goal_types_cache[game_id]:
                        counts[shot_type] = counts.get(shot_type, 0) + 1
            self._goal_method_counts = counts
        return self._goal_method_counts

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
                    self._props_cache[cache_key] = nhl_odds.get_event_props(ev["event_id"], prop_keys)
                except Exception as e:
                    print(f"[odds] {home}/{away} props unavailable: {e}")
                    self._props_cache[cache_key] = {}
        return self._props_cache[cache_key]


def evaluate_skaters(b: Bundle, game: dict, team: str, opp_team: str, prop_keys: list[str],
                      out: dict, blocked: list):
    matchup = f"{team_display(game['away'])} @ {team_display(game['home'])}"
    props = b.props_for_game(game["home"], game["away"], prop_keys)
    skater_stats = b.club_stats_for(team)["skaters"]

    for r in b.roster_for(team):
        if r["bucket"] not in ("F", "D"):
            continue
        relevant = [pk for pk in prop_keys if pk in core.RELEVANT_POSITIONS]
        if not relevant:
            continue
        chk = b.gate.check(r["name"], team)
        if chk["blocked"]:
            blocked.append((team_display(team), r["name"], chk["reason"]))
            continue
        stats = skater_stats.get(r["player_id"])
        if not stats or stats["games"] < MIN_G:
            continue
        gp = stats["games"]

        for pk in relevant:
            if pk == "blocked_shots":
                bs = b.player_blocked_shots_rate(r["player_id"], team)
                if not bs:
                    continue
                rate = bs["per_g"]
                note = f"{bs['games']} recent games sampled (blocked shots have no season aggregate)"
            elif pk == "power_play_points":
                pp_points = b.power_play_points_for(r["player_id"])
                if pp_points is None:
                    continue
                rate = pp_points / gp
                note = f"{gp} GP in {b.season}-{b.season + 1}"
            else:
                stat_field = "goals" if pk == "goalscorer" else {
                    "goals": "goals", "assists": "assists", "points": "points",
                    "shots_on_goal": "shots",
                }[pk]
                total_stat = stats.get(stat_field)
                if total_stat is None:
                    continue
                rate = total_stat / gp
                note = f"{gp} GP in {b.season}-{b.season + 1}"

            tier = core.TIER_FN[pk](rate)
            opp_vuln = core.opponent_vuln(opp_team, pk)
            form = core.recent_form_factor(None, pk, rate) if b.args.form else 0

            entry = {"team": team_display(team), "player": r["name"], "tier": tier,
                     "note": note, "player_id": r["player_id"], "team_abbr": team,
                     "opp_abbr": opp_team, "game_time_utc": game.get("time_utc"),
                     "venue": game.get("venue"), "matchup": matchup, "headshot": None}

            if pk == "goalscorer":
                p = poisson_p_at_least(rate, 1)
                entry.update({"n": 1, "p_model": p})
            else:
                bt = best_threshold(rate)
                if not bt:
                    continue
                entry.update({"n": bt[0], "p_model": bt[1]})

            edge_pts = None
            q = props.get((norm_name(r["name"]), pk)) if props else None
            if q:
                if pk == "goalscorer":
                    # Adaptive: devig normally if a real no_price came back, otherwise fall
                    # back to raw implied probability (see checklist.py's module docstring
                    # and odds.py's -- NHL's market shape here is genuinely unverified).
                    if any(x.get("no_price") is not None for x in q):
                        cons = consensus_yesno(q)
                        if cons and cons.get("fair_yes_prob") is not None:
                            p_book = cons["fair_yes_prob"]
                            edge_pts = round((entry["p_model"] - p_book) * 100, 1)
                            entry.update({"book_line": None, "p_book": p_book,
                                          "edge_pts": edge_pts, "books": cons["books"]})
                    else:
                        raw_probs = [x for x in (american_to_implied(o.get("yes_price")) for o in q) if x is not None]
                        if raw_probs:
                            p_book = sum(raw_probs) / len(raw_probs)
                            edge_pts = round((entry["p_model"] - p_book) * 100, 1)
                            entry.update({"book_line": None, "p_book": p_book, "edge_pts": edge_pts,
                                          "books": len(raw_probs), "not_devigged": True})
                else:
                    cons = consensus_line(q)
                    if cons and cons.get("line") is not None:
                        e = edge(rate, cons["line"], cons["fair_over_prob"])
                        edge_pts = e["edge_pts"]
                        entry.update({"book_line": cons["line"], "p_book": cons["fair_over_prob"],
                                      "edge_pts": edge_pts, "books": cons["books"]})

            total, verd = scoring.score(tier, opp_vuln, form)
            if verd == "Pass":
                continue
            entry["total"], entry["verdict"] = total, verd
            out[pk].append(entry)


def evaluate_goalies(b: Bundle, game: dict, team: str, opp_team: str, out: dict, blocked: list):
    matchup = f"{team_display(game['away'])} @ {team_display(game['home'])}"
    goalie_stats = b.club_stats_for(team)["goalies"]

    for r in b.roster_for(team):
        if r["bucket"] != "G":
            continue
        chk = b.gate.check(r["name"], team)
        if chk["blocked"]:
            blocked.append((team_display(team), r["name"], chk["reason"]))
            continue
        stats = goalie_stats.get(r["player_id"])
        if not stats or stats["games_started"] < MIN_GS:
            continue
        gs = stats["games_started"]
        rate = stats["saves"] / gs
        tier = core.saves_tier(rate)
        opp_vuln = core.opponent_vuln(opp_team, "saves")
        form = core.recent_form_factor(None, "saves", rate) if b.args.form else 0
        total, verd = scoring.score(tier, opp_vuln, form)
        if verd == "Pass":
            continue
        # max_n=40 -- unlike every skater prop (0-4/game), a starting goalie's real saves
        # rate is 20-35/game; common.poisson.best_threshold's default max_n=4 would silently
        # cap the search and always report a meaningless "4+ Saves at ~100%" instead of a
        # real threshold (found live during this build -- same reasoning soccer's pitcher
        # strikeouts prop already uses max_n=10 instead of the default).
        bt = best_threshold(rate, max_n=40)
        if not bt:
            continue
        entry = {"team": team_display(team), "player": r["name"], "verdict": verd, "total": total,
                 "tier": tier, "note": f"{gs} starts in {b.season}-{b.season + 1}",
                 "player_id": r["player_id"], "team_abbr": team, "opp_abbr": opp_team,
                 "game_time_utc": game.get("time_utc"), "venue": game.get("venue"),
                 "matchup": matchup, "headshot": None, "n": bt[0], "p_model": bt[1]}
        out["saves"].append(entry)


def evaluate_goal_method(b: Bundle, game: dict, out: dict):
    """ONE shared, pooled shot-type distribution for the whole slate, applied to every game
    requested -- not match-specific. See core.py's goal_method_probs docstring."""
    counts = b.league_goal_shot_type_counts()
    total_sampled = sum(counts.values())
    probs = core.goal_method_probs(counts)
    if not probs or total_sampled < GOAL_METHOD_MIN_SAMPLE:
        return
    matchup = f"{team_display(game['away'])} @ {team_display(game['home'])}"
    for shot_type, prob in probs.items():
        tier = core.goal_method_tier(prob)
        total, verd = scoring.score(tier, 0)
        if verd == "Pass":
            continue
        label = shot_type.replace("-", " ").title()
        # `team` holds the matchup and `player` holds the shot-type label -- same split
        # soccer's correct_score uses (team=matchup, player=scoreline) so the printed line
        # doesn't read as a redundant "Wrist: Wrist" the way team=player=label would.
        entry = {"team": matchup, "player": label, "verdict": verd, "total": total, "tier": tier,
                 "note": f"pooled sample, {total_sampled} goals classified (not match-specific)",
                 "player_id": None, "team_abbr": game["home"], "opp_abbr": game["away"],
                 "game_time_utc": game.get("time_utc"), "venue": game.get("venue"),
                 "matchup": matchup, "headshot": None, "n": 1, "p_model": prob}
        out["goal_method"].append(entry)


def evaluate_moneyline(b: Bundle, game: dict, out: dict, teams_filter: list[str] | None = None):
    """Team-level game-winner pick -- no roster, no player, no injury gate (same reasoning as
    every other sport's moneyline -- see sports/nfl/core.py's PYTHAGOREAN_EXPONENT docstring)."""
    home, away = game["home"], game["away"]
    home_rec, away_rec = b.standings.get(home), b.standings.get(away)
    if not home_rec or not away_rec:
        return  # no standings data for one/both teams this run -- never fabricate a win%
    home_pyth = pythagorean_win_pct(home_rec["scored"], home_rec["allowed"], core.PYTHAGOREAN_EXPONENT)
    away_pyth = pythagorean_win_pct(away_rec["scored"], away_rec["allowed"], core.PYTHAGOREAN_EXPONENT)
    home_win_prob = log5(home_pyth, away_pyth)
    matchup = f"{team_display(away)} @ {team_display(home)}"
    props = b.props_for_game(home, away, ["ml"])

    for team, opp, win_prob in ((home, away, home_win_prob), (away, home, 1 - home_win_prob)):
        if teams_filter and team not in teams_filter:
            continue
        tier = core.ml_tier(win_prob)
        total, verd = scoring.score(tier, 0)  # 0 = stubbed home-ice factor
        if verd == "Pass":
            continue
        entry = {"team": team_display(team), "player": team_display(team), "verdict": verd,
                 "total": total, "tier": tier,
                 "note": f"Pythagorean win% (goals scored/allowed, exponent {core.PYTHAGOREAN_EXPONENT})",
                 "player_id": None, "team_abbr": team, "opp_abbr": opp,
                 "game_time_utc": game.get("time_utc"), "venue": game.get("venue"),
                 "matchup": matchup, "headshot": None, "n": 1, "p_model": win_prob}
        q = props.get((team, "ml")) if props else None
        cons = consensus_yesno(q) if q else None
        if cons and cons.get("fair_yes_prob") is not None:
            p_book = cons["fair_yes_prob"]
            entry.update({"book_line": None, "p_book": p_book,
                          "edge_pts": round((win_prob - p_book) * 100, 1), "books": cons["books"]})
        out["ml"].append(entry)


def evaluate(args):
    """Returns (game_headers, out, blocked) -- same shape as every other sport's evaluate."""
    b = Bundle(args)
    out = defaultdict(list)
    blocked = []
    game_headers = []

    skater_props = [pk for pk in args.props if pk in core.RELEVANT_POSITIONS]
    goalies_requested = "saves" in args.props
    goal_method_requested = "goal_method" in args.props

    games = [g for g in b.schedule if not args.teams or g["home"] in args.teams or g["away"] in args.teams]
    for g in games:
        try:
            h2h = nhl_api.get_head_to_head(g["home"], g["away"])
        except Exception as e:
            print(f"[nhl] head-to-head unavailable for {g['away']}/{g['home']} ({e})")
            h2h = []
        game_headers.append({"away": team_display(g["away"]), "home": team_display(g["home"]),
                              "venue": g.get("venue"), "away_sp": None, "home_sp": None, "h2h": h2h})
        for team, opp in ((g["home"], g["away"]), (g["away"], g["home"])):
            if args.teams and team not in args.teams:
                continue
            if team in b.unverified_teams:
                blocked.append((team_display(team), "(entire team)",
                                 "RotoWire injury feed unavailable this run -- excluded, no coverage"))
                continue
            if skater_props:
                evaluate_skaters(b, g, team, opp, skater_props, out, blocked)
            if goalies_requested:
                evaluate_goalies(b, g, team, opp, out, blocked)
        if "ml" in args.props:
            evaluate_moneyline(b, g, out, args.teams)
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
                extras.append(f"{label} {r['p_book']*100:.0f}% fair")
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
