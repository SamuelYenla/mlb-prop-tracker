"""
CFB game-day prop pipeline.

Pipeline (in this order, on purpose -- mirrors sports/nfl/checklist.py):
  1. schedule                            (ESPN scoreboard, FBS games only)
  2. INJURY GATE                         (RotoWire injury news feed; hard block; SINGLE
                                           source, and a different vendor than NFL's ESPN-
                                           based one -- see sports/cfb/injuries.py)
  3. season stats, per relevant player   (ESPN athlete career-by-season stats)
  4. optional: posted lines              (The Odds API)  -> edge in percentage points
  5. score -> verdict -> threshold -> structured report

Structurally different from NFL in two ways, both documented where they're decided:
  - Games-played comes from the team's own schedule (games_played_so_far), not a GP stat
    field -- CFB's stats endpoint has none (see sports/cfb/espn_api.py).
  - No `on_active_roster` filter -- CFB's roster response has no reliable active/practice-
    squad distinction the way NFL's does, so every rostered player is presumptively
    evaluable (subject to the injury gate and MIN_G below).
"""
from __future__ import annotations

from collections import defaultdict

from common import scoring
from common.names import norm_name
from common.normal_model import best_threshold_continuous, edge_normal
from common.odds_math import consensus_line, consensus_yesno
from common.poisson import best_threshold, edge, poisson_p_at_least
from common.team_rating import log5, pythagorean_win_pct

from . import core, espn_api, injuries
from . import odds as cfb_odds
from .teams import team_display

PROP_LABEL = {
    "pass_yds": "Passing Yards", "pass_td": "Passing TDs", "int": "Interceptions",
    "rush_yds": "Rushing Yards", "rush_td": "Rushing TDs",
    "rec_yds": "Receiving Yards", "rec": "Receptions", "rec_td": "Receiving TDs",
    "anytime_td": "Anytime TD", "ml": "Moneyline",
}
MIN_G = 3  # ~25% of a 12-game regular season, same proportion MLB/NFL's MIN_G use


class Bundle:
    def __init__(self, args):
        self.args = args
        self.season = args.season
        self.schedule = espn_api.get_schedule(args.date)
        teams_in_play = sorted({t for g in self.schedule for t in (g["home"], g["away"])})
        want = set(args.teams) if args.teams else set(teams_in_play)
        self.eval_teams = [t for t in teams_in_play if t in want]
        if self.eval_teams:
            self.gate, self.unverified_teams = injuries.build_gate(self.eval_teams)
        else:
            self.gate, self.unverified_teams = None, set()
        self.odds_events = cfb_odds.get_events() if args.odds else []
        self.standings = espn_api.get_standings() if "ml" in args.props else {}
        self._roster_cache: dict[str, list[dict]] = {}
        self._stats_cache: dict[str, dict | None] = {}
        self._gp_cache: dict[str, int] = {}
        self._props_cache: dict[tuple, dict] = {}

    def roster_for(self, team: str) -> list[dict]:
        if team not in self._roster_cache:
            try:
                self._roster_cache[team] = espn_api.get_team_roster(team)
            except Exception as e:
                print(f"[cfb] roster pull failed for {team} ({e})")
                self._roster_cache[team] = []
        return self._roster_cache[team]

    def games_played(self, team: str) -> int:
        if team not in self._gp_cache:
            try:
                self._gp_cache[team] = espn_api.games_played_so_far(team, self.season)
            except Exception as e:
                print(f"[cfb] schedule pull failed for {team} ({e}); treating as 0 games played")
                self._gp_cache[team] = 0
        return self._gp_cache[team]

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
                    self._props_cache[cache_key] = cfb_odds.get_event_props(ev["event_id"], prop_keys)
                except Exception as e:
                    print(f"[odds] {home}/{away} props unavailable: {e}")
                    self._props_cache[cache_key] = {}
        return self._props_cache[cache_key]


