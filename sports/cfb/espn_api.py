"""
ESPN's unofficial/undocumented "hidden" API -- no key, free, but not officially supported
and could change shape without notice. Endpoints used (all GET, JSON), verified live
against real responses during this build (2026-09-03):

  site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard?dates=YYYYMMDD
      -> that date's games: teams, venue, kickoff time (same shape as NFL's scoreboard)
  site.api.espn.com/apis/site/v2/sports/football/college-football/teams/{espn_id}?enable=roster
      -> full roster with position, headshot
  site.api.espn.com/apis/site/v2/sports/football/college-football/teams/{espn_id}/schedule
      -> that team's full-season schedule with a completed/not-completed status per game --
         used to derive games-played (see games_played_so_far below), because CFB's season-
         stats endpoint has no GP field the way NFL's does (verified live: its `passing`/
         `rushing`/`receiving` categories have no "GP" label at all).
  site.web.api.espn.com/apis/common/v3/sports/football/college-football/athletes/{id}/stats
      -> season stats broken out by category, same shape as NFL's stats endpoint minus GP.

Unlike NFL, this module does NOT parse per-player injury status from the roster response.
Verified live: both the roster-embedded `injuries[]` field and ESPN's dedicated core-API
injuries endpoint (sports.core.api.espn.com/.../college-football/teams/{id}/injuries) came
back completely empty across every major program tested (Alabama, Auburn, Notre Dame,
Michigan, Georgia, plus a wider sample) -- the one non-empty hit found was a stale record
from 2022, not current data. ESPN simply doesn't maintain a structured CFB injury feed the
way it does for NFL. See sports/cfb/injuries.py for the real source (RotoWire) used instead.

Same UA note as NFL's wrapper: plain default UA works fine here too (verified live, no
403s), so deliberately not setting a descriptive one, consistent with sports/nfl/espn_api.py.
"""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import requests

from common.http_cache import cached_get

from .teams import espn_id, norm_team

SITE_BASE = "https://site.api.espn.com/apis/site/v2/sports/football/college-football"
STATS_BASE = "https://site.web.api.espn.com/apis/common/v3/sports/football/college-football"
STANDINGS_BASE = "https://site.api.espn.com/apis/v2/sports/football/college-football"
CACHE_DIR = Path(os.environ.get("CFB_CACHE_DIR", ".cache"))
_SESSION = requests.Session()


def _get(url: str, params: dict | None = None, cache_key: str | None = None, ttl_sec: int = 900):
    return cached_get(url, params, CACHE_DIR, cache_key, ttl_sec, session=_SESSION)


# ---------------- schedule ----------------
def parse_schedule(payload: dict) -> list[dict]:
    """-> [{game_id, date, time_utc, home, away, venue}]. Skips any game where either side
    isn't a known FBS team (e.g. an FCS/D2 opponent) -- that's expected and out of scope,
    not a bug; see sports/cfb/teams.py's norm_team docstring."""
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
    scoreboard's own `dates` param."""
    espn_date = date_str.replace("-", "")
    payload = _get(f"{SITE_BASE}/scoreboard", {"dates": espn_date},
                   cache_key=f"cfb_schedule_{espn_date}", ttl_sec=600)
    return parse_schedule(payload)


# ---------------- roster (identity only -- no injury signal here, see injuries.py) ----------------
def parse_roster(payload: dict) -> list[dict]:
    """-> [{player_id, name, position, headshot}]. Deliberately no blocked/block_reason
    fields -- unlike NFL's parse_roster, this data source has no usable injury signal to
    compute them from."""
    out = []
    for a in payload.get("team", {}).get("athletes", []):
        out.append({
            "player_id": a.get("id"),
            "name": a.get("fullName"),
            "position": (a.get("position") or {}).get("abbreviation"),
            "headshot": (a.get("headshot") or {}).get("href"),
        })
    return out


def get_team_roster(team_abbr: str) -> list[dict]:
    tid = espn_id(team_abbr)
    payload = _get(f"{SITE_BASE}/teams/{tid}", {"enable": "roster"},
                   cache_key=f"cfb_roster_{tid}", ttl_sec=1800)
    return parse_roster(payload)


# ---------------- games played so far (replaces NFL's reliance on a GP stat field) ----------------
def games_played_so_far(team_abbr: str, season: int) -> int:
    """Counts completed games from the team's own SEASON-SPECIFIC schedule. Real, verifiable
    data -- not a fabricated or assumed rate. `season` matters: the schedule endpoint
    defaults to the current season, but season-total stats (parse_athlete_season_stats) are
    pulled for whatever `season` the caller is scoring against -- pairing this season's GP
    with last season's stat totals (or vice versa) would silently produce a meaningless rate.
    Verified live that `?season=YYYY` correctly scopes the schedule response."""
    tid = espn_id(team_abbr)
    payload = _get(f"{SITE_BASE}/teams/{tid}/schedule", {"season": season},
                   cache_key=f"cfb_teamsched_{tid}_{season}", ttl_sec=1800)
    count = 0
    for e in payload.get("events", []):
        comp = (e.get("competitions") or [{}])[0]
        if (comp.get("status") or {}).get("type", {}).get("completed"):
            count += 1
    return count


