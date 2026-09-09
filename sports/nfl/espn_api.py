"""
ESPN's unofficial/undocumented "hidden" API -- no key, free, but not officially supported
and could change shape without notice. Endpoints used (all GET, JSON), verified live
against real responses during this build (2026-09-03):

  site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?dates=YYYYMMDD
      -> that date's games: teams, venue, kickoff time
  site.api.espn.com/apis/site/v2/sports/football/nfl/teams/{espn_id}?enable=roster,injuries
      -> full roster with position, headshot, AND current injury status embedded per player
         (no separate injuries call needed -- this is the injury gate's only source, see
         injuries.py)
  site.web.api.espn.com/apis/common/v3/sports/football/nfl/athletes/{id}/stats
      -> career stats broken out by season and category (passing/rushing/receiving/...),
         each category's `statistics` list has one row per season the player appeared in

Same caveat MLB's mlb_api.py carries: shapes were verified live but this is still an
unofficial API. Cache aggressively, keep request volume low, and expect to revisit
`parse_*` functions if ESPN changes something.
"""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import requests

from common.http_cache import cached_get

from .teams import espn_id, norm_team

SITE_BASE = "https://site.api.espn.com/apis/site/v2/sports/football/nfl"
CORE_BASE = "https://sports.core.api.espn.com/v2/sports/football/leagues/nfl"
STATS_BASE = "https://site.web.api.espn.com/apis/common/v3/sports/football/nfl"
STANDINGS_BASE = "https://site.api.espn.com/apis/v2/sports/football/nfl"
CACHE_DIR = Path(os.environ.get("NFL_CACHE_DIR", ".cache"))
# Unlike MLB's official API (which wants a descriptive UA) and FanGraphs/Savant (same),
# ESPN's edge returns 403 for an identifying UA string -- verified live during this build.
# Deliberately using requests' plain default UA here, not a missing decision.
_SESSION = requests.Session()


def _get(url: str, params: dict | None = None, cache_key: str | None = None, ttl_sec: int = 900):
    return cached_get(url, params, CACHE_DIR, cache_key, ttl_sec, session=_SESSION)


# ---------------- schedule ----------------
def parse_schedule(payload: dict) -> list[dict]:
    """-> [{game_id, date, time_utc, home, away, venue}]"""
    games = []
    for e in payload.get("events", []):
        comp = (e.get("competitions") or [{}])[0]
        competitors = comp.get("competitors", [])
        home = next((c for c in competitors if c.get("homeAway") == "home"), None)
        away = next((c for c in competitors if c.get("homeAway") == "away"), None)
        if not (home and away):
            continue
        try:
            home_abbr = norm_team(home["team"]["abbreviation"])
            away_abbr = norm_team(away["team"]["abbreviation"])
        except (KeyError, ValueError):
            continue
        games.append({
            "game_id": e.get("id"),
            "date": e.get("date"),
            "time_utc": e.get("date"),
            "home": home_abbr,
            "away": away_abbr,
            "venue": (comp.get("venue") or {}).get("fullName"),
        })
    return games


def get_schedule(date_str: str) -> list[dict]:
    """date_str: 'YYYY-MM-DD'. ESPN buckets games by their local kickoff date, same as the
    scoreboard's own `dates` param -- a late-night game can show up a UTC-day later."""
    espn_date = date_str.replace("-", "")
    payload = _get(f"{SITE_BASE}/scoreboard", {"dates": espn_date},
                   cache_key=f"nfl_schedule_{espn_date}", ttl_sec=600)
    return parse_schedule(payload)


# ---------------- roster + injuries (single call gives both) ----------------
# NFL injury-report designations that mean "not expected to play" -- hard-blocked.
# "Questionable"/"Day-To-Day" alone are NOT blocked: those players routinely do play, and
# blocking them would over-filter a legitimate prop rather than protect against one.
_BLOCKING_INJURY_TYPES = {
    "INJURY_STATUS_OUT", "INJURY_STATUS_IR", "INJURY_STATUS_DOUBTFUL",
    "INJURY_STATUS_SUSPENSION", "INJURY_STATUS_PUP",
}


