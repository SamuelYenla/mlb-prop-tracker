#!/usr/bin/env python3
"""
First-run setup check. Hits each live data source once and reports OK / FAIL with the reason.
Run this before your first real `run_checklist.py` -- it tells you which parse_* function (if any)
needs a tweak, and confirms your Odds API key and remaining quota.

    python check_setup.py --sport mlb
"""
import argparse
import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent / ".env")
except Exception:
    pass

import requests  # noqa: E402

from common import weather as common_weather  # noqa: E402

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--sport", choices=["mlb", "nfl", "cfb", "nhl", "soccer", "tennis"], default="mlb")
ap.add_argument("--league", default="epl", help="soccer only -- one of the 25 Soccer HUB leagues (default: epl)")
args = ap.parse_args()

results = []


def check(name, fn):
    try:
        out = fn()
        results.append((name, "OK", out))
    except Exception as e:
        results.append((name, "FAIL", f"{type(e).__name__}: {e}"))


def _odds_check(base, sport_key, label):
    def _check():
        key = os.environ.get("ODDS_API_KEY")
        if not key:
            raise RuntimeError("ODDS_API_KEY missing from .env")
        r = requests.get(f"{base}/sports/{sport_key}/events", params={"apiKey": key}, timeout=30)
        r.raise_for_status()
        n = len(r.json())
        used, left = r.headers.get("x-requests-used"), r.headers.get("x-requests-remaining")
        return f"{n} upcoming {label} events | quota used {used}, remaining {left}"
    return _check


today = date.today().isoformat()

if args.sport == "mlb":
    from sports.mlb import injuries, mlb_api, odds, statcast
    from sports.mlb import teams as mlb_teams

    season = int(os.environ.get("MLB_SEASON", date.today().year))
    check("MLB API: schedule", lambda: f"{len(mlb_api.get_schedule(today))} games on {today}")
    check("MLB API: team ids", lambda: f"{len(mlb_api.get_team_ids())} teams")
    check("MLB API: hitting stats", lambda: f"{len(mlb_api.get_hitting_stats(season))} hitter rows")
    check("MLB API: pitching stats", lambda: f"{len(mlb_api.get_pitching_stats(season))} pitcher rows")
    check("FanGraphs: injury report", lambda: f"{len(injuries.get_fangraphs_injuries())} IL entries")
    check("Open-Meteo: weather", lambda: common_weather.get_weather_factor(mlb_teams.venue_for("BOS"), None)[1])
    check("The Odds API: events + quota", _odds_check(odds.BASE, "baseball_mlb", "MLB"))
    check("Baseball Savant: Statcast (Ohtani)", lambda: str(statcast.get_hr_profile(660271, season)))
    check("MLB API: standings (moneyline)", lambda: f"{len(mlb_api.get_standings(season))} teams")
elif args.sport == "nfl":
    from sports.nfl import espn_api, odds

    check("ESPN: schedule", lambda: f"{len(espn_api.get_schedule(today))} games on {today}")
    roster = espn_api.get_team_roster("SEA")
    check("ESPN: roster + injuries (Seahawks)", lambda: f"{len(roster)} players")

    def _stats_check():
        # Use a real player_id pulled from the roster call above -- never a memorized/guessed
        # ESPN athlete id (that's exactly the fabrication hard rule 2 exists to prevent).
        sample = next((p for p in roster if p.get("player_id")), None)
        if not sample:
            raise RuntimeError("no player_id available from roster to sample stats for")
        season = int(os.environ.get("NFL_SEASON", "2025"))
        row = espn_api.get_athlete_season_stats(sample["player_id"], season)
        return f"{sample['name']} ({sample['player_id']}) season {season}: {row}"

    check("ESPN: season stats (sampled from roster)", _stats_check)
    check("ESPN: standings (moneyline)", lambda: f"{len(espn_api.get_standings())} teams")
    check("The Odds API: events + quota", _odds_check(odds.BASE, odds.SPORT, "NFL"))

    def _nflverse_check():
        from sports.nfl import nflverse
        season = int(os.environ.get("NFL_SEASON", "2025"))
        ctx = nflverse.get_epa_context(season)
        if not ctx["league_avg"]:
            return f"season {season} play-by-play not published yet (expected pre-Week-1) -- opponent_vuln/recent_form fall back to neutral"
        return f"season {season}: league avg EPA {ctx['league_avg']}, {len(ctx['defense'])} defenses, {len(ctx['player_weekly'])} players with weekly EPA"

    check("nflverse: play-by-play EPA (opponent-vuln/recent-form)", _nflverse_check)
    print("[note] NFL has only one confirmed injury source (ESPN) and no weather integration "
          "-- see CLAUDE.md's NFL limitations section.")

