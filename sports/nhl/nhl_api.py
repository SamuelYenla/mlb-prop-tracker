"""
NHL.com's own official API -- unlike every other sport in this codebase (which all use
ESPN's hidden API), NHL uses `api-web.nhle.com` and `api.nhle.com` directly. This is a
deliberate divergence, not an oversight: live verification during this build found NHL.com's
own API strictly better for this project's purposes --

  - One call per team (`club-stats`) returns EVERY skater's AND EVERY goalie's full season
    line, vs. ESPN's per-player calls every other sport needs.
  - Real, unambiguous field names -- no ESPN-hockey-style false-friend gotcha (ESPN's own
    `stats` endpoint for NHL has a field literally named `shootoutGoals` labeled `"SOG"`,
    which someone could easily mistake for shots on goal; NHL.com's own API just calls the
    real shots field `shots`).
  - Real logo URLs already embedded in schedule/standings responses.
  - A real structured `shotType` field per goal (wrist/slap/snap/deflected/...) for the Goal
    Method prop -- zero text-classification risk, unlike soccer's build.

Endpoints used (all GET, JSON, no key, verified live 2026-09-15):
  api-web.nhle.com/v1/schedule/{YYYY-MM-DD}
      -> that date's full slate, every team, in one call (`gameWeek[].games[]`)
  api-web.nhle.com/v1/roster/{abbr}/current
      -> {forwards, defensemen, goalies} -- ALREADY bucketed the way this build needs, no
         flatten-and-classify logic required (a real simplification vs. ESPN's grouped-by-
         C/LW/RW/D/G roster shape, which soccer had to flatten from a similar structure)
  api-web.nhle.com/v1/club-stats/{abbr}/{season}/2  (2 = regular season)
      -> {skaters: [...], goalies: [...]} -- full team season stats in one call
  api-web.nhle.com/v1/player/{id}/landing
      -> featuredStats.regularSeason.subSeason.powerPlayPoints -- the ONE field not on
         club-stats; fetched per-player, only when power_play_points is actually requested
  api-web.nhle.com/v1/club-schedule-season/{abbr}/{season}
      -> that team's full season schedule (includes preseason -- filter gameType==2)
  api-web.nhle.com/v1/gamecenter/{gameId}/boxscore
      -> playerByGameStats.{awayTeam,homeTeam}.{forwards,defense}[].blockedShots -- the ONLY
         place blocked shots exist (no season or per-player-game-log aggregate found anywhere
         -- verified live against club-stats, player landing, AND player/{id}/game-log, none
         of which carry it). Same real cost profile as soccer's Corners prop: a per-game field
         with no season aggregate, needing N boxscore fetches per player sampled.
  api-web.nhle.com/v1/gamecenter/{gameId}/play-by-play
      -> plays[] where typeDescKey=="goal" -> details.shotType (real observed values, live-
         verified across 3 real games: "wrist", "slap", "snap", "deflected" -- more hockey
         shot types like "backhand"/"tip-in"/"wraparound" are real and plausible but weren't
         independently observed in this sample; classify off whatever the field actually
         contains, never hardcode an exact enum)
  api-web.nhle.com/v1/standings/now
      -> real teamAbbrev/gamesPlayed/goalFor/goalAgainst/wins/losses/otLosses, feeds
         moneyline's Pythagorean model

No special headers/auth needed for any of the above -- verified live with a bare requests
call. Whether a descriptive vs. plain-default User-Agent matters here was NOT independently
checked (NFL/CFB's ESPN-specific 403-on-descriptive-UA finding is about ESPN's edge
specifically and doesn't necessarily transfer to this completely different domain) -- if a
403 ever appears here, that's the first thing to check, not assumed either way in advance.
"""
from __future__ import annotations

import os
from pathlib import Path

import requests

from common.http_cache import cached_get

from .teams import norm_team, team_id

