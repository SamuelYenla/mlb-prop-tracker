"""The Odds API (the-odds-api.com) -- tennis. Requires ODDS_API_KEY in .env.

**Real structural difference from every other sport in this project, confirmed live**:
every other sport has ONE stable sport_key (`baseball_mlb`, `soccer_epl`, ...). Tennis has
NONE -- The Odds API keys it PER TOURNAMENT (`tennis_atp_us_open`, `tennis_wta_wimbledon`,
...; 45 known keys as of this build's research, only whichever tournament(s) are actually
being played carrying `active: true` at any given moment -- confirmed live: on the day this
was built, only `tennis_wta_guadalajara_open` was active). `get_active_tournaments()` exists
specifically to discover this dynamically via `/v4/sports`, instead of a hardcoded SPORT
constant like every other sport's odds.py has.

**Also confirmed live**: unlike every other sport's events (home/away are TEAMS), a tennis
event's `home_team`/`away_team` are the two PLAYER names directly (verified live: a real
WTA Guadalajara Open event returned `"home_team": "Cristina Bucsa", "away_team": "Iva
Jovic"`) -- there's no home/away distinction that means anything in tennis, it's just how
the API packages a 1v1 event; this module treats them as `player_a`/`player_b` throughout,
not `home`/`away`.

**Markets -- h2h shape confirmed by precedent, NOT re-verified live this session**: this
project's own research confirmed tennis odds coverage (h2h, spreads, totals, outrights)
before implementation began, but a live pull of an actual tennis event's odds hit this
account's Odds API usage quota mid-verification (a real, disclosed limitation, not swept
under the rug). `h2h`'s parsing here follows the EXACT shape MLB's moneyline market already
uses live in this codebase (`outcomes[].name` = the entity name itself -- a player here,
a team there -- no `description`/`point`, `price` = American odds; see sports/mlb/odds.py's
own module docstring), since tennis h2h is structurally the same kind of market (one
entity beats another) and the Odds API is internally consistent about this shape. `totals`
(total games) follows the same Over/Under + `point` + `price` shape every other sport's
totals-style markets already use. Re-verify both shapes live against a real response the
first time the Odds quota resets, before fully trusting a live tennis pick against them.
"""
from __future__ import annotations

import os
from pathlib import Path

from common.http_cache import cached_get
from common.names import norm_name

BASE = "https://api.the-odds-api.com/v4"
MARKETS = {"ml": "h2h", "total_games": "totals"}
TEAM_MARKETS = {"ml"}  # keyed by player, not a "team" -- same shape MLB's h2h uses, see above
CACHE_DIR = Path(os.environ.get("TENNIS_CACHE_DIR", ".cache"))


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


def get_active_tournaments() -> list[dict]:
    """-> [{"key": "tennis_wta_guadalajara_open", "tour": "wta", "title": "WTA Guadalajara
    Open"}, ...] -- whichever tennis tournament(s) are live right now. Replaces every other
    sport's hardcoded SPORT constant (see module docstring)."""
    data = _cached_get(f"{BASE}/sports", {"apiKey": _key()}, "tennis_sports_list", ttl=1200)
    out = []
    for s in data:
        key = s.get("key", "")
        if not key.startswith("tennis_") or not s.get("active"):
            continue
        tour = "atp" if key.startswith("tennis_atp_") else "wta" if key.startswith("tennis_wta_") else None
        if not tour:
            continue  # a slam key doesn't carry _atp_/_wta_ (e.g. tennis_grand_slams) -- skip, don't guess
        out.append({"key": key, "tour": tour, "title": s.get("title", key)})
    return out


def get_events(tournament_key: str) -> list[dict]:
    """-> [{event_id, player_a, player_b, commence}]."""
    data = _cached_get(f"{BASE}/sports/{tournament_key}/events", {"apiKey": _key()},
                        f"tennis_{tournament_key}_events", ttl=1200)
    return parse_events(data)


def parse_events(data: list) -> list[dict]:
    out = []
    for e in data:
        try:
            out.append({"event_id": e["id"], "player_a": e["home_team"], "player_b": e["away_team"],
                        "commence": e.get("commence_time")})
        except KeyError:
            continue
    return out


def get_event_props(tournament_key: str, event_id: str, prop_keys: list[str], regions: str = "us") -> dict:
    markets = ",".join(MARKETS[k] for k in prop_keys if k in MARKETS)
    data = _cached_get(f"{BASE}/sports/{tournament_key}/events/{event_id}/odds",
                        {"apiKey": _key(), "regions": regions, "markets": markets, "oddsFormat": "american"},
                        f"tennis_props_{event_id}_{markets.replace(',', '_')}", ttl=1200)
    return parse_event_props(data)


def parse_event_props(data: dict) -> dict:
    """
    -> {(norm_name(player), "ml"): [{book, yes_price, no_price}, ...]}   -- one entry PER
       PLAYER, from that player's own win/lose perspective (same shape as MLB's h2h, see
       module docstring), so common.odds_math.consensus_yesno devigs it unchanged.
       {(None, "total_games"): [{book, line, over_price, under_price}, ...]}  -- one match
       total, no player attached (same reasoning as every other sport's game/match total).
    """
    key_by_market = {v: k for k, v in MARKETS.items()}
    out: dict = {}
    for bm in data.get("bookmakers", []):
        book = bm.get("key")
        for m in bm.get("markets", []):
            prop = key_by_market.get(m.get("key"))
            if not prop:
                continue
            if prop == "ml":
                by_player = {}
                for o in m.get("outcomes", []):
                    name = o.get("name")
                    if name:
                        by_player[norm_name(name)] = o.get("price")
                if len(by_player) != 2:
                    continue  # a book missing one side -- skip, don't guess
                (name_a, price_a), (name_b, price_b) = by_player.items()
                out.setdefault((name_a, "ml"), []).append({"book": book, "yes_price": price_a, "no_price": price_b})
                out.setdefault((name_b, "ml"), []).append({"book": book, "yes_price": price_b, "no_price": price_a})
                continue
            if prop == "total_games":
                line = over_price = under_price = None
                for o in m.get("outcomes", []):
                    side = (o.get("name") or "").lower()
                    line = o.get("point", line)
                    if side == "over":
                        over_price = o.get("price")
                    elif side == "under":
                        under_price = o.get("price")
                if line is not None:
                    out.setdefault((None, "total_games"), []).append(
                        {"book": book, "line": line, "over_price": over_price, "under_price": under_price})
    return out