elif args.sport == "cfb":
    from sports.cfb import espn_api, injuries, odds

    check("ESPN: schedule", lambda: f"{len(espn_api.get_schedule(today))} games on {today}")
    roster = espn_api.get_team_roster("ALA")
    check("ESPN: roster (Alabama)", lambda: f"{len(roster)} players")

    def _gp_check():
        season = int(os.environ.get("CFB_SEASON", "2025"))
        gp = espn_api.games_played_so_far("ALA", season)
        return f"{gp} completed games in {season}"

    check("ESPN: team schedule / games played", _gp_check)

    def _stats_check():
        # Same anti-fabrication pattern as the NFL branch: sample a real player_id from the
        # roster call above, never a memorized/guessed ESPN athlete id. Prefer a skill
        # position -- CFB rosters list punters/O-linemen first alphabetically-ish, and those
        # positions have no passing/rushing/receiving stat rows at all (a real 404, not a bug).
        sample = next((p for p in roster if p.get("position") in ("QB", "RB", "WR", "TE")), None)
        sample = sample or next((p for p in roster if p.get("player_id")), None)
        if not sample:
            raise RuntimeError("no player_id available from roster to sample stats for")
        season = int(os.environ.get("CFB_SEASON", "2025"))
        row = espn_api.get_athlete_season_stats(sample["player_id"], season)
        return f"{sample['name']} ({sample['player_id']}) season {season}: {row}"

    check("ESPN: season stats (sampled from roster)", _stats_check)
    check("ESPN: standings (moneyline)", lambda: f"{len(espn_api.get_standings())} teams")
    check("RotoWire: CFB injury feed", lambda: f"{len(injuries.parse_rotowire_injuries(injuries.get_rotowire_injuries_html()))} blocked entries")
    check("The Odds API: events + quota", _odds_check(odds.BASE, odds.SPORT, "NCAAF"))
    print("[note] CFB has only one confirmed injury source (RotoWire, not ESPN -- ESPN has no "
          "usable CFB injury data), no weather integration, and provisional/uncalibrated tier "
          "cutoffs -- see CLAUDE.md's CFB limitations section.")

elif args.sport == "nhl":
    from sports.nhl import injuries, nhl_api, odds

    season = int(os.environ.get("NHL_SEASON", "2025"))
    season_key = season * 10000 + (season + 1)

    check("NHL.com: schedule", lambda: f"{len(nhl_api.get_schedule(today))} games on {today}")
    roster = nhl_api.get_team_roster("TOR")
    check("NHL.com: roster (Maple Leafs)", lambda: f"{len(roster)} players")

    club_stats = nhl_api.get_club_stats("TOR", season_key)

    def _skater_check():
        skater = next((p for p in roster if p["bucket"] in ("F", "D") and p["player_id"] in club_stats["skaters"]), None)
        if not skater:
            raise RuntimeError("no skater with a club-stats row found on this roster")
        return f"{skater['name']} ({skater['player_id']}) season {season}-{season+1}: {club_stats['skaters'][skater['player_id']]}"

    check("NHL.com: club-stats (skaters)", _skater_check)

    def _goalie_check():
        goalie = next((p for p in roster if p["bucket"] == "G" and p["player_id"] in club_stats["goalies"]), None)
        if not goalie:
            raise RuntimeError("no goalie with a club-stats row found on this roster")
        return f"{goalie['name']} ({goalie['player_id']}) season {season}-{season+1}: {club_stats['goalies'][goalie['player_id']]}"

    check("NHL.com: club-stats (goalies)", _goalie_check)

    def _pp_points_check():
        skater = next((p for p in roster if p["bucket"] in ("F", "D") and p["player_id"] in club_stats["skaters"]), None)
        if not skater:
            raise RuntimeError("no skater available to sample power-play points for")
        pp = nhl_api.get_power_play_points(skater["player_id"])
        return f"{skater['name']} ({skater['player_id']}) power play points: {pp}"

    check("NHL.com: player landing (power play points)", _pp_points_check)
    check("NHL.com: standings (moneyline)", lambda: f"{len(nhl_api.get_standings())} teams")
    check("RotoWire: NHL injury feed", lambda: f"{len(injuries.parse_rotowire_injuries(injuries.get_rotowire_injuries_html()))} blocked entries")
    check("The Odds API: events + quota", _odds_check(odds.BASE, odds.SPORT, "NHL"))
    print("[note] NHL uses NHL.com's own official API instead of ESPN (a deliberate choice, "
          "see sports/nhl/nhl_api.py) -- has only one confirmed injury source (RotoWire, "
          "free-text, CFB-tier precision), no weather integration, provisional/uncalibrated "
          "tier cutoffs (2026-27 season hasn't started as of this build), an UNVERIFIED "
          "goalscorer devig assumption, and UNVERIFIED Odds-API player-name matching -- see "
          "CLAUDE.md's NHL limitations section.")

