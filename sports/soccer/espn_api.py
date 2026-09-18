"""
ESPN's unofficial/undocumented "hidden" API -- no key, free. Endpoints used (all GET,
JSON), verified live against real responses during this build (2026-09-04):

  site.api.espn.com/apis/site/v2/sports/soccer/{espn_slug}/scoreboard?dates=YYYYMMDD
      -> that date's games for one league: teams, venue, kickoff time
  site.api.espn.com/apis/site/v2/sports/soccer/{espn_slug}/teams/{espn_id}?enable=roster
      -> full roster with position, headshot
  site.api.espn.com/apis/v2/sports/soccer/{espn_slug}/standings
      -> wins/losses/goals-for/goals-against/gamesPlayed per team (ESPN reuses generic
         "points"-named fields for goals in soccer -- pointsFor/pointsAgainst ARE goals)
  site.web.api.espn.com/apis/common/v3/sports/soccer/athletes/{id}/stats
      -> per-season career stats. Real, verified divergence from NFL/CFB's per-league-in-path
         stats URL: soccer's stats endpoint has NO league segment in the path at all (a
         player's stats aren't fetched per-league the way NFL/CFB's are). `statistics` is a
         list of ALL season blocks the player has (not filtered by any query param tried --
         a `?season=` param had no visible effect), each carrying its own `season.year` --
         callers must filter that list themselves for the season they want.
      Confirmed labels (verified live via a real EPL forward, Viktor Gyökeres, 2025-26
      season -- 14 goals, 1 assist, 22 shots on target, 26 starts): STRT (starts -- NOT
      total appearances including substitute apps; a documented proxy, not exact), FC, FA,
      YC, RC, G (goals), A (assists), SHOT (shots), SOG (shots on target), OF (offsides).

Unlike NFL/CFB, EVERY function here takes a `league` key (from sports/soccer/leagues.LEAGUES)
since ESPN's soccer API is per-league-scoped for schedule/roster/standings (but NOT for
player stats, per the divergence above) -- a real structural difference from the
single-sport-path CFB/NFL wrappers this module is otherwise modeled on.

This module does NOT parse per-player injury status -- verified live (same finding as CFB):
both the roster-embedded `injuries[]` field and the dedicated core-API injuries endpoint came
back completely empty across every EPL team tested. See sports/soccer/injuries.py for the
real source (RotoWire) used instead.
"""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import requests

from common.http_cache import cached_get

from .leagues import espn_slug
from .teams import espn_id

SITE_BASE = "https://site.api.espn.com/apis/site/v2/sports/soccer"
STANDINGS_BASE = "https://site.api.espn.com/apis/v2/sports/soccer"
STATS_BASE = "https://site.web.api.espn.com/apis/common/v3/sports/soccer"
CACHE_DIR = Path(os.environ.get("SOCCER_CACHE_DIR", ".cache"))
_SESSION = requests.Session()


def _get(url: str, params: dict | None = None, cache_key: str | None = None, ttl_sec: int = 900):
    return cached_get(url, params, CACHE_DIR, cache_key, ttl_sec, session=_SESSION)


# ---------------- schedule ----------------
def parse_schedule(payload: dict, league: str) -> list[dict]:
    """-> [{game_id, date, time_utc, home, away, venue}]. Team abbreviations are resolved
    through norm_team(value, league) by the caller (teams.py); this function returns ESPN's
    raw abbreviations, skipping any competition ESPN itself didn't shape as a normal 2-team
    match (byes, TBD fixtures)."""
    games = []
    for e in payload.get("events", []):
        comp = (e.get("competitions") or [{}])[0]
        competitors = comp.get("competitors", [])
        home = next((c for c in competitors if c.get("homeAway") == "home"), None)
        away = next((c for c in competitors if c.get("homeAway") == "away"), None)
        if not (home and away):
            continue
        home_abbr = (home.get("team") or {}).get("abbreviation")
        away_abbr = (away.get("team") or {}).get("abbreviation")
        if not (home_abbr and away_abbr):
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


