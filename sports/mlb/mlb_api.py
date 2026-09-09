"""
MLB Stats API (statsapi.mlb.com) -- official, free, no key.

Replaces the claude.ai-only `fetch_sports_data` tool and, for season stats, removes the
need to scrape Baseball-Reference at all. Every network function has a matching pure
`parse_*` function so the shape can be tested offline against fixtures.

Endpoints used (all GET, JSON):
  /api/v1/teams?sportId=1                                   -> team id/abbreviation map
  /api/v1/schedule?sportId=1&date=YYYY-MM-DD&hydrate=probablePitcher,team
  /api/v1/teams/{id}/roster?rosterType=40Man               -> roster with status codes
  /api/v1/people/{id}                                       -> batSide / pitchHand
  /api/v1/stats?stats=season&group=hitting&season=YYYY&sportId=1&limit=1000
  /api/v1/stats?stats=season&group=pitching&season=YYYY&sportId=1&limit=1000
  /api/v1/people/{id}/stats?stats=gameLog&season=YYYY&group=hitting  -> recent form

The field names below follow the public API's documented response shape. They were not
live-verified from the build sandbox (no outbound network there); the first run on a
real machine is the integration test -- see README.
"""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import requests

from common.http_cache import cached_get

from .teams import norm_team

BASE = "https://statsapi.mlb.com/api/v1"
CACHE_DIR = Path(os.environ.get("MLB_CACHE_DIR", ".cache"))
_SESSION = requests.Session()
_SESSION.headers.update({"User-Agent": "mlb-prop-tracker/1.0 (personal research tool)"})


def _get(path: str, params: dict | None = None, cache_key: str | None = None, ttl_sec: int = 900) -> dict:
    return cached_get(f"{BASE}{path}", params, CACHE_DIR, cache_key, ttl_sec, session=_SESSION)


# ---------------- teams ----------------
def parse_teams(payload: dict) -> dict[str, int]:
    """-> {canonical_abbr: team_id}"""
    out = {}
    for t in payload.get("teams", []):
        try:
            out[norm_team(t.get("abbreviation") or t.get("name"))] = t["id"]
        except ValueError:
            continue
    return out


def get_team_ids() -> dict[str, int]:
    return parse_teams(_get("/teams", {"sportId": 1}, cache_key="teams", ttl_sec=86400))


# ---------------- schedule ----------------
def parse_schedule(payload: dict) -> list[dict]:
    """-> [{game_pk, date, time_utc, home, away, venue, home_sp, home_sp_id, away_sp, away_sp_id, status}]"""
    games = []
    for d in payload.get("dates", []):
        for g in d.get("games", []):
            home = g["teams"]["home"]
            away = g["teams"]["away"]

            def sp(side):
                p = side.get("probablePitcher") or {}
                return p.get("fullName"), p.get("id")

            hsp, hsp_id = sp(home)
            asp, asp_id = sp(away)
            games.append({
                "game_pk": g.get("gamePk"),
                "date": d.get("date"),
                "time_utc": g.get("gameDate"),
                "home": norm_team(home["team"].get("abbreviation") or home["team"]["name"]),
                "away": norm_team(away["team"].get("abbreviation") or away["team"]["name"]),
                "venue": (g.get("venue") or {}).get("name"),
                "home_sp": hsp, "home_sp_id": hsp_id,
                "away_sp": asp, "away_sp_id": asp_id,
                "status": (g.get("status") or {}).get("detailedState"),
            })
    return games


def get_schedule(date_str: str) -> list[dict]:
    payload = _get("/schedule", {"sportId": 1, "date": date_str, "hydrate": "probablePitcher,team"},
                   cache_key=f"schedule_{date_str}", ttl_sec=600)
    return parse_schedule(payload)


# ---------------- rosters / IL status ----------------
IL_CODES = {"D7", "D10", "D15", "D60", "DI", "IL"}  # any injured-list status code


def parse_roster(payload: dict) -> list[dict]:
    """-> [{player_id, name, position, status_code, status_desc, on_il}]"""
    out = []
    for r in payload.get("roster", []):
        code = (r.get("status") or {}).get("code", "")
        desc = (r.get("status") or {}).get("description", "")
        on_il = code in IL_CODES or "injured" in desc.lower() or code.startswith("D")
        out.append({
            "player_id": r["person"]["id"],
            "name": r["person"]["fullName"],
            "position": (r.get("position") or {}).get("abbreviation"),
            "status_code": code,
            "status_desc": desc,
            "on_il": bool(on_il),
        })
    return out


