"""The Odds API (the-odds-api.com) -- soccer prop lines across the 14-league Soccer HUB.

Live-verified 2026-09-04, 7 markets, all real documented Odds API keys, all confirmed
populated on a real EPL match (book counts from that one match -- depth varies a lot,
same "don't be surprised some markets are thin" honesty already documented for NFL/CFB):
  player_goals (player Over/Under goals, standard line shape)
  player_assists (same shape, 2 books on the test match -- thin)
  player_shots_on_target (same shape)
  player_goal_scorer_anytime (10 books -- see NO_DEVIG_MARKETS below, real structural gap)
  h2h (50 books -- 3-way: home team name, away team name, literal "Draw")
  btts (18 books -- clean 2-way Yes/No, "Both Teams to Score")
  correct_score (7 books -- one outcome per scoreline, wildly different counts per book:
    16 to 59 scorelines offered depending on the bookmaker, verified live)

TEAM_MARKETS = {"match_result", "btts", "correct_score"} -- match-level, not player-level,
same reasoning as NFL/CFB/MLB's moneyline (no player, no injury gate).

NO_DEVIG_MARKETS = {"goalscorer"} -- a REAL structural gap found live, not present in any
other sport built so far: player_goal_scorer_anytime has NO paired "No" price (confirmed:
20 outcomes on the test match, all named "Yes", zero "No"). This is a one-sided "field"
market (many players, each independently priced to score) -- mathematically it can't be
devigged the standard 2-way way (no "No" to normalize against), and summing all players'
implied probabilities to normalize to 1 would be WRONG (these outcomes aren't mutually
exclusive -- multiple players can each score in the same match). Handled with the RAW
implied probability from common.odds_math.american_to_implied, explicitly labeled
not-devigged wherever it's displayed -- honest and conservative (still contains the book's
margin, understates true edge rather than fabricating a fair price with no basis).

correct_score has no fixed outcome set (each book prices a different number of scorelines,
16-59 seen live) -- consensus_multiway (built for a small FIXED set like 3-way match result)
doesn't fit; parse_event_props keeps each book's own scoreline set separate rather than
forcing a fabricated common set across books, and sports/soccer/checklist.py devigs one
representative book's full set via common.odds_math.fair_probs rather than averaging across
books with different offerings.

Added 2026-09-15, 2 more real market keys confirmed via The Odds API's public betting-markets
docs (NOT verified live against a real response -- no ODDS_API_KEY was available in this
environment):
  alternate_totals_corners (Total Corners Over/Under) -- assumed to follow the exact same
    Over/Under {name: "Over"/"Under", point, price} outcome shape every player Over/Under
    market in this codebase already uses (goals/assists/shots here, and every stat-line
    market in MLB/NFL/CFB), just team/match-scoped instead of player-scoped -- a well-founded
    pattern reuse (The Odds API uses this exact shape consistently across every sport this
    project already pulls from), not a guess from nothing. Parsed into TEAM_MARKETS' keyed-
    by-home_abbr shape (same as btts) rather than a player name.
  player_first_goal_scorer (First Goal Scorer) -- assumed to be the SAME one-sided,
    no-paired-"No"-price shape already verified live for player_goal_scorer_anytime (these
    are sibling markets in the same "anytime vs first" goalscorer family) -- in
    NO_DEVIG_MARKETS alongside it.
Double Chance is NOT wired despite having a real market key too -- its outcomes aren't
mutually exclusive and don't match either of the two patterns above; see
sports/soccer/checklist.py's double_chance comment for why it's deferred rather than guessed.

Added 2026-09-16, 1 more real market key: `totals` (match Total Goals Over/Under) -- a real,
documented Odds API market key (confirmed via their public betting-markets docs), used the
same way across every sport they cover (game total runs/points/goals) -- but this is its
FIRST use anywhere in this codebase (MLB/NFL/CFB don't currently pull it either) and, like
corners/either_to_score_first above, was NOT independently verified live against a real
response (no ODDS_API_KEY in this environment). Same team/match-scoped {point, price}
Over/Under outcome shape as `corners` -- parsed by the SAME branch below (generalized to
take either market's `prop` key) rather than a duplicate code path.
"""
from __future__ import annotations

import os
from pathlib import Path

from common.http_cache import cached_get
from common.names import norm_name

from .leagues import odds_sport_key
from .teams import norm_team

BASE = "https://api.the-odds-api.com/v4"
MARKETS = {
    "goals": "player_goals",
    "assists": "player_assists",
    "shots": "player_shots_on_target",
    "goalscorer": "player_goal_scorer_anytime",
    "match_result": "h2h",
    "btts": "btts",
    "correct_score": "correct_score",
    # -- added 2026-09-15, unverified live -- see module docstring --
    "corners": "alternate_totals_corners",
    "either_to_score_first": "player_first_goal_scorer",
    # -- added 2026-09-16, unverified live -- see module docstring --
    "total_goals": "totals",
}
TEAM_MARKETS = {"match_result", "btts", "correct_score", "corners", "total_goals"}
NO_DEVIG_MARKETS = {"goalscorer", "either_to_score_first"}
CACHE_DIR = Path(os.environ.get("SOCCER_CACHE_DIR", ".cache"))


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


def get_events(league: str) -> list[dict]:
    """-> [{event_id, home, away, commence}]. Returns [] for a league with no Odds API
    coverage (Leagues Cup) rather than raising -- a real, documented gap, not a crash."""
    sk = odds_sport_key(league)
    if not sk:
        return []
    data = _cached_get(f"{BASE}/sports/{sk}/events", {"apiKey": _key()}, f"soccer_{league}_events", ttl=1200)
    return parse_events(data, league)