BASE = "https://api-web.nhle.com/v1"
STATS_REST_BASE = "https://api.nhle.com/stats/rest/en"
CACHE_DIR = Path(os.environ.get("NHL_CACHE_DIR", ".cache"))
_SESSION = requests.Session()


def _get(url: str, params: dict | None = None, cache_key: str | None = None, ttl_sec: int = 900):
    return cached_get(url, params, CACHE_DIR, cache_key, ttl_sec, session=_SESSION)


# ---------------- schedule ----------------
def parse_schedule(payload: dict, date_str: str) -> list[dict]:
    """-> [{game_id, date, time_utc, home, away, venue, game_type, completed}]. `date_str`
    picks the matching day out of the returned gameWeek[] (the endpoint returns a 7-day
    window centered on the requested date, not just that one day)."""
    games = []
    for day in payload.get("gameWeek", []):
        if day.get("date") != date_str:
            continue
        for g in day.get("games", []):
            try:
                home_abbr = norm_team(g["homeTeam"]["abbrev"])
                away_abbr = norm_team(g["awayTeam"]["abbrev"])
            except (KeyError, ValueError):
                continue
            games.append({
                "game_id": g.get("id"),
                "date": date_str,
                "time_utc": g.get("startTimeUTC"),
                "home": home_abbr,
                "away": away_abbr,
                "venue": (g.get("venue") or {}).get("default"),
                "game_type": g.get("gameType"),
                "completed": g.get("gameState") in ("OFF", "FINAL"),
            })
    return games


def get_schedule(date_str: str) -> list[dict]:
    payload = _get(f"{BASE}/schedule/{date_str}", cache_key=f"nhl_schedule_{date_str}", ttl_sec=600)
    return parse_schedule(payload, date_str)


# ---------------- roster (already bucketed forwards/defensemen/goalies) ----------------
def parse_roster(payload: dict) -> list[dict]:
    """-> [{player_id, name, bucket, position_code}]. bucket is "F"/"D"/"G" straight from
    NHL.com's own roster grouping -- no ESPN-style flatten-and-classify needed. No embedded
    injury field here (unlike NFL's ESPN roster call) -- NHL needs RotoWire, see injuries.py."""
    out = []
    for bucket, key in (("F", "forwards"), ("D", "defensemen"), ("G", "goalies")):
        for p in payload.get(key, []):
            first = (p.get("firstName") or {}).get("default", "")
            last = (p.get("lastName") or {}).get("default", "")
            out.append({
                "player_id": p.get("id"),
                "name": f"{first} {last}".strip(),
                "bucket": bucket,
                "position_code": p.get("positionCode"),
            })
    return out


def get_team_roster(team_abbr: str) -> list[dict]:
    abbr = norm_team(team_abbr)
    payload = _get(f"{BASE}/roster/{abbr}/current", cache_key=f"nhl_roster_{abbr}", ttl_sec=1800)
    return parse_roster(payload)


# ---------------- club stats: every skater's AND goalie's season line, one call ----------------
def parse_club_stats(payload: dict) -> dict:
    """-> {"skaters": {player_id: {games, goals, assists, points, shots}},
           "goalies": {player_id: {games, games_started, wins, losses, ot_losses,
                                    goals_against, gaa, shots_against, saves, save_pct,
                                    shutouts}}}"""
    skaters = {}
    for s in payload.get("skaters", []):
        pid = s.get("playerId")
        skaters[pid] = {
            "games": s.get("gamesPlayed", 0),
            "goals": s.get("goals", 0),
            "assists": s.get("assists", 0),
            "points": s.get("points", 0),
            "shots": s.get("shots", 0),
        }
    goalies = {}
    for g in payload.get("goalies", []):
        pid = g.get("playerId")
        goalies[pid] = {
            "games": g.get("gamesPlayed", 0),
            "games_started": g.get("gamesStarted", 0),
            "wins": g.get("wins", 0),
            "losses": g.get("losses", 0),
            "ot_losses": g.get("overtimeLosses", 0),
            "goals_against": g.get("goalsAgainst", 0),
            "gaa": g.get("goalsAgainstAverage"),
            "shots_against": g.get("shotsAgainst", 0),
            "saves": g.get("saves", 0),
            "save_pct": g.get("savePercentage"),
            "shutouts": g.get("shutouts", 0),
        }
    return {"skaters": skaters, "goalies": goalies}