def get_roster(team_id: int) -> list[dict]:
    return parse_roster(_get(f"/teams/{team_id}/roster", {"rosterType": "40Man"},
                             cache_key=f"roster_{team_id}", ttl_sec=1800))


# ---------------- player handedness ----------------
def parse_person(payload: dict) -> dict:
    p = payload["people"][0]
    return {
        "player_id": p["id"],
        "name": p["fullName"],
        "bats": (p.get("batSide") or {}).get("code"),      # L / R / S
        "throws": (p.get("pitchHand") or {}).get("code"),  # L / R
    }


def get_person(player_id: int) -> dict:
    return parse_person(_get(f"/people/{player_id}", cache_key=f"person_{player_id}", ttl_sec=86400 * 30))


# ---------------- season stats ----------------
def parse_hitting_stats(payload: dict) -> list[dict]:
    """-> rows with the same column names the analysis layer expects."""
    rows = []
    for block in payload.get("stats", []):
        for s in block.get("splits", []):
            st = s.get("stat", {})
            team = s.get("team") or {}
            try:
                abbr = norm_team(team.get("abbreviation") or team.get("name"))
            except ValueError:
                abbr = None
            rows.append({
                "player_id": (s.get("player") or {}).get("id"),
                "Player": (s.get("player") or {}).get("fullName"),
                "Team": abbr,
                "G": st.get("gamesPlayed", 0), "AB": st.get("atBats", 0), "R": st.get("runs", 0),
                "H": st.get("hits", 0), "2B": st.get("doubles", 0), "3B": st.get("triples", 0),
                "HR": st.get("homeRuns", 0), "RBI": st.get("rbi", 0), "BB": st.get("baseOnBalls", 0),
                "SO": st.get("strikeOuts", 0), "SB": st.get("stolenBases", 0), "CS": st.get("caughtStealing", 0),
                "AVG": float(st.get("avg", 0) or 0), "OBP": float(st.get("obp", 0) or 0),
                "SLG": float(st.get("slg", 0) or 0), "OPS": float(st.get("ops", 0) or 0),
                "PA": st.get("plateAppearances", 0),
            })
    return rows


def get_hitting_stats(season: int) -> list[dict]:
    payload = _get("/stats", {"stats": "season", "group": "hitting", "season": season, "sportId": 1,
                              "limit": 2000, "playerPool": "ALL"},
                   cache_key=f"hitting_{season}", ttl_sec=3600)
    return parse_hitting_stats(payload)


def parse_pitching_stats(payload: dict) -> list[dict]:
    rows = []
    for block in payload.get("stats", []):
        for s in block.get("splits", []):
            st = s.get("stat", {})
            team = s.get("team") or {}
            try:
                abbr = norm_team(team.get("abbreviation") or team.get("name"))
            except ValueError:
                abbr = None
            rows.append({
                "player_id": (s.get("player") or {}).get("id"),
                "Player": (s.get("player") or {}).get("fullName"),
                "Team": abbr,
                "ERA": float(st.get("era", 0) or 0), "G": st.get("gamesPlayed", 0),
                "GS": st.get("gamesStarted", 0), "IP": st.get("inningsPitched", "0.0"),
                "H": st.get("hits", 0), "BB": st.get("baseOnBalls", 0), "SO": st.get("strikeOuts", 0),
                "HR": st.get("homeRuns", 0), "WHIP": float(st.get("whip", 0) or 0),
            })
    return rows


def get_pitching_stats(season: int) -> list[dict]:
    payload = _get("/stats", {"stats": "season", "group": "pitching", "season": season, "sportId": 1,
                              "limit": 2000, "playerPool": "ALL"},
                   cache_key=f"pitching_{season}", ttl_sec=3600)
    return parse_pitching_stats(payload)


# ---------------- game logs (recent form) ----------------
def parse_game_log(payload: dict) -> list[dict]:
    """-> per-game rows: [{date, H, R, RBI, HR, AB}] newest last."""
    out = []
    for block in payload.get("stats", []):
        for s in block.get("splits", []):
            st = s.get("stat", {})
            out.append({"date": s.get("date"), "H": st.get("hits", 0), "R": st.get("runs", 0),
                        "RBI": st.get("rbi", 0), "HR": st.get("homeRuns", 0), "AB": st.get("atBats", 0)})
    return sorted(out, key=lambda r: r["date"] or "")


def get_game_log(player_id: int, season: int, group: str = "hitting") -> list[dict]:
    payload = _get(f"/people/{player_id}/stats", {"stats": "gameLog", "season": season, "group": group},
                   cache_key=f"gamelog_{group}_{player_id}_{season}", ttl_sec=3600)
    return parse_game_log(payload)


