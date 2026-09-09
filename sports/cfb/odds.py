"""The Odds API (the-odds-api.com) -- NCAAF player prop lines. Same key/quota as MLB/NFL.

Market keys (confirmed against the-odds-api.com's published betting-markets reference, same
set NFL uses): player_pass_yds, player_pass_tds, player_pass_interceptions, player_rush_yds,
player_rush_tds, player_reception_yds, player_receptions, player_reception_tds,
player_anytime_td.

Live-verified 2026-09-03 against two real events (Rutgers @ UMass and East Carolina @
Alabama, i.e. a low- and a high-profile matchup): only 5 of the 9 markets were actually
populated by any bookmaker -- player_anytime_td, player_pass_tds, player_pass_yds,
player_reception_yds, player_rush_yds. player_pass_interceptions, player_rush_tds,
player_receptions, and player_reception_tds came back empty for both games tested. This may
fill in for marquee matchups or as the season progresses -- all 9 keys are kept here (this
is a real, documented Odds API market, not a guess), but don't be surprised if
`--props int rush_td rec rec_td --odds` shows plenty of model picks with no book line/edge
for CFB the way NFL's do.

player_anytime_td is a Yes/No market (a price per Yes/No outcome, no line/point) --
structurally different from every other market here, which are Over/Under with a line.
h2h (moneyline -- a TEAM market, not a player prop) is different again: outcomes[].name is
the team name itself, one outcome per team, no description/point at all. Unlike the player
props above, h2h was confirmed populated for both a low- and high-profile CFB matchup tested
live. parse_event_props keeps all three shapes; a team-market entry is pre-shaped so
consensus_yesno works on it directly (yes_price = that team wins).
"""
from __future__ import annotations

import os
from pathlib import Path

from common.http_cache import cached_get
from common.names import norm_name

from .teams import norm_team

BASE = "https://api.the-odds-api.com/v4"
SPORT = "americanfootball_ncaaf"
MARKETS = {
    "pass_yds": "player_pass_yds",
    "pass_td": "player_pass_tds",
    "int": "player_pass_interceptions",
    "rush_yds": "player_rush_yds",
    "rush_td": "player_rush_tds",
    "rec_yds": "player_reception_yds",
    "rec": "player_receptions",
    "rec_td": "player_reception_tds",
    "anytime_td": "player_anytime_td",
    "ml": "h2h",
}
YESNO_MARKETS = {"anytime_td"}
TEAM_MARKETS = {"ml"}  # keyed by team, not player -- parse_event_props branches on this first
CACHE_DIR = Path(os.environ.get("CFB_CACHE_DIR", ".cache"))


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
    """-> [{event_id, home, away, commence}] for upcoming NCAAF games. norm_team() will raise
    on a non-FBS opponent (e.g. an FCS team in a cross-division game) -- parse_events skips
    those entries rather than crashing the whole pull, same as parse_schedule does."""
    data = _cached_get(f"{BASE}/sports/{SPORT}/events", {"apiKey": _key()}, "cfb_events", ttl=1200)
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
                       f"cfb_props_{event_id}_{markets.replace(',', '_')}", ttl=1200)
    return parse_event_props(data)


def parse_event_props(data: dict) -> dict:
    """
    -> {(norm_name, prop_key): [quote, ...]}
    quote is {book, line, over_price, under_price} for Over/Under markets, or
             {book, yes_price, no_price} for anytime_td (no line at all).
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