def get_club_stats(team_abbr: str, season: int) -> dict:
    abbr = norm_team(team_abbr)
    payload = _get(f"{BASE}/club-stats/{abbr}/{season}/2",
                   cache_key=f"nhl_clubstats_{abbr}_{season}", ttl_sec=3600)
    return parse_club_stats(payload)


# ---------------- power play points (not on club-stats; per-player landing page) ----------------
def get_power_play_points(player_id) -> int | None:
    """featuredStats naturally reflects the most recently-played season (verified live: with
    the 2026-27 season not yet started, this already returns 2025-26 totals with no season
    param needed) -- same "falls back to the last completed season" behavior every other
    sport's own season-default handles explicitly; here it's the API's own doing."""
    payload = _get(f"{BASE}/player/{player_id}/landing",
                   cache_key=f"nhl_landing_{player_id}", ttl_sec=3600)
    sub = (((payload.get("featuredStats") or {}).get("regularSeason") or {}).get("subSeason") or {})
    return sub.get("powerPlayPoints")


# ---------------- team season schedule (feeds Blocked Shots' and Goal Method's recent-games sample) ----------------
def parse_team_schedule(payload: dict) -> list[dict]:
    """-> [{game_id, completed}] for REGULAR SEASON games only (gameType==2 -- the raw
    payload also includes preseason, filtered out here since a preseason boxscore's per-game
    stats aren't a real signal for season-rate props)."""
    out = []
    for g in payload.get("games", []):
        if g.get("gameType") != 2:
            continue
        out.append({"game_id": g.get("id"), "completed": g.get("gameState") in ("OFF", "FINAL")})
    return out


def get_team_schedule(team_abbr: str, season: int) -> list[dict]:
    abbr = norm_team(team_abbr)
    payload = _get(f"{BASE}/club-schedule-season/{abbr}/{season}",
                   cache_key=f"nhl_teamsched_{abbr}_{season}", ttl_sec=3600)
    return parse_team_schedule(payload)


# ---------------- per-game boxscore: blocked shots (the one prop with no season aggregate) ----------------
def parse_boxscore_blocked_shots(payload: dict) -> dict[int, int]:
    """-> {player_id: blocked_shots} across BOTH teams in this one game."""
    out = {}
    stats = payload.get("playerByGameStats", {})
    for side in ("awayTeam", "homeTeam"):
        for group in ("forwards", "defense"):
            for p in (stats.get(side) or {}).get(group, []):
                pid = p.get("playerId")
                if pid is not None:
                    out[pid] = p.get("blockedShots", 0)
    return out


def get_boxscore_blocked_shots(game_id) -> dict[int, int]:
    # 21-day TTL -- a completed game's boxscore is immutable, same reasoning soccer's
    # get_match_corners uses a long cache for historical games.
    payload = _get(f"{BASE}/gamecenter/{game_id}/boxscore",
                   cache_key=f"nhl_boxscore_{game_id}", ttl_sec=1_814_400)
    return parse_boxscore_blocked_shots(payload)


# ---------------- per-game play-by-play: goal shot types (feeds Goal Method) ----------------
def parse_game_goal_shot_types(payload: dict) -> list[str]:
    """-> [shotType, ...] one entry per goal scored in this game, real values as NHL.com's
    own play-by-play reports them (verified live: "wrist"/"slap"/"snap"/"deflected" seen so
    far; open-ended, not a hardcoded enum -- see module docstring)."""
    out = []
    for p in payload.get("plays", []):
        if p.get("typeDescKey") != "goal":
            continue
        shot_type = (p.get("details") or {}).get("shotType")
        if shot_type:
            out.append(shot_type)
    return out