def parse_roster(payload: dict) -> list[dict]:
    """-> [{player_id, name, position, headshot, on_active_roster, blocked, block_reason}]

    blocked/block_reason are pre-computed here (not just raw injury rows) because ESPN's
    per-player injuries[] entries carry the real signal -- the top-level roster `status`
    field reflects roster designation (active/practice-squad), not game availability.
    """
    out = []
    for a in payload.get("team", {}).get("athletes", []):
        pos = (a.get("position") or {}).get("abbreviation")
        roster_status = (a.get("status") or {}).get("type")  # active / practice-squad / ...
        reasons = []
        for inj in a.get("injuries") or []:
            type_name = (inj.get("type") or {}).get("name")
            if type_name in _BLOCKING_INJURY_TYPES:
                status = inj.get("status", "?")
                detail = (inj.get("details") or {}).get("type", "")
                ret = (inj.get("details") or {}).get("returnDate", "")
                reasons.append(f"{status}" + (f" ({detail})" if detail and detail != "Not Specified" else "")
                                + (f" -- return {ret}" if ret else ""))
        if roster_status == "practice-squad":
            reasons.append("Practice squad (not on active roster)")
        out.append({
            "player_id": a.get("id"),
            "name": a.get("fullName"),
            "position": pos,
            "headshot": (a.get("headshot") or {}).get("href"),
            "on_active_roster": roster_status not in ("practice-squad", None),
            "blocked": bool(reasons),
            "block_reason": " | ".join(reasons),
        })
    return out


def get_team_roster(team_abbr: str) -> list[dict]:
    tid = espn_id(team_abbr)
    payload = _get(f"{SITE_BASE}/teams/{tid}", {"enable": "roster,injuries"},
                   cache_key=f"nfl_roster_{tid}", ttl_sec=1800)
    return parse_roster(payload)


# ---------------- season stats (per player, by season) ----------------
# category name -> (labels row to pull, field name in our normalized row)
_STAT_FIELDS = {
    "passing": {"GP": "GP", "YDS": "pass_yds", "TD": "pass_td", "INT": "int"},
    "rushing": {"GP": "GP", "YDS": "rush_yds", "TD": "rush_td"},
    "receiving": {"GP": "GP", "REC": "rec", "YDS": "rec_yds", "TD": "rec_td"},
}


def parse_athlete_season_stats(payload: dict, season: int) -> dict | None:
    """-> {GP, pass_yds, pass_td, int, rush_yds, rush_td, rec, rec_yds, rec_td} for the
    requested season, only the keys that category actually had. None if the player has
    no stat row for that season at all (e.g. season hasn't started / player didn't play)."""
    row = {}
    found = False
    for cat in payload.get("categories", []):
        fields = _STAT_FIELDS.get(cat.get("name"))
        if not fields:
            continue
        labels = cat.get("labels", [])
        for s in cat.get("statistics", []):
            if (s.get("season") or {}).get("year") != season:
                continue
            stats = s.get("stats", [])
            for label, field in fields.items():
                if label in labels:
                    idx = labels.index(label)
                    if idx < len(stats):
                        try:
                            row[field] = int(str(stats[idx]).replace(",", ""))
                        except ValueError:
                            pass
            found = True
    return row if found else None


def get_athlete_season_stats(player_id, season: int) -> dict | None:
    payload = _get(f"{STATS_BASE}/athletes/{player_id}/stats", None,
                   cache_key=f"nfl_athlete_stats_{player_id}", ttl_sec=21600)
    return parse_athlete_season_stats(payload, season)


# ---------------- standings (for moneyline's Pythagorean win%) ----------------
def _flatten_standings(node: dict) -> list[dict]:
    entries = (node.get("standings") or {}).get("entries", [])
    out = list(entries)
    for c in node.get("children") or []:
        out.extend(_flatten_standings(c))
    return out


