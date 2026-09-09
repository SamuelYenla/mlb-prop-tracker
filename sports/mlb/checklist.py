"""
MLB game-day prop pipeline.

Pipeline (in this order, on purpose):
  1. schedule + probable pitchers      (MLB Stats API)
  2. INJURY GATE                        (FanGraphs + MLB roster status; hard block)
  3. season stats + handedness          (MLB Stats API)
  4. park / weather                     (static table + Open-Meteo)
  5. optional: posted lines             (The Odds API)  -> edge in percentage points
  6. optional: Statcast HR profile      (Baseball Savant) -> Laser / Moonshot shares
  7. optional: recent form              (MLB game logs)
  8. score -> verdict -> threshold -> structured report in "Team: Player N+ Category" format

Only Consider / Strong Play picks are reported. Blocked players are listed separately with
the reason, because knowing who is OUT is as valuable as knowing who to play.
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import pandas as pd

from common import scoring
from common import weather as common_weather
from common.names import norm_name
from common.odds_math import consensus_yesno
from common.poisson import best_threshold, edge, poisson_p_at_least
from common.team_rating import log5, pythagorean_win_pct

from . import core, injuries, mlb_api, odds, statcast
from .teams import norm_team, park_for, team_display, venue_for

ROOT = Path(__file__).resolve().parent.parent.parent
FIX = ROOT / "tests" / "mlb" / "fixtures"
PROP_LABEL = {"hits": "Hits", "hrr": "Hits + Runs + RBI", "rbi": "RBI", "hr": "Home Run",
              "laser": "Laser", "moonshot": "Moonshot", "k": "Strikeouts (pitcher)",
              "ml": "Moneyline"}
MIN_G_HITTER = 40


# ---------------- data bundle ----------------
class Bundle:
    def __init__(self, args):
        self.args = args
        self.season = args.season
        if args.offline:
            self._load_fixtures()
        else:
            self._load_live()

    def _load_fixtures(self):
        self.schedule = mlb_api.parse_schedule(json.loads((FIX / "schedule.json").read_text()))
        self.hitting = pd.DataFrame(mlb_api.parse_hitting_stats(json.loads((FIX / "hitting.json").read_text())))
        self.pitching = pd.DataFrame(mlb_api.parse_pitching_stats(json.loads((FIX / "pitching.json").read_text())))
        fg = injuries.parse_fangraphs_injury_html((FIX / "injuries.html").read_text())
        rosters = {}
        for f in FIX.glob("roster_*.json"):
            rosters[f.stem.split("_", 1)[1]] = mlb_api.parse_roster(json.loads(f.read_text()))
        self.gate = injuries.gate_from_rows(fg, rosters)
        self.people = json.loads((FIX / "people.json").read_text())  # {name: {bats, throws}}
        self.weather_payload = json.loads((FIX / "weather.json").read_text())
        self.odds_events = odds.parse_events(json.loads((FIX / "odds_events.json").read_text()))
        self.odds_props = odds.parse_event_props(json.loads((FIX / "odds_props.json").read_text()))
        self.statcast_csv = (FIX / "statcast.csv").read_text()
        self.gamelogs = json.loads((FIX / "gamelogs.json").read_text())  # {name: [rows]}
        self.standings = {}  # no fixture -- offline mode simply produces no moneyline picks

    def _load_live(self):
        a = self.args
        self.schedule = mlb_api.get_schedule(a.date)
        teams_in_play = sorted({t for g in self.schedule for t in (g["home"], g["away"])})
        want = set(a.teams) if a.teams else set(teams_in_play)
        self.gate = injuries.build_gate(teams=[t for t in teams_in_play if t in want], season=self.season)
        self.hitting = pd.DataFrame(mlb_api.get_hitting_stats(self.season))
        self.pitching = pd.DataFrame(mlb_api.get_pitching_stats(self.season))
        self.people = {}
        self.weather_payload = None
        self.odds_events = odds.get_events() if a.odds else []
        self.odds_props = {}
        self.statcast_csv = None
        self.gamelogs = {}
        self.standings = mlb_api.get_standings(self.season) if "ml" in a.props else {}

    # --- lookups that differ live vs offline ---
    def handedness(self, name: str, player_id) -> dict:
        if self.args.offline:
            return self.people.get(name, {})
        if player_id:
            try:
                return mlb_api.get_person(int(player_id))
            except Exception:
                return {}
        return {}

    def weather_for(self, home: str, time_utc: str):
        venue = venue_for(home)
        if self.args.offline:
            cond = common_weather.parse_at_time(self.weather_payload, self.weather_payload["hourly"]["time"][0])
            f, note = common_weather.weather_factor(venue, cond)
            return f, note
        try:
            f, note, _ = common_weather.get_weather_factor(venue, time_utc)
            return f, note
        except Exception as e:
            return 0, f"weather unavailable ({e}) -- neutral"

    def props_for_game(self, home: str, away: str, prop_keys: list[str]) -> dict:
        if not self.args.odds:
            return {}
        if self.args.offline:
            return self.odds_props
        ev = next((e for e in self.odds_events if e["home"] == home and e["away"] == away), None)
        if not ev:
            return {}
        try:
            return odds.get_event_props(ev["event_id"], prop_keys)
        except Exception as e:
            print(f"[odds] {home}/{away} props unavailable: {e}")
            return {}

    def hr_profile(self, name: str, player_id) -> dict:
        if not self.args.statcast:
            return {}
        if self.args.offline:
            return statcast.parse_hr_profile(self.statcast_csv)
        return statcast.get_hr_profile(int(player_id), self.season) if player_id else {}

    def game_log(self, name: str, player_id) -> list[dict]:
        if not self.args.form:
            return []
        if self.args.offline:
            return self.gamelogs.get(name, [])
        try:
            return mlb_api.get_game_log(int(player_id), self.season)
        except Exception:
            return []


# ---------------- helpers ----------------
def team_k_pct(hitting: pd.DataFrame) -> dict[str, float]:
    df = hitting.dropna(subset=["Team"])
    g = df.groupby("Team")[["SO", "PA"]].sum()
    return {t: (r["SO"] / r["PA"] * 100 if r["PA"] else None) for t, r in g.iterrows()}


def find_pitcher(pitching: pd.DataFrame, name: str | None, pid):
    if pitching.empty or not name:
        return None
    if pid is not None and "player_id" in pitching:
        m = pitching[pitching["player_id"] == pid]
        if len(m):
            return m.iloc[0]
    m = pitching[pitching["Player"].map(norm_name) == norm_name(name)]
    return m.iloc[0] if len(m) else None


def _headshot_url(player_id) -> str | None:
    if not player_id:
        return None
    return f"https://img.mlbstatic.com/mlb-photos/image/upload/w_180,q_100/v1/people/{player_id}/headshot/67/current"


def _short_name(name: str | None) -> str:
    if not name:
        return "?"
    parts = name.split()
    return f"{parts[0][0]} {parts[-1]}" if len(parts) > 1 else parts[0]


# ---------------- core evaluation ----------------
def evaluate_hitters(b: Bundle, game: dict, team: str, opp_sp: dict, prop_keys: list[str], out: dict, blocked: list):
    home = game["home"]
    park = park_for(home)["hr"]
    wfac, wnote = b.weather_for(home, game["time_utc"])
    props = b.props_for_game(game["home"], game["away"], prop_keys)
    pvul = core.pitcher_vuln_from_era(opp_sp.get("era"))
    opp_throws = opp_sp.get("throws")
    opp_team = game["away"] if team == home else game["home"]
    matchup = (f"{team_display(game['away'])} ({_short_name(game.get('away_sp'))}) @ "
               f"{team_display(game['home'])} ({_short_name(game.get('home_sp'))})")

    hitters = b.hitting[(b.hitting["Team"] == team) & (b.hitting["G"] >= MIN_G_HITTER)]
    for _, h in hitters.iterrows():
        name, pid = h["Player"], h.get("player_id")
        chk = b.gate.check(name, team)
        if chk["blocked"]:
            blocked.append((team_display(team), name, chk["reason"]))
            continue
        hand = b.handedness(name, pid)
        platoon = core.platoon_factor(hand.get("bats"), opp_throws)
        G = max(int(h["G"]), 1)
        rates = {"hits": h["H"] / G, "hrr": (h["H"] + h["R"] + h["RBI"]) / G,
                 "rbi": h["RBI"] / G, "hr": h["HR"] / G}
        tiers = {"hits": core.hits_tier(rates["hits"]), "hrr": core.hrr_tier(rates["hrr"]),
                 "rbi": core.rbi_tier(rates["rbi"]),
                 "hr": core.hr_tier(h["AB"] / h["HR"] if h["HR"] else None)}
        log = b.game_log(name, pid)
        profile = b.hr_profile(name, pid) if any(k in prop_keys for k in ("laser", "moonshot")) else {}

        for pk in prop_keys:
            if pk in ("k", "ml"):
                continue  # pitcher / team-level props -- handled by their own evaluate_* functions
            base_key = "hr" if pk in ("laser", "moonshot") else pk
            form = core.recent_form_factor(log, base_key if base_key != "hrr" else "hrr", rates[base_key]) if log else 0
            total, verd = scoring.score(tiers[base_key], platoon, pvul, park, wfac, form)
            if verd == "Pass":
                continue
            lam = rates[base_key]
            entry = {"team": team_display(team), "player": name, "verdict": verd, "total": total,
                     "tier": tiers[base_key], "note": f"vs {opp_sp.get('name')} ({opp_sp.get('throws') or '?'}HP, "
                     f"{opp_sp.get('era')} ERA); {wnote}",
                     "player_id": pid, "team_abbr": team, "opp_abbr": opp_team,
                     "game_time_utc": game.get("time_utc"), "venue": game.get("venue"), "matchup": matchup,
                     "headshot": _headshot_url(pid)}
            if pk == "hr":
                p = poisson_p_at_least(lam, 1)
                entry.update({"n": 1, "p_model": p})
            elif pk in ("laser", "moonshot"):
                share = profile.get("laser_share" if pk == "laser" else "moonshot_share")
                if share is None:
                    continue  # never fabricate: no Statcast profile, no Laser/Moonshot pick
                p = poisson_p_at_least(lam, 1) * share
                entry.update({"n": 1, "p_model": p, "share": share, "low_sample": profile.get("low_sample")})
            else:
                bt = best_threshold(lam)
                if not bt:
                    continue
                entry.update({"n": bt[0], "p_model": bt[1]})
            q = props.get((norm_name(name), pk)) if props else None
            cons = odds.consensus_line(q) if q else None
            if cons and cons.get("line") is not None:
                e = edge(lam, cons["line"], cons["fair_over_prob"])
                entry.update({"book_line": cons["line"], "p_book": cons["fair_over_prob"], "edge_pts": e["edge_pts"],
                              "books": cons["books"]})
            out[pk].append(entry)


def evaluate_pitcher(b: Bundle, game: dict, sp: dict, opp_team: str, tkp: dict, out: dict, blocked: list):
    if not sp.get("name"):
        return
    team = sp["team"]
    chk = b.gate.check(sp["name"], team)
    if chk["blocked"]:
        blocked.append((team_display(team), sp["name"], chk["reason"]))
        return
    row = sp.get("row")
    if row is None:
        return
    gs = int(row["GS"]) or 0
    so = int(row["SO"])
    ip = mlb_api.ip_to_innings(row["IP"])
    k_per_start = so / gs if gs else (so * 9 / ip / 9 * 5 if ip else 0)
    tier = core.k_tier(k_per_start)
    opp_vuln = core.opp_k_vuln_from_team_k_pct(tkp.get(opp_team))
    park_k = -1 if game["home"] == "COL" else 0  # thin air suppresses breaking balls; else neutral for Ks
    total = scoring.TIER_SCORE[tier] + opp_vuln + park_k
    verd = scoring.verdict(total)
    if verd == "Pass":
        return
    bt = best_threshold(k_per_start, max_n=10)
    matchup = (f"{team_display(game['away'])} ({_short_name(game.get('away_sp'))}) @ "
               f"{team_display(game['home'])} ({_short_name(game.get('home_sp'))})")
    entry = {"team": team_display(team), "player": sp["name"], "verdict": verd, "total": total,
             "tier": tier, "n": bt[0] if bt else 1, "p_model": bt[1] if bt else None,
             "note": f"vs {team_display(opp_team)} (team K% {tkp.get(opp_team, 0):.1f}), "
                     f"{k_per_start:.2f} K/start",
             "player_id": sp.get("id"), "team_abbr": team, "opp_abbr": opp_team,
             "game_time_utc": game.get("time_utc"), "venue": game.get("venue"), "matchup": matchup,
             "headshot": _headshot_url(sp.get("id"))}
    out["k"].append(entry)


def evaluate_moneyline(b: Bundle, game: dict, out: dict, teams_filter: list[str] | None = None):
    """Team-level game-winner pick -- no roster, no player, no injury gate (see
    sports/mlb/core.py's PYTHAGOREAN_EXPONENT/ml_tier docstrings for the methodology and
    CLAUDE.md's Moneyline section for why the injury gate doesn't apply here)."""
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
    """Run the full pipeline (injury gate -> stats -> scoring) for the given args.

    Returns (game_headers, out, blocked):
      game_headers: list of {away, home, venue, away_sp, home_sp} display dicts, one per game
      out:          defaultdict(list) of prop_key -> list of scored entry dicts
      blocked:      list of (team_display, player, reason) tuples from the injury gate
    """
    b = Bundle(args)
    tkp = team_k_pct(b.hitting)
    out = defaultdict(list)
    blocked = []
    game_headers = []

    games = [g for g in b.schedule if not args.teams or g["home"] in args.teams or g["away"] in args.teams]
    for g in games:
        try:
            h2h = mlb_api.get_head_to_head(g["home"], g["away"])
        except Exception as e:
            print(f"[mlb] head-to-head unavailable for {g['away']}/{g['home']} ({e})")
            h2h = []
        game_headers.append({
            "away": team_display(g["away"]), "home": team_display(g["home"]),
            "venue": g.get("venue"), "away_sp": g.get("away_sp"), "home_sp": g.get("home_sp"),
            "h2h": h2h,
        })
        hrow = find_pitcher(b.pitching, g["home_sp"], g["home_sp_id"])
        arow = find_pitcher(b.pitching, g["away_sp"], g["away_sp_id"])

        def sp_info(name, pid, row, team):
            hand = b.handedness(name, pid) if name else {}
            return {"name": name, "id": pid, "team": team, "throws": hand.get("throws"),
                    "era": float(row["ERA"]) if row is not None else None, "row": row}

        home_sp = sp_info(g["home_sp"], g["home_sp_id"], hrow, g["home"])
        away_sp = sp_info(g["away_sp"], g["away_sp_id"], arow, g["away"])

        for team, opp_sp in ((g["home"], away_sp), (g["away"], home_sp)):
            if args.teams and team not in args.teams:
                continue
            evaluate_hitters(b, g, team, opp_sp, args.props, out, blocked)
        if "k" in args.props:
            for sp, opp in ((home_sp, g["away"]), (away_sp, g["home"])):
                if not args.teams or sp["team"] in args.teams:
                    evaluate_pitcher(b, g, sp, opp, tkp, out, blocked)
        if "ml" in args.props:
            evaluate_moneyline(b, g, out, args.teams)

    return game_headers, out, blocked


def build_report(args, out, blocked):
    """Filter/sort/score the raw evaluate() output into the structured "standing format" report.

    Returns {min_score_note, categories: [{key, label, rows}], parlay: {...}|None, blocked: [...]}
    """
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
        print(f"\n== {gh['away']} @ {gh['home']} ({gh['venue']}) -- {gh['away_sp']} vs {gh['home_sp']} ==")

    print("\n" + "=" * 60)
    if report["min_score_note"]:
        print(report["min_score_note"])
    for cat in report["categories"]:
        print(f"\n**{cat['label']}**")
        for r in cat["rows"]:
            tag = cat["label"] if cat["no_threshold"] else f"{r['n']}+ {cat['label']}"
            line = f"{r['team']} {tag}" if cat["team_only"] else f"{r['team']}: {r['player']} {tag}"
            extras = [r["verdict"]]
            if r.get("p_model") is not None:
                extras.append(f"model {r['p_model']*100:.0f}%")
            if r.get("book_line") is not None:
                extras.append(f"book line {r['book_line']} @ {r['p_book']*100:.0f}% fair")
                if r.get("edge_pts") is not None:
                    extras.append(f"edge {r['edge_pts']:+.1f} pts")
            elif r.get("p_book") is not None:  # Yes/No / moneyline market -- no line, just a fair price
                extras.append(f"book {r['p_book']*100:.0f}% fair")
                if r.get("edge_pts") is not None:
                    extras.append(f"edge {r['edge_pts']:+.1f} pts")
            if r.get("low_sample"):
                extras.append("LOW SAMPLE")
            extras.insert(1, f"score {r['total']}")
            print(f"{line}   [{' | '.join(extras)}]")
    if report["parlay"]:
        p = report["parlay"]
        print(f"\n**Parlay math** -- {p['legs']} legs above, treated as independent:")
        print(f"  joint model probability = {p['joint_pct']:.2f}%   ->  fair odds about +{p['fair_american']:,.0f}")
        print("  Each leg is ~55-70% on its own; multiplied 10+ deep that is a lottery ticket regardless of pick quality.")
        print("  Same-game legs are also correlated (they win and lose together), which this simple product ignores.")
    if report["blocked"]:
        print("\n**Not in Lineup / Blocked (injury gate)**")
        for b in report["blocked"]:
            print(f"{b['team']}: {b['player']} -- {b['reason']}")