elif args.sport == "tennis":
    from sports.tennis import elo
    from sports.tennis import odds as tennis_odds

    def _active_check():
        tours = tennis_odds.get_active_tournaments()
        return f"{len(tours)} active tournament(s): {', '.join(t['key'] for t in tours) or 'none right now'}"

    check("The Odds API: active tournaments (schedule source)", _active_check)

    def _events_check():
        tours = tennis_odds.get_active_tournaments()
        if not tours:
            return "no active tournament to sample events from right now"
        events = tennis_odds.get_events(tours[0]["key"])
        return f"{len(events)} events in {tours[0]['key']}"

    check("The Odds API: events for first active tournament", _events_check)

    def _elo_check():
        atp, wta = elo.load_ratings("atp"), elo.load_ratings("wta")
        return f"ATP {len(atp['players_by_id'])} players, WTA {len(wta['players_by_id'])} players (built {atp['built_at']})"

    check("Cached Elo ratings (run `python -m sports.tennis.elo build` if this fails)", _elo_check)
    print("[note] Tennis requires ODDS_API_KEY unconditionally (it's the schedule source, not "
          "just --odds edge), has no injury gate at all, and covers match-level props only "
          "(Match Winner, Total Games) -- see CLAUDE.md's Tennis section.")

else:  # soccer
    from sports.soccer import espn_api, injuries, odds
    from sports.soccer.leagues import LEAGUES, odds_sport_key
    from sports.soccer.teams import TEAMS, ensure_teams_loaded, espn_id

    league = args.league
    if league not in LEAGUES:
        print(f"Unknown league {league!r} -- choices: {', '.join(LEAGUES.keys())}")
        sys.exit(2)

    check("ESPN: schedule", lambda: f"{len(espn_api.get_schedule(today, league))} games on {today} ({league})")
    # DYNAMIC_LEAGUES (efl_cup, coppa_italia, copa_libertadores, copa_sudamericana,
    # europa_league) have no hardcoded TEAMS entry -- this populates it live, same as
    # norm_team() already does for every other soccer entry point.
    ensure_teams_loaded(league)
    sample_abbr = next(iter(TEAMS[league]))
    roster = espn_api.get_team_roster(espn_id(sample_abbr, league), league)
    check(f"ESPN: roster ({sample_abbr})", lambda: f"{len(roster)} players")

    def _stats_check():
        # Same anti-fabrication pattern as NFL/CFB: sample a real player_id from the roster
        # call above, never a memorized/guessed ESPN athlete id.
        sample = next((p for p in roster if p.get("player_id")), None)
        if not sample:
            raise RuntimeError("no player_id available from roster to sample stats for")
        season = int(os.environ.get("SOCCER_SEASON", "2025"))
        row = espn_api.get_athlete_season_stats(sample["player_id"], season)
        return f"{sample['name']} ({sample['player_id']}) season {season}: {row}"

    check("ESPN: season stats (sampled from roster)", _stats_check)
    check("ESPN: standings (goal-expectancy model)", lambda: f"{len(espn_api.get_standings(league))} teams")
    check("RotoWire: soccer injury feed", lambda: f"{len(injuries.parse_rotowire_injuries(injuries.get_rotowire_injuries_html()))} blocked entries across ALL leagues the feed covers (not just {league})")

    sk = odds_sport_key(league)
    if sk:
        check("The Odds API: events + quota", _odds_check(odds.BASE, sk, LEAGUES[league]["label"]))
    else:
        results.append(("The Odds API: events + quota", "SKIP", f"{LEAGUES[league]['label']} has no Odds API coverage -- documented gap, not a bug"))
    print(f"[note] Soccer ({LEAGUES[league]['label']}) has only one confirmed injury source (RotoWire), "
          f"no weather integration, provisional tier cutoffs, and a goal-expectancy model with no "
          f"home-field-advantage split or Dixon-Coles correction -- see CLAUDE.md's Soccer HUB section.")

print()
for name, status, detail in results:
    print(f"[{status:>4}] {name}: {detail}")
fails = [r for r in results if r[1] == "FAIL"]
skips = [r for r in results if r[1] == "SKIP"]
oks = len(results) - len(fails) - len(skips)
print(f"\n{oks}/{len(results)} sources OK" + (f" ({len(skips)} skipped -- documented gap)" if skips else ""))
if fails:
    print("Raw responses (where fetched) are cached under .cache/ for inspection.")
sys.exit(1 if fails else 0)
