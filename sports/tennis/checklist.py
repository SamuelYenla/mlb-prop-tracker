"""Tennis game-day pipeline. Structurally different from every other sport in two real,
documented ways (see sports/tennis/odds.py and elo.py's module docstrings for the live
findings behind each):

  1. **The Odds API is the schedule source, not just the `--odds` edge source.** Every other
     sport pulls its schedule from a free, independent source (MLB Stats API, ESPN) and only
     uses The Odds API when `--odds` is passed, to add posted-line edge on top. Tennis has no
     equivalent free live schedule source (see CLAUDE.md's Tennis section for why: no Grand
     Slam API, ATP blocked, WTA's own hidden API has no confirmed live match/schedule
     endpoint) -- Bundle always calls odds.get_active_tournaments()/get_events() regardless
     of `--odds`, and `finalize_args` requires ODDS_API_KEY unconditionally for tennis, not
     just when `--odds` is passed. `--odds` still means exactly what it means everywhere
     else: it gates the separate, BILLED get_event_props() market-price pull for edge.
  2. **No teams.py, no roster, no injury gate.** Tennis is 1v1 with a rotating field of
     individual players, not a fixed roster -- there's no team abstraction to normalize
     against. Per hard rule 1's own carve-out (moneyline/soccer's match-level props), and
     because no injury/withdrawal source was found for either tour at all (a real, stronger
     gap than every other sport's "single injury source" caveat), v1 scope is match-level
     props ONLY (`ml`, `total_games`) -- see CLAUDE.md's Tennis section and core.py's module
     docstring for the full reasoning.

Bundle also merges in a second, free schedule source: ESPN's `wta` scoreboard carries real
WTA 125-series matches The Odds API never has (see sports/tennis/espn_api.py's module
docstring for the live research and two real corrections behind this -- ATP has no
equivalent, this is WTA-only). These ESPN-only events carry `tournament_key: None` (no Odds
API tournament to price against) -- `props_for_event` returns {} immediately for them rather
than attempting a lookup, so they always render as model-only picks (real Elo win
probability, no book line, no edge_pts), explicitly labeled as such by `note`'s "no odds
coverage" suffix. Elo coverage for these is genuinely partial by design, not a bug: Sackmann's
archive doesn't track WTA-125 results separately (confirmed live -- see espn_api.py), so only
players with real crossover tour-level history get a rated pick; a 125-only specialist
correctly produces no pick at all, same never-fabricate behavior as everywhere else in this
project.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date

from common import scoring
from common.names import norm_name
from common.normal_model import best_threshold_continuous, edge_normal
from common.odds_math import consensus_line, consensus_yesno

from . import balldontlie, core, elo, espn_api
from . import odds as tennis_odds

PROP_LABEL = {"ml": "Match Winner", "total_games": "Total Games"}


class Bundle:
    def __init__(self, args):
        self.args = args
        tournaments = tennis_odds.get_active_tournaments()
        if args.tournament:
            tournaments = [t for t in tournaments if t["key"] == args.tournament]
        self.tournaments = tournaments
        self.events = []
        seen_pairs = set()
        for t in tournaments:
            surface = balldontlie.get_tournament_surface(t["tour"], t["title"])
            for ev in tennis_odds.get_events(t["key"]):
                ev.update({"tournament_key": t["key"], "tour": t["tour"],
                            "tournament_title": t["title"], "surface": surface})
                self.events.append(ev)
                seen_pairs.add(frozenset((norm_name(ev["player_a"]), norm_name(ev["player_b"]))))

        # Second, free schedule source (WTA 125 -- see espn_api.py's module docstring for why
        # ATP has no equivalent here). Only added when The Odds API doesn't already have this
        # exact matchup, so a main-tour match never gets a duplicate model-only entry.
        try:
            target_date = args.date or date.today().isoformat()
            for ev in espn_api.get_scoreboard(target_date):
                pair = frozenset((norm_name(ev["player_a"]), norm_name(ev["player_b"])))
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                surface = balldontlie.get_tournament_surface("wta", ev["tournament_title"])
                self.events.append({"event_id": ev["event_id"], "player_a": ev["player_a"],
                                     "player_b": ev["player_b"], "commence": ev["commence"],
                                     "tournament_key": None, "tour": "wta",
                                     "tournament_title": ev["tournament_title"], "surface": surface})
        except Exception as e:
            print(f"[tennis] ESPN WTA-125 schedule unavailable this run ({e})")

        self._props_cache: dict[tuple, dict] = {}

    def props_for_event(self, tournament_key: str | None, event_id: str, prop_keys: list[str]) -> dict:
        if tournament_key is None or not self.args.odds:
            return {}
        cache_key = (event_id, tuple(sorted(prop_keys)))
        if cache_key not in self._props_cache:
            try:
                self._props_cache[cache_key] = tennis_odds.get_event_props(tournament_key, event_id, prop_keys)
            except Exception as e:
                print(f"[odds] {event_id} props unavailable: {e}")
                self._props_cache[cache_key] = {}
        return self._props_cache[cache_key]


def evaluate_match(b: Bundle, event: dict, prop_keys: list[str], out: dict):
    a, opp = event["player_a"], event["player_b"]
    tour, surface = event["tour"], event.get("surface")
    matchup = f"{a} vs {opp}"
    note = f"{event['tournament_title']} -- surface-adjusted Elo" + (f" ({surface})" if surface else "")
    if event.get("tournament_key") is None:
        note += " -- model only, no odds coverage for this tournament"

    if "ml" in prop_keys:
        p_a = elo.match_win_prob(tour, a, opp, surface)
        if p_a is not None:
            props = b.props_for_event(event["tournament_key"], event["event_id"], ["ml"])
            player_a_rating = elo.find_player(tour, a)
            player_b_rating = elo.find_player(tour, opp)
            trusted = bool(player_a_rating and player_b_rating
                            and player_a_rating["total_matches"] >= core.TRUSTED_MATCH_COUNT
                            and player_b_rating["total_matches"] >= core.TRUSTED_MATCH_COUNT)
            for name, opp_name, prob in ((a, opp, p_a), (opp, a, 1 - p_a)):
                tier = core.ml_tier(prob)
                edge_pts = None
                book_extra = {}
                q = props.get((norm_name(name), "ml")) if props else None
                cons = consensus_yesno(q) if q else None
                if cons and cons.get("fair_yes_prob") is not None:
                    p_book = cons["fair_yes_prob"]
                    edge_pts = round((prob - p_book) * 100, 1)
                    book_extra = {"book_line": None, "p_book": p_book, "edge_pts": edge_pts, "books": cons["books"]}
                total, verd = scoring.score(tier, core.edge_factor(edge_pts, trusted))
                if verd == "Pass":
                    continue
                entry = {"team": name, "player": name, "verdict": verd, "total": total, "tier": tier,
                         "note": note, "player_id": None, "team_abbr": None, "opp_abbr": opp_name,
                         "game_time_utc": event.get("commence"), "venue": event["tournament_title"],
                         "matchup": matchup, "headshot": None, "n": 1, "p_model": prob}
                entry.update(book_extra)
                out["ml"].append(entry)

    if "total_games" in prop_keys:
        res = elo.expected_total_games(tour, a, opp)
        if res is not None:
            mean, sd = res
            bt = best_threshold_continuous(mean, sd)
            if bt:
                n, p_model = bt
                props = b.props_for_event(event["tournament_key"], event["event_id"], ["total_games"])
                q = props.get((None, "total_games")) if props else None
                cons = consensus_line(q) if q else None
                edge_pts = None
                book_extra = {}
                if cons and cons.get("line") is not None:
                    e = edge_normal(mean, sd, cons["line"], cons["fair_over_prob"])
                    edge_pts = e["edge_pts"]
                    book_extra = {"book_line": cons["line"], "p_book": cons["fair_over_prob"],
                                  "edge_pts": edge_pts, "books": cons["books"]}
                tier = core.total_games_tier(p_model)
                total, verd = scoring.score(tier, core.edge_factor(edge_pts, False))
                if verd != "Pass":
                    entry = {"team": matchup, "player": matchup, "verdict": verd, "total": total, "tier": tier,
                             "note": note, "player_id": None, "team_abbr": None, "opp_abbr": None,
                             "game_time_utc": event.get("commence"), "venue": event["tournament_title"],
                             "matchup": matchup, "headshot": None, "n": n, "p_model": p_model}
                    entry.update(book_extra)
                    out["total_games"].append(entry)


def evaluate(args):
    """Returns (game_headers, out, blocked) -- same shape as every other sport's evaluate.
    `blocked` is always [] (no injury gate -- see module docstring)."""
    b = Bundle(args)
    out = defaultdict(list)
    game_headers = []

    events = b.events
    if args.players:
        wanted = {norm_name(p) for p in args.players}
        events = [e for e in events if norm_name(e["player_a"]) in wanted or norm_name(e["player_b"]) in wanted]

    for e in events:
        game_headers.append({"away": e["player_a"], "home": e["player_b"], "venue": e["tournament_title"],
                              "away_sp": None, "home_sp": None, "h2h": []})
        evaluate_match(b, e, args.props, out)

    return game_headers, out, []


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

    return {"min_score_note": min_score_note, "categories": categories, "parlay": parlay, "blocked": []}


def print_report(game_headers, report, args):
    for gh in game_headers:
        print(f"\n== {gh['away']} vs {gh['home']} ({gh['venue']}) ==")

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
                extras.append(f"book {r['p_book']*100:.0f}%")
            if r.get("edge_pts") is not None:
                extras.append(f"edge {r['edge_pts']:+.1f} pts")
            print(f"{line}   [{' | '.join(extras)}]")
    if report["parlay"]:
        p = report["parlay"]
        print(f"\n**Parlay math** -- {p['legs']} legs above, treated as independent:")
        print(f"  joint model probability = {p['joint_pct']:.2f}%   ->  fair odds about +{p['fair_american']:,.0f}")
        print("  Each leg is far from certain on its own; multiplied deep that is a lottery ticket regardless of pick quality.")