def get_schedule(date_str: str, league: str) -> list[dict]:
    slug = espn_slug(league)
    espn_date = date_str.replace("-", "")
    payload = _get(f"{SITE_BASE}/{slug}/scoreboard", {"dates": espn_date},
                   cache_key=f"soccer_{league}_schedule_{espn_date}", ttl_sec=600)
    return parse_schedule(payload, league)


# ---------------- teams (only the 5 DYNAMIC_LEAGUES call this -- see teams.py) ----------------
def parse_teams(payload: dict) -> list[dict]:
    """-> [{abbreviation, display, location, id, short}]. Same 5 raw ESPN fields
    sports/soccer/teams.py's static TEAMS entries were built from by hand (displayName ->
    display, location -> location, abbreviation -> abbreviation, id -> id as int); `short`
    (shortDisplayName) is included only for teams.py's collision-disambiguation fallback."""
    out = []
    for entry in (payload.get("sports") or [{}])[0].get("leagues", [{}])[0].get("teams", []):
        t = entry.get("team", {})
        out.append({
            "abbreviation": t.get("abbreviation"),
            "display": t.get("displayName"),
            "location": t.get("location"),
            "id": int(t["id"]) if t.get("id") is not None else None,
            "short": t.get("shortDisplayName") or t.get("displayName") or "",
        })
    return out


def get_teams(league: str) -> list[dict]:
    slug = espn_slug(league)
    payload = _get(f"{SITE_BASE}/{slug}/teams",
                   cache_key=f"soccer_{league}_teams", ttl_sec=3600)
    return parse_teams(payload)


# ---------------- team schedule (feeds Corners' recent-completed-games sample) ----------------
def parse_team_schedule(payload: dict) -> list[dict]:
    """-> [{event_id, completed}], most recent last (ESPN's own order, not re-sorted)."""
    out = []
    for e in payload.get("events", []):
        comp = (e.get("competitions") or [{}])[0]
        out.append({
            "event_id": e.get("id"),
            "completed": bool((comp.get("status") or {}).get("type", {}).get("completed")),
        })
    return out


def get_team_schedule(team_espn_id: int, league: str) -> list[dict]:
    slug = espn_slug(league)
    payload = _get(f"{SITE_BASE}/{slug}/teams/{team_espn_id}/schedule",
                   cache_key=f"soccer_{league}_teamsched_{team_espn_id}", ttl_sec=3600)
    return parse_team_schedule(payload)


# ---------------- per-match corners (feeds the Corners prop -- see core.py's corners_tier) ----------------
def parse_match_corners(payload: dict) -> dict | None:
    """-> {home_id, home_corners, away_id, away_corners} or None if this match's boxscore
    has no wonCorners stat at all (verified live: present on completed EPL matches; not
    verified for every league/division this build now covers -- treat a miss as "no data
    for this match," never as zero)."""
    box = payload.get("boxscore", {})
    teams = box.get("teams", [])
    if len(teams) != 2:
        return None
    result = {}
    for i, side in enumerate(("home", "away")):
        team = teams[i].get("team", {})
        corners = None
        for stat in teams[i].get("statistics", []):
            if stat.get("name") == "wonCorners":
                try:
                    corners = int(stat.get("displayValue"))
                except (TypeError, ValueError):
                    corners = None
                break
        if corners is None:
            return None
        result[f"{side}_id"] = int(team["id"]) if team.get("id") is not None else None
        result[f"{side}_corners"] = corners
    return result


def get_match_corners(event_id: str, league: str) -> dict | None:
    slug = espn_slug(league)
    # 21-day TTL -- a completed match's boxscore is immutable; caching this long avoids
    # re-fetching the same historical game every run once a team's recent-games sample
    # includes it (unlike the schedule/roster caches above, which cover data that changes).
    payload = _get(f"{SITE_BASE}/{slug}/summary", {"event": event_id},
                   cache_key=f"soccer_{league}_corners_{event_id}", ttl_sec=1_814_400)
    return parse_match_corners(payload)


