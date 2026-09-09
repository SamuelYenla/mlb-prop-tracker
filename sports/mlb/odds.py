"""The Odds API (the-odds-api.com) -- MLB player prop lines. Requires ODDS_API_KEY in .env.

Budget note: the free tier is ~500 requests/month and player-prop requests are billed per
market region per event. Pulling 5 markets for ~15 games a day is fine if you cache and
run once daily; don't hammer it interactively. Results are cached on disk for 20 minutes.

Market keys used (documented Odds API MLB player-prop markets):
  batter_hits, batter_home_runs, batter_rbis, batter_hits_runs_rbis, pitcher_strikeouts,
  h2h (moneyline -- a TEAM market, not a player prop; see TEAM_MARKETS below)

Each event's odds response has bookmakers[].markets[].outcomes[] with:
  description = player name, name = "Over"/"Under", point = line, price = American odds
h2h is shaped differently: outcomes[].name is the TEAM name itself (no description/point),
one outcome per team, price = American odds to win the game outright.
"""
from __future__ import annotations

import os
from pathlib import Path

from common.http_cache import cached_get
from common.names import norm_name
from common.odds_math import consensus_line  # re-exported for callers that only import odds

from .teams import norm_team

BASE = "https://api.the-odds-api.com/v4"
SPORT = "baseball_mlb"
MARKETS = {
    "hits": "batter_hits",
    "hr": "batter_home_runs",
    "rbi": "batter_rbis",
    "hrr": "batter_hits_runs_rbis",
    "k": "pitcher_strikeouts",
    "ml": "h2h",
}
TEAM_MARKETS = {"ml"}  # keyed by team, not player -- parse_event_props branches on this
CACHE_DIR = Path(os.environ.get("MLB_CACHE_DIR", ".cache"))


def _key() -> str:
    k = os.environ.get("ODDS_API_KEY")
    if not k:
        raise RuntimeError("ODDS_API_KEY not set (copy .env.example to .env)")
    return k


def _print_quota(r):
    remaining = r.headers.get("x-requests-remaining")
    if remaining is not None:
        print(f"[odds] requests remaining this period: {remaining}")


def _cached_get(url: str, params: dict, cache_key: str, ttl: int = 1200) -> dict | list:
    return cached_get(url, params, CACHE_DIR, cache_key, ttl, on_response=_print_quota)


def get_events() -> list[dict]:
    """-> [{event_id, home, away, commence}] for upcoming MLB games."""
    data = _cached_get(f"{BASE}/sports/{SPORT}/events", {"apiKey": _key()}, "events", ttl=1200)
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
                       f"props_{event_id}_{markets.replace(',', '_')}", ttl=1200)
    return parse_event_props(data)


def parse_event_props(data: dict) -> dict:
    """
    -> {(norm_name, prop_key): [{book, line, over_price, under_price}, ...]}
       {(team_abbr, "ml"): [{book, yes_price, no_price}, ...]}  -- one entry PER TEAM, each
       from that team's own win/lose perspective, so common.odds_math.consensus_yesno can
       devig it exactly like a Yes/No market (yes_price = this team wins).
    Consensus across books is computed by common.odds_math.consensus_line / consensus_yesno.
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
                # h2h: one outcome per team, name = team name, no point/side label at all.
                by_team = {}
                for o in m.get("outcomes", []):
                    try:
                        abbr = norm_team(o.get("name", ""))
                    except ValueError:
                        continue
                    by_team[abbr] = o.get("price")
                if len(by_team) != 2:
                    continue  # a book missing one side of the market -- skip, don't guess
                (abbr_a, price_a), (abbr_b, price_b) = by_team.items()
                out.setdefault((abbr_a, prop), []).append({"book": book, "yes_price": price_a, "no_price": price_b})
                out.setdefault((abbr_b, prop), []).append({"book": book, "yes_price": price_b, "no_price": price_a})
                continue
            by_player: dict = {}
            for o in m.get("outcomes", []):
                pname = norm_name(o.get("description", ""))
                line = o.get("point")
                side = (o.get("name") or "").lower()
                d = by_player.setdefault((pname, line), {"book": book, "line": line})
                if side == "over":
                    d["over_price"] = o.get("price")
                elif side == "under":
                    d["under_price"] = o.get("price")
            for (pname, line), d in by_player.items():
                out.setdefault((pname, prop), []).append(d)
    return out