# ---------------- season stats (per player, by category -- no GP label, see module docstring) ----------------
_STAT_FIELDS = {
    "passing": {"YDS": "pass_yds", "TD": "pass_td", "INT": "int"},
    "rushing": {"YDS": "rush_yds", "TD": "rush_td"},
    "receiving": {"REC": "rec", "YDS": "rec_yds", "TD": "rec_td"},
}


def parse_athlete_season_stats(payload: dict, season: int) -> dict | None:
    """-> {pass_yds, pass_td, int, rush_yds, rush_td, rec, rec_yds, rec_td} for the requested
    season, only the keys that category actually had. None if the player has no stat row for
    that season at all. No GP key -- callers pair this with games_played_so_far()."""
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
                   cache_key=f"cfb_athlete_stats_{player_id}", ttl_sec=21600)
    return parse_athlete_season_stats(payload, season)


# ---------------- standings (for moneyline's Pythagorean win%) ----------------
def _flatten_standings(node: dict) -> list[dict]:
    entries = (node.get("standings") or {}).get("entries", [])
    out = list(entries)
    for c in node.get("children") or []:
        out.extend(_flatten_standings(c))
    return out


def parse_standings(payload: dict) -> dict[str, dict]:
    """-> {team_abbr: {wins, losses, scored, allowed}}.

    Each entry's `stats` list repeats the SAME field names once per split (Overall, Home,
    Away, vs Division, vs Conf., vs AP Top 25, ...) back to back, in that order -- verified
    live. There is no plain "losses" field, only an "overall" record string like "1-0". A
    naive {name: value for ... in stats} dict comprehension silently keeps the LAST
    occurrence of each name (the final split, "vs USA ranked teams", usually all zeros this
    early in a season) instead of the real season-to-date Overall numbers -- take the FIRST
    occurrence of each instead."""
    out = {}
    for e in _flatten_standings(payload):
        try:
            abbr = norm_team(e["team"]["abbreviation"])
        except (KeyError, ValueError):
            continue
        first = {}
        overall_record = "0-0"
        for s in e.get("stats", []):
            name = s.get("name")
            if name == "overall":
                overall_record = s.get("displayValue") or overall_record
            elif name not in first:
                first[name] = s.get("value")
        wins_str, _, losses_str = overall_record.partition("-")
        out[abbr] = {
            "wins": int(first.get("wins") or 0),
            "losses": int(losses_str) if losses_str.isdigit() else 0,
            "scored": int(first.get("pointsFor") or 0), "allowed": int(first.get("pointsAgainst") or 0),
        }
    return out


def get_standings() -> dict[str, dict]:
    """Same two-call merge sports/cfb/teams.py's compilation needed: the main FBS group
    (?group=80) does not flatten Sun Belt's teams (they sit one level deeper, under East/
    West divisions) -- ?group=37 is fetched separately and merged in. Verified live; see
    teams.py's module docstring for the original discovery."""
    main = _get(f"{STANDINGS_BASE}/standings", {"group": 80}, cache_key="cfb_standings_fbs", ttl_sec=1800)
    sunbelt = _get(f"{STANDINGS_BASE}/standings", {"group": 37}, cache_key="cfb_standings_sunbelt", ttl_sec=1800)
    out = parse_standings(main)
    out.update(parse_standings(sunbelt))
    return out


# ---------------- head-to-head (real, added 2026-09-08) ----------------
def parse_head_to_head(payload: dict, opponent_abbr: str, limit: int) -> list[dict]:
    """Same shape/reasoning as sports/nfl/espn_api.py's parse_head_to_head -- filters one
    team's full-season schedule payload down to completed games against `opponent_abbr`."""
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
    """Same shape/reasoning as sports/nfl/espn_api.py's get_head_to_head -- season-by-season
    fetch of team_a's own schedule, filtered client-side for team_b, capped lookback rather
    than reaching arbitrarily far back. Even more load-bearing for CFB than NFL: verified
    live 2026-09-08, Alabama vs Oregon (non-conference) needed to reach back to 2001 (24
    years) for 5 meetings -- completely different programs/eras, not a meaningful "trend."
    A genuinely infrequent pair correctly returns fewer than `limit` (even zero)."""
    try:
        team_a_id, team_b_abbr = espn_id(team_a), norm_team(team_b)
    except ValueError:
        return []
    this_year = date.today().year
    found: list[dict] = []
    for season in range(this_year, this_year - lookback_years - 1, -1):
        payload = _get(f"{SITE_BASE}/teams/{team_a_id}/schedule", {"season": season},
                       cache_key=f"cfb_schedule_{team_a_id}_{season}", ttl_sec=21600)
        found.extend(parse_head_to_head(payload, team_b_abbr, limit))
        if len(found) >= limit:
            break
    found.sort(key=lambda r: r["date"], reverse=True)
    return found[:limit]