# ---------------- first goal method (feeds the Goal Method prop -- see core.py's GOAL_METHODS) ----------------
def classify_first_goal_text(key_events: list[dict]) -> str:
    """key_events: a match's raw `keyEvents` list from the summary endpoint. -> one of
    core.GOAL_METHODS, classifying the chronologically FIRST scoring play's commentary text.
    "no_goal" if the match has no scoring play at all (a real, common outcome -- most
    keyEvents lists include many non-goal events, e.g. kickoffs/cards/substitutions, that
    must not be mistaken for "no goal" just because they aren't goals). See core.py's
    GOAL_METHODS docstring for the exact phrasings this was verified against live."""
    goals = [e for e in (key_events or []) if e.get("scoringPlay")]
    if not goals:
        return "no_goal"
    text = (goals[0].get("text") or "").lower()
    if text.startswith("own goal"):
        return "own_goal"
    if "free kick" in text:
        return "free_kick"
    if "header" in text:
        return "header"
    return "shot"  # the default/most common method, including penalties (see core.py note)


def get_match_first_goal_method(event_id: str, league: str) -> str:
    slug = espn_slug(league)
    payload = _get(f"{SITE_BASE}/{slug}/summary", {"event": event_id, "enable": "commentary,plays"},
                   cache_key=f"soccer_{league}_firstgoal_{event_id}", ttl_sec=1_814_400)
    return classify_first_goal_text(payload.get("keyEvents", []))


# ---------------- roster (identity only -- no injury signal, see module docstring) ----------------
def parse_roster(payload: dict) -> list[dict]:
    """-> [{player_id, name, position, headshot}]."""
    out = []
    for a in payload.get("team", {}).get("athletes", []):
        out.append({
            "player_id": a.get("id"),
            "name": a.get("fullName"),
            "position": (a.get("position") or {}).get("abbreviation"),
            "headshot": (a.get("headshot") or {}).get("href"),
        })
    return out


def get_team_roster(team_espn_id: int, league: str) -> list[dict]:
    slug = espn_slug(league)
    payload = _get(f"{SITE_BASE}/{slug}/teams/{team_espn_id}", {"enable": "roster"},
                   cache_key=f"soccer_{league}_roster_{team_espn_id}", ttl_sec=1800)
    return parse_roster(payload)


# ---------------- standings (goals for/against + gamesPlayed -- feeds the goal-expectancy model) ----------------
def parse_standings(payload: dict) -> dict[str, dict]:
    """-> {espn_abbr: {wins, losses, ties, scored, allowed, games_played}}. Unlike CFB,
    ESPN's soccer standings carry `gamesPlayed` directly -- no schedule-derived workaround
    needed. No repeated-split-name bug found here (verified: soccer standings' stats list
    has no duplicate names the way CFB's Overall/Home/Away/... blocks did), so a plain
    {name: value} dict comprehension is safe, unlike sports/cfb/espn_api.py's fix."""
    out = {}

    def walk(node):
        entries = (node.get("standings") or {}).get("entries", [])
        for e in entries:
            abbr = (e.get("team") or {}).get("abbreviation")
            if not abbr:
                continue
            stats = {s.get("name"): s.get("value") for s in e.get("stats", [])}
            out[abbr] = {
                "wins": int(stats.get("wins") or 0), "losses": int(stats.get("losses") or 0),
                "ties": int(stats.get("ties") or 0),
                "scored": int(stats.get("pointsFor") or 0), "allowed": int(stats.get("pointsAgainst") or 0),
                "games_played": int(stats.get("gamesPlayed") or 0),
            }
        for c in node.get("children") or []:
            walk(c)

    walk(payload)
    return out