def parse_events(data: list, league: str) -> list[dict]:
    out = []
    for e in data:
        try:
            out.append({"event_id": e["id"], "home": norm_team(e["home_team"], league),
                        "away": norm_team(e["away_team"], league), "commence": e.get("commence_time")})
        except (KeyError, ValueError):
            continue
    return out


def get_event_props(event_id: str, prop_keys: list[str], league: str, regions: str = "us,uk,eu") -> dict:
    markets = ",".join(MARKETS[k] for k in prop_keys if k in MARKETS)
    data = _cached_get(f"{BASE}/sports/{odds_sport_key(league)}/events/{event_id}/odds",
                       {"apiKey": _key(), "regions": regions, "markets": markets, "oddsFormat": "american"},
                       f"soccer_props_{event_id}_{markets.replace(',', '_')}", ttl=1200)
    return parse_event_props(data, league)


def _parse_scoreline_name(name: str) -> tuple[int, int] | None:
    """"Ipswich Town:0|Liverpool:0" -> (0, 0). Home is always first (Odds API's consistent
    ordering, verified live) -- position-based, no team-name matching needed."""
    parts = name.split("|")
    if len(parts) != 2:
        return None
    try:
        h = int(parts[0].rsplit(":", 1)[1])
        a = int(parts[1].rsplit(":", 1)[1])
    except (IndexError, ValueError):
        return None
    return (h, a)


def parse_event_props(data: dict, league: str) -> dict:
    """
    -> {(norm_name, prop_key): [{book, line, over_price, under_price}, ...]}   -- player lines
       {(player_name, "goalscorer"): [{"book":..., "price": ...}, ...]}        -- one-sided
       {(home_abbr, "match_result"): [{"book":..., "home":.., "away":.., "draw":..}, ...]}
       {(home_abbr, "btts"): [{"book":..., "yes_price":.., "no_price":..}, ...]}
       {(home_abbr, "correct_score"): {book_key: {(home_goals, away_goals): price, ...}, ...}}
         -- nested by book, NOT a flat list (see module docstring: no fixed outcome set).
         Keyed by a normalized (int, int) tuple, not the raw outcome name -- the outcome
         name format is "{home_name}:{h}|{away_name}:{a}" using the ODDS API's OWN team-name
         strings (verified live: "Ipswich Town:0|Liverpool:0"), which is NOT guaranteed to
         match this module's team_display() spelling (the exact mismatch problem
         ODDS_API_ALIASES exists to solve elsewhere). Parsing position-based goal counts out
         of the name string sidesteps that entirely -- no name matching needed, home is
         always first per Odds API's consistent ordering.
    """
    key_by_market = {v: k for k, v in MARKETS.items()}
    home_abbr = away_abbr = None
    for bm in data.get("bookmakers", []):
        for m in bm.get("markets", []):
            if m.get("key") == "h2h":
                for o in m.get("outcomes", []):
                    if o.get("name") == "Draw":
                        continue
                    try:
                        abbr = norm_team(o["name"], league)
                    except (KeyError, ValueError):
                        continue
                    if home_abbr is None:
                        home_abbr = abbr
                    elif abbr != home_abbr:
                        away_abbr = abbr
                break
        if home_abbr and away_abbr:
            break

    out: dict = {}
    for bm in data.get("bookmakers", []):
        book = bm.get("key")
        for m in bm.get("markets", []):
            prop = key_by_market.get(m.get("key"))
            if not prop:
                continue

            if prop == "correct_score":
                if not home_abbr:
                    continue
                scores = {}
                for o in m.get("outcomes", []):
                    parsed = _parse_scoreline_name(o.get("name", ""))
                    if parsed is not None:
                        scores[parsed] = o.get("price")
                if scores:
                    out.setdefault((home_abbr, "correct_score"), {})[book] = scores
                continue

            if prop == "match_result":
                if not (home_abbr and away_abbr):
                    continue
                row = {"book": book}
                for o in m.get("outcomes", []):
                    if o.get("name") == "Draw":
                        row["draw"] = o.get("price")
                    else:
                        try:
                            abbr = norm_team(o["name"], league)
                        except (KeyError, ValueError):
                            continue
                        row["home" if abbr == home_abbr else "away"] = o.get("price")
                if all(k in row for k in ("home", "away", "draw")):
                    out.setdefault((home_abbr, "match_result"), []).append(row)
                continue

            if prop == "btts":
                if not home_abbr:
                    continue
                yes = no = None
                for o in m.get("outcomes", []):
                    if o.get("name") == "Yes":
                        yes = o.get("price")
                    elif o.get("name") == "No":
                        no = o.get("price")
                if yes is not None and no is not None:
                    out.setdefault((home_abbr, "btts"), []).append({"book": book, "yes_price": yes, "no_price": no})
                continue

            if prop in NO_DEVIG_MARKETS:
                for o in m.get("outcomes", []):
                    pname = norm_name(o.get("description", ""))
                    out.setdefault((pname, prop), []).append({"book": book, "price": o.get("price")})
                continue

            if prop in ("corners", "total_goals"):
                # Team/match-level Over/Under, not player-level -- same {line, over_price,
                # under_price} shape the generic player branch below builds, keyed by
                # (home_abbr, prop) instead of a player name (see module docstring). Shared
                # branch for both markets -- identical outcome shape, only the market key differs.
                if not home_abbr:
                    continue
                by_line: dict = {}
                for o in m.get("outcomes", []):
                    line = o.get("point")
                    side = (o.get("name") or "").lower()
                    d = by_line.setdefault(line, {"book": book, "line": line})
                    if side == "over":
                        d["over_price"] = o.get("price")
                    elif side == "under":
                        d["under_price"] = o.get("price")
                for d in by_line.values():
                    out.setdefault((home_abbr, prop), []).append(d)
                continue

            # standard player Over/Under line market (goals, assists, shots)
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
