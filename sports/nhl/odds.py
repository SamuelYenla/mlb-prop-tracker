"""The Odds API (the-odds-api.com) -- NHL player prop lines.

Market keys (confirmed against the-odds-api.com's published betting-markets reference --
NOT verified against a real authenticated response, no ODDS_API_KEY was available in this
environment):
  player_points, player_assists, player_goals, player_shots_on_goal, player_blocked_shots,
  player_power_play_points, player_total_saves (goalie), player_goal_scorer_anytime, h2h

player_goal_scorer_anytime's real shape is UNVERIFIED for NHL specifically. Two real sports
in this codebase already differ here: NFL's player_anytime_td is genuinely two-sided (both a
yes_price and a no_price, confirmed in sports/nfl/odds.py), while soccer's
player_goal_scorer_anytime is one-sided (no paired "No" price at all, confirmed live -- see
sports/soccer/odds.py). Rather than guess which shape NHL's version has, `goalscorer` is
still tagged YESNO_MARKETS here (so parse_event_props builds {book, yes_price, no_price}
quote dicts the normal way), but sports/nhl/checklist.py decides adaptively at evaluation
time whether a real no_price actually showed up in the pulled quotes -- devig normally via
common.odds_math.consensus_yesno if so, fall back to soccer's raw-implied not_devigged
approach if not. This works correctly either way without needing to guess NHL's real shape
in advance.

h2h (moneyline) is a TEAM market -- outcomes[].name is the team name itself, one outcome per
team, no description/point at all. Book-coverage depth for every NHL market (how many books
actually price it) was NOT checked -- only public market-key docs were consulted.
"""
from __future__ import annotations

import os
from pathlib import Path

from common.http_cache import cached_get
from common.names import norm_name

from .teams import norm_team

BASE = "https://api.the-odds-api.com/v4"
SPORT = "icehockey_nhl"
MARKETS = {
    "goals": "player_goals",
    "assists": "player_assists",
    "points": "player_points",
    "shots_on_goal": "player_shots_on_goal",
    "blocked_shots": "player_blocked_shots",
    "power_play_points": "player_power_play_points",
    "goalscorer": "player_goal_scorer_anytime",
    "saves": "player_total_saves",
    "ml": "h2h",
}
YESNO_MARKETS = {"goalscorer"}
TEAM_MARKETS = {"ml"}
CACHE_DIR = Path(os.environ.get("NHL_CACHE_DIR", ".cache"))


def _key() -> str:
    k = os.environ.get("ODDS_API_KEY")
    if not k:
        raise RuntimeError("ODDS_API_KEY not set (copy .env.example to .env)")
    return k


def _print_quota(r):
    remaining = r.headers.get("x-requests-remaining")
    if remaining is not None:
        print(f"[odds] requests remaining this period: {remaining}")


def _cached_get(url: str, params: dict, cache_key: str, ttl: int = 1200):
    return cached_get(url, params, CACHE_DIR, cache_key, ttl, on_response=_print_quota)


def get_events() -> list[dict]:
    """-> [{event_id, home, away, commence}] for upcoming NHL games."""
    data = _cached_get(f"{BASE}/sports/{SPORT}/events", {"apiKey": _key()}, "nhl_events", ttl=1200)
    return parse_events(data)


def parse_events(data: list) -> list[dict]:
    out = []
    for e in data:
        try:
            out.append({"event_id": e["id"], "home": norm_team(e["home_team"]),
                        "away": norm_team(e["away_team"]), "commence": e.get("commence_time")})
        except (KeyError, ValueError):
            continue
    return out


def get_event_props(event_id: str, prop_keys: list[str], regions: str = "us") -> dict:
    markets = ",".join(MARKETS[k] for k in prop_keys if k in MARKETS)
    data = _cached_get(f"{BASE}/sports/{SPORT}/events/{event_id}/odds",
                       {"apiKey": _key(), "regions": regions, "markets": markets, "oddsFormat": "american"},
                       f"nhl_props_{event_id}_{markets.replace(',', '_')}", ttl=1200)
    return parse_event_props(data)


def parse_event_props(data: dict) -> dict:
    """
    -> {(norm_name, prop_key): [quote, ...]}
    quote is {book, line, over_price, under_price} for Over/Under markets,
             {book, yes_price, no_price} for goalscorer (no_price may be missing -- see
             module docstring on why that's expected, not a parse bug), or
             {book, yes_price, no_price} for ml (a TEAM market: yes_price = that team wins).
    """
    key_by_market = {v: k for k, v in MARKETS.items()}
    out: dict = {}
    for bm in data.get("bookmakers", []):
        book = bm.get("key")
        for m in bm.get("markets", []):
            prop = key_by_market.get(m.get("key"))
            if not prop:
                continue
            if prop in TEAM_MARKETS:
                by_team = {}
                for o in m.get("outcomes", []):
                    try:
                        abbr = norm_team(o.get("name", ""))
                    except ValueError:
                        continue
                    by_team[abbr] = o.get("price")
                if len(by_team) != 2:
                    continue  # a book missing one side -- skip, don't guess
                (abbr_a, price_a), (abbr_b, price_b) = by_team.items()
                out.setdefault((abbr_a, prop), []).append({"book": book, "yes_price": price_a, "no_price": price_b})
                out.setdefault((abbr_b, prop), []).append({"book": book, "yes_price": price_b, "no_price": price_a})
                continue
            yesno = prop in YESNO_MARKETS
            by_player: dict = {}
            for o in m.get("outcomes", []):
                pname = norm_name(o.get("description", ""))
                side = (o.get("name") or "").lower()
                bucket_key = pname if yesno else (pname, o.get("point"))
                d = by_player.setdefault(bucket_key, {"book": book} if yesno else {"book": book, "line": o.get("point")})
                if yesno:
                    if side == "yes":
                        d["yes_price"] = o.get("price")
                    elif side == "no":
                        d["no_price"] = o.get("price")
                else:
                    if side == "over":
                        d["over_price"] = o.get("price")
                    elif side == "under":
                        d["under_price"] = o.get("price")
            for bucket_key, d in by_player.items():
                pname = bucket_key if yesno else bucket_key[0]
                out.setdefault((pname, prop), []).append(d)
    return out