def get_standings(league: str) -> dict[str, dict]:
    slug = espn_slug(league)
    payload = _get(f"{STANDINGS_BASE}/{slug}/standings", None,
                   cache_key=f"soccer_{league}_standings", ttl_sec=1800)
    return parse_standings(payload)


# ---------------- season stats (per player -- NOT league-scoped in the URL, see docstring) ----------------
_STAT_FIELDS = {"G": "goals", "A": "assists", "SOG": "shots_on_target", "STRT": "starts"}


def parse_athlete_season_stats(payload: dict, season: int) -> dict | None:
    """-> {goals, assists, shots_on_target, starts} for the season whose `season.year`
    matches, or None if the player has no stat block for that year at all (e.g. hasn't
    played, or transferred in after the fact)."""
    for cat in payload.get("categories", []):
        labels = cat.get("labels", [])
        for s in cat.get("statistics", []):
            if (s.get("season") or {}).get("year") != season:
                continue
            stats = s.get("stats", [])
            row = {}
            for label, field in _STAT_FIELDS.items():
                if label in labels:
                    idx = labels.index(label)
                    if idx < len(stats):
                        try:
                            row[field] = int(str(stats[idx]).replace(",", ""))
                        except ValueError:
                            pass
            return row if row else None
    return None


def get_athlete_season_stats(player_id, season: int) -> dict | None:
    payload = _get(f"{STATS_BASE}/athletes/{player_id}/stats", None,
                   cache_key=f"soccer_athlete_stats_{player_id}", ttl_sec=21600)
    return parse_athlete_season_stats(payload, season)


# ---------------- head-to-head (real, added 2026-09-08) ----------------
def parse_head_to_head(payload: dict, opponent_abbr: str, limit: int) -> list[dict]:
    """Same shape/reasoning as sports/nfl/espn_api.py's parse_head_to_head -- filters one
    team's full-season schedule payload down to completed games against `opponent_abbr`.
    Uses raw ESPN abbreviations directly (no norm_team call), same as parse_schedule above
    -- this module's alias-reconciliation problems are all cross-source (Odds API/RotoWire
    vs ESPN), not ESPN-internal, so raw abbreviations here already match teams.py's table."""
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
        home_abbr = (home.get("team") or {}).get("abbreviation")
        away_abbr = (away.get("team") or {}).get("abbreviation")
        if not (home_abbr and away_abbr) or opponent_abbr not in (home_abbr, away_abbr):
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


def get_head_to_head(team_a: str, team_b: str, league: str, limit: int = 5, lookback_years: int = 4) -> list[dict]:
    """Most recent `limit` completed meetings between two teams within the last
    `lookback_years` seasons, most recent first, stopping early once `limit` is found.
    League-scoped like every other function in this module. Same-league teams play twice a
    season, so this window reliably covers real, recent meetings for same-league pairs --
    verified live 2026-09-08: Arsenal vs Chelsea's last 5 meetings all fell within 2024-2026
    (3 seasons). Cross-competition pairs (two teams that only meet in, say, Champions
    League) can legitimately return fewer than `limit` -- that's real, informative
    information (these teams haven't played much recently), not a bug to paper over by
    reaching further back."""
    try:
        team_a_id = espn_id(team_a, league)
    except ValueError:
        return []
    this_year = date.today().year
    slug = espn_slug(league)
    found: list[dict] = []
    for season in range(this_year, this_year - lookback_years - 1, -1):
        payload = _get(f"{SITE_BASE}/{slug}/teams/{team_a_id}/schedule", {"season": season},
                       cache_key=f"soccer_{league}_schedule_{team_a_id}_{season}", ttl_sec=21600)
        found.extend(parse_head_to_head(payload, team_b, limit))
        if len(found) >= limit:
            break
    found.sort(key=lambda r: r["date"], reverse=True)
    return found[:limit]