def parse_standings(payload: dict) -> dict[str, dict]:
    """-> {team_abbr: {wins, losses, scored, allowed}}."""
    out = {}
    for e in _flatten_standings(payload):
        try:
            abbr = norm_team(e["team"]["abbreviation"])
        except (KeyError, ValueError):
            continue
        stats = {s.get("name"): s.get("value") for s in e.get("stats", [])}
        out[abbr] = {
            "wins": int(stats.get("wins") or 0), "losses": int(stats.get("losses") or 0),
            "scored": int(stats.get("pointsFor") or 0), "allowed": int(stats.get("pointsAgainst") or 0),
        }
    return out


def get_standings() -> dict[str, dict]:
    payload = _get(f"{STANDINGS_BASE}/standings", None, cache_key="nfl_standings", ttl_sec=1800)
    return parse_standings(payload)


# ---------------- head-to-head (real, added 2026-09-08) ----------------
def parse_head_to_head(payload: dict, opponent_abbr: str, limit: int) -> list[dict]:
    """Filters ONE team's full-season schedule payload (`.../teams/{id}/schedule?season=N`)
    down to completed games against `opponent_abbr`. -> [{date, home, away, home_score,
    away_score, winner}, ...], most-recent-first within this one season, capped at `limit`."""
    games = []
    for e in payload.get("events", []):
        comp = (e.get("competitions") or [{}])[0]
        if not (comp.get("status") or {}).get("type", {}).get("completed"):
            continue
        competitors = comp.get("competitors", [])
        home = next((c for c in competitors if c.get("homeAway") == "home"), None)
        away = next((c for c in competitors if c.get("homeAway") == "away"), None)
        if not (home and away):
            continue
        try:
            home_abbr = norm_team(home["team"]["abbreviation"])
            away_abbr = norm_team(away["team"]["abbreviation"])
        except (KeyError, ValueError):
            continue
        if opponent_abbr not in (home_abbr, away_abbr):
            continue
        home_score, away_score = (home.get("score") or {}).get("value"), (away.get("score") or {}).get("value")
        if home_score is None or away_score is None:
            continue
        home_score, away_score = int(home_score), int(away_score)
        winner = "home" if home_score > away_score else ("away" if away_score > home_score else "tie")
        games.append({"date": (e.get("date") or "")[:10], "home": home_abbr, "away": away_abbr,
                      "home_score": home_score, "away_score": away_score, "winner": winner})
    games.sort(key=lambda r: r["date"], reverse=True)
    return games[:limit]


def get_head_to_head(team_a: str, team_b: str, limit: int = 5, lookback_years: int = 6) -> list[dict]:
    """Most recent `limit` completed meetings between two teams within the last
    `lookback_years` seasons, most recent first, stopping early once `limit` is found.
    Fetches team_a's own `.../schedule?season=N` one season at a time (current season
    backward -- no server-side opponent filter on this endpoint, unlike MLB's), filtering
    each season's events for team_b.

    Real, verified constraint, NOT "fetch until 5 is found no matter how far back": two
    teams outside the same division may only meet once every several years. Verified live
    2026-09-08: Seahawks vs Jets (non-division) needed to reach back to 2012 (13 years) for
    5 meetings -- a "recent trend" built from 13-year-old rosters would be misleading, not
    useful. `lookback_years=6` caps this; a genuinely infrequent pair correctly returns
    fewer than `limit` (even zero) rather than reaching further into history to force a
    count -- that's real, informative information, not a bug."""
    try:
        team_a_id, team_b_abbr = espn_id(team_a), norm_team(team_b)
    except ValueError:
        return []
    this_year = date.today().year
    found: list[dict] = []
    for season in range(this_year, this_year - lookback_years - 1, -1):
        payload = _get(f"{SITE_BASE}/teams/{team_a_id}/schedule", {"season": season},
                       cache_key=f"nfl_schedule_{team_a_id}_{season}", ttl_sec=21600)
        found.extend(parse_head_to_head(payload, team_b_abbr, limit))
        if len(found) >= limit:
            break
    found.sort(key=lambda r: r["date"], reverse=True)
    return found[:limit]