def evaluate_offense(b: Bundle, game: dict, team: str, opp_team: str, prop_keys: list[str],
                      out: dict, blocked: list):
    matchup = f"{team_display(game['away'])} @ {team_display(game['home'])}"
    props = b.props_for_game(game["home"], game["away"], prop_keys)
    gp = b.games_played(team)
    if gp < MIN_G:
        return  # whole team's sample too small this season -- not a per-player decision

    for r in b.roster_for(team):
        relevant = [pk for pk in prop_keys
                    if pk in core.RELEVANT_POSITIONS and r["position"] in core.RELEVANT_POSITIONS[pk]]
        if not relevant:
            continue
        chk = b.gate.check(r["name"], team)
        if chk["blocked"]:
            blocked.append((team_display(team), r["name"], chk["reason"]))
            continue
        stats = b.season_stats(r["player_id"])
        if not stats:
            continue

        for pk in relevant:
            if pk == "anytime_td":
                total_stat = stats.get("rush_td", 0) + stats.get("rec_td", 0)
            else:
                total_stat = stats.get(pk)
            if total_stat is None:
                continue
            rate = total_stat / gp
            tier = core.TIER_FN[pk](rate)
            opp_vuln = core.opponent_vuln(opp_team, pk)
            form = core.recent_form_factor(None, pk, rate)
            total, verd = scoring.score(tier, opp_vuln, form)
            if verd == "Pass":
                continue

            entry = {"team": team_display(team), "player": r["name"], "verdict": verd, "total": total,
                     "tier": tier, "note": f"{gp} GP in {b.season}", "player_id": r["player_id"],
                     "team_abbr": team, "opp_abbr": opp_team, "game_time_utc": game.get("time_utc"),
                     "venue": game.get("venue"), "matchup": matchup, "headshot": r.get("headshot")}

            model = core.PROP_MODEL[pk]
            sd = None
            if pk == "anytime_td":
                p = poisson_p_at_least(rate, 1)
                entry.update({"n": 1, "p_model": p})
            elif model == "poisson":
                bt = best_threshold(rate)
                if not bt:
                    continue
                entry.update({"n": bt[0], "p_model": bt[1]})
            else:  # normal / continuous yardage
                sd = rate * core.ASSUMED_YARDAGE_CV
                bt = best_threshold_continuous(rate, sd)
                if not bt:
                    continue
                entry.update({"n": bt[0], "p_model": bt[1]})

            q = props.get((norm_name(r["name"]), pk)) if props else None
            if q:
                if pk in cfb_odds.YESNO_MARKETS:
                    cons = consensus_yesno(q)
                    if cons and cons.get("fair_yes_prob") is not None:
                        p_book = cons["fair_yes_prob"]
                        entry.update({"book_line": None, "p_book": p_book,
                                      "edge_pts": round((entry["p_model"] - p_book) * 100, 1),
                                      "books": cons["books"]})
                else:
                    cons = consensus_line(q)
                    if cons and cons.get("line") is not None:
                        e = (edge_normal(rate, sd, cons["line"], cons["fair_over_prob"]) if model == "normal"
                             else edge(rate, cons["line"], cons["fair_over_prob"]))
                        entry.update({"book_line": cons["line"], "p_book": cons["fair_over_prob"],
                                      "edge_pts": e["edge_pts"], "books": cons["books"]})
            out[pk].append(entry)


def evaluate_moneyline(b: Bundle, game: dict, out: dict, teams_filter: list[str] | None = None):
    """Team-level game-winner pick -- no roster, no player, no injury gate (see
    sports/cfb/core.py's PYTHAGOREAN_EXPONENT/ml_tier docstrings and CLAUDE.md's Moneyline
    section for why the injury gate doesn't apply here)."""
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
        total, verd = scoring.score(tier, 0)  # 0 = stubbed home-field factor, see core.py
        if verd == "Pass":
            continue
        entry = {"team": team_display(team), "player": team_display(team), "verdict": verd,
                 "total": total, "tier": tier,
                 "note": f"Pythagorean win% (scored/allowed, exponent {core.PYTHAGOREAN_EXPONENT})",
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
    """Returns (game_headers, out, blocked) -- same shape as sports.mlb/nfl.checklist.evaluate."""
    b = Bundle(args)
    out = defaultdict(list)
    blocked = []
    game_headers = []

    games = [g for g in b.schedule if not args.teams or g["home"] in args.teams or g["away"] in args.teams]
    for g in games:
        try:
            h2h = espn_api.get_head_to_head(g["home"], g["away"])
        except Exception as e:
            print(f"[cfb] head-to-head unavailable for {g['away']}/{g['home']} ({e})")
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
            evaluate_offense(b, g, team, opp, args.props, out, blocked)
        if "ml" in args.props:
            evaluate_moneyline(b, g, out, args.teams)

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
                extras.append(f"book {r['p_book']*100:.0f}% fair")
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