def get_game_goal_shot_types(game_id) -> list[str]:
    payload = _get(f"{BASE}/gamecenter/{game_id}/play-by-play",
                   cache_key=f"nhl_pbp_{game_id}", ttl_sec=1_814_400)
    return parse_game_goal_shot_types(payload)


# ---------------- standings (moneyline's Pythagorean win%) ----------------
def parse_standings(payload: dict) -> dict[str, dict]:
    """-> {team_abbr: {wins, losses, scored, allowed, games_played}}."""
    out = {}
    for e in payload.get("standings", []):
        try:
            abbr = norm_team((e.get("teamAbbrev") or {}).get("default"))
        except ValueError:
            continue
        out[abbr] = {
            "wins": e.get("wins", 0),
            "losses": e.get("losses", 0),
            "scored": e.get("goalFor", 0),
            "allowed": e.get("goalAgainst", 0),
            "games_played": e.get("gamesPlayed", 0),
        }
    return out


def get_standings() -> dict[str, dict]:
    payload = _get(f"{BASE}/standings/now", cache_key="nhl_standings", ttl_sec=1800)
    return parse_standings(payload)


# ---------------- head-to-head ----------------
def parse_head_to_head(payload: dict, opponent_abbr: str, limit: int) -> list[dict]:
    games = []
    for g in payload.get("games", []):
        if g.get("gameType") != 2 or g.get("gameState") not in ("OFF", "FINAL"):
            continue
        try:
            home_abbr = norm_team(g["homeTeam"]["abbrev"])
            away_abbr = norm_team(g["awayTeam"]["abbrev"])
        except (KeyError, ValueError):
            continue
        if opponent_abbr not in (home_abbr, away_abbr):
            continue
        home_score, away_score = g["homeTeam"].get("score"), g["awayTeam"].get("score")
        if home_score is None or away_score is None:
            continue
        winner = "home" if home_score > away_score else ("away" if away_score > home_score else "tie")
        games.append({"date": g.get("gameDate"), "home": home_abbr, "away": away_abbr,
                      "home_score": home_score, "away_score": away_score, "winner": winner})
    games.sort(key=lambda r: r["date"], reverse=True)
    return games[:limit]


def get_head_to_head(team_a: str, team_b: str, limit: int = 5, lookback_years: int = 6) -> list[dict]:
    """Same real, verified constraint as NFL's own head-to-head: not "fetch until `limit` is
    found no matter how far back" -- capped at `lookback_years`, a genuinely infrequent pair
    correctly returns fewer than `limit` rather than reaching arbitrarily far into history."""
    try:
        team_a_abbr, team_b_abbr = norm_team(team_a), norm_team(team_b)
    except ValueError:
        return []
    found: list[dict] = []
    start_year = _current_season_start_year()
    for season in range(start_year, start_year - lookback_years - 1, -1):
        season_key = int(f"{season}{season + 1}")
        payload = _get(f"{BASE}/club-schedule-season/{team_a_abbr}/{season_key}",
                       cache_key=f"nhl_teamsched_{team_a_abbr}_{season_key}", ttl_sec=21600)
        found.extend(parse_head_to_head(payload, team_b_abbr, limit))
        if len(found) >= limit:
            break
    found.sort(key=lambda r: r["date"], reverse=True)
    return found[:limit]


def _current_season_start_year() -> int:
    """NHL.com's season keys are the start year of the season (e.g. 20252026 for the season
    that started in 2025) -- a season starts in October, so before October this calendar
    year's own season hasn't started yet and the RELEVANT season is still last year's."""
    from datetime import date
    today = date.today()
    return today.year if today.month >= 10 else today.year - 1