# ---------------- standings (for moneyline's Pythagorean win%) ----------------
def parse_standings(payload: dict) -> dict[str, dict]:
    """-> {team_abbr: {wins, losses, scored, allowed}}. `team.name` in this response is the
    bare nickname (e.g. "Rays", not "Tampa Bay Rays") -- norm_team()'s nickname-match
    fallback resolves it, verified live."""
    out = {}
    for block in payload.get("records", []):
        for t in block.get("teamRecords", []):
            try:
                abbr = norm_team(t["team"]["name"])
            except (KeyError, ValueError):
                continue
            out[abbr] = {
                "wins": t.get("wins", 0), "losses": t.get("losses", 0),
                "scored": t.get("runsScored", 0), "allowed": t.get("runsAllowed", 0),
            }
    return out


def get_standings(season: int) -> dict[str, dict]:
    payload = _get("/standings", {"leagueId": "103,104", "season": season},
                   cache_key=f"standings_{season}", ttl_sec=1800)
    return parse_standings(payload)


def ip_to_innings(ip_str) -> float:
    """Baseball IP notation: X.1 = X and 1/3, X.2 = X and 2/3."""
    s = str(ip_str)
    whole, _, frac = s.partition(".")
    return int(whole or 0) + (int(frac) if frac else 0) / 3.0


# ---------------- head-to-head (real, added 2026-09-08) ----------------
def parse_head_to_head(payload: dict, limit: int) -> list[dict]:
    """-> [{date, home, away, home_score, away_score, winner}, ...] most-recent-first,
    regular-season games only (gameType == "R" -- the raw endpoint also returns spring
    training/exhibition games, which would misrepresent a "recent meetings" trend), capped
    at `limit`. Scores come from the SAME schedule response, no second endpoint needed
    (verified live: teams.{home,away}.score present directly on completed games)."""
    games = []
    for d in payload.get("dates", []):
        for g in d.get("games", []):
            if g.get("gameType") != "R" or (g.get("status") or {}).get("detailedState") != "Final":
                continue
            home, away = g["teams"]["home"], g["teams"]["away"]
            if home.get("score") is None or away.get("score") is None:
                continue
            try:
                home_abbr = norm_team(home["team"].get("abbreviation") or home["team"]["name"])
                away_abbr = norm_team(away["team"].get("abbreviation") or away["team"]["name"])
            except ValueError:
                continue
            home_score, away_score = home["score"], away["score"]
            winner = "home" if home_score > away_score else ("away" if away_score > home_score else "tie")
            games.append({
                "date": g.get("officialDate"), "home": home_abbr, "away": away_abbr,
                "home_score": home_score, "away_score": away_score, "winner": winner,
            })
    games.sort(key=lambda r: r["date"], reverse=True)
    return games[:limit]


def get_head_to_head(team_a: str, team_b: str, limit: int = 5, lookback_years: int = 3) -> list[dict]:
    """Most recent `limit` regular-season meetings between two teams within the last
    `lookback_years` seasons, most recent first, stopping early once `limit` is reached.

    Queries ONE CALENDAR YEAR at a time (current year backward), never one wide multi-year
    range. Found live 2026-09-08: the /schedule endpoint's startDate/endDate range silently
    returns FEWER, OLDER results the WIDER the span gets (a real, undocumented API bug, not
    a caching or code issue -- reproduced with a cache-free direct request: a 2023-2026 span
    topped out at 2024-07-28, while the SAME endpoint queried per-calendar-year returned
    complete, correct results through the actual current date each time). Any two MLB teams
    play often enough (division rivals 13+ times/season, even rare interleague pairs
    periodically) that this window reliably covers real, recent games -- verified live, not
    assumed."""
    ids = get_team_ids()
    try:
        team_a_id, team_b_id = ids[norm_team(team_a)], ids[norm_team(team_b)]
    except (KeyError, ValueError):
        return []
    cache_prefix = f"h2h_{min(team_a_id, team_b_id)}_{max(team_a_id, team_b_id)}"
    found: list[dict] = []
    this_year = date.today().year
    for year in range(this_year, this_year - lookback_years - 1, -1):
        payload = _get("/schedule", {"sportId": 1, "teamId": team_a_id, "opponentId": team_b_id,
                                     "startDate": f"{year}-01-01", "endDate": f"{year}-12-31"},
                       cache_key=f"{cache_prefix}_{year}", ttl_sec=21600)
        found.extend(parse_head_to_head(payload, limit))
        if len(found) >= limit:
            break
    found.sort(key=lambda r: r["date"], reverse=True)
    return found[:limit]
