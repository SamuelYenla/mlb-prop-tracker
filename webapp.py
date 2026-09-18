#!/usr/bin/env python3
"""
Local web UI for the prop checklist.

    python webapp.py
    open http://127.0.0.1:5050

Wraps run_checklist.parse_args / evaluate / build_report -- the same pipeline the CLI
uses -- so the web UI and `python run_checklist.py` can never drift apart.
"""
from __future__ import annotations

import os
from datetime import date, timedelta
from pathlib import Path

from flask import Flask, render_template, request

import run_checklist
from sports.cfb import teams as cfb_teams
from sports.cfb.checklist import PROP_LABEL as CFB_PROP_LABEL
from sports.mlb import teams as mlb_teams
from sports.mlb.checklist import PROP_LABEL as MLB_PROP_LABEL
from sports.nfl import teams as nfl_teams
from sports.nfl.checklist import PROP_LABEL as NFL_PROP_LABEL
from sports.nhl import teams as nhl_teams
from sports.nhl.checklist import PROP_LABEL as NHL_PROP_LABEL
from sports.soccer import teams as soccer_teams
from sports.soccer.checklist import PROP_LABEL as SOCCER_PROP_LABEL
from sports.soccer.leagues import LEAGUES
from sports.tennis.checklist import PROP_LABEL as TENNIS_PROP_LABEL

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent / ".env")
except Exception:
    pass

app = Flask(__name__)


def mlb_logo_map():
    """{abbr: logo url}. Best-effort -- falls back to {} so a network hiccup or --offline
    run degrades to text/initials instead of crashing."""
    try:
        from sports.mlb import mlb_api
        return {abbr: f"https://www.mlbstatic.com/team-logos/{tid}.svg"
                for abbr, tid in mlb_api.get_team_ids().items()}
    except Exception:
        return {}


def nfl_logo_map():
    # ESPN's team-logo CDN keys off the abbreviation directly -- no numeric id needed.
    return {abbr: f"https://a.espncdn.com/i/teamlogos/nfl/500/{abbr.lower()}.png"
            for abbr in nfl_teams.FULL_NAMES}


def cfb_logo_map():
    # Unlike NFL's, ESPN's CFB team-logo CDN is keyed by numeric team id, not abbreviation
    # (confirmed live via Alabama's `logos` field, id 333 -> .../ncaa/500/333.png) -- same
    # numeric-id pattern as MLB's logo map, not NFL's abbreviation-based one.
    return {abbr: f"https://a.espncdn.com/i/teamlogos/ncaa/500/{tid}.png"
            for abbr, tid in cfb_teams.ESPN_TEAM_ID.items()}


def nhl_logo_map():
    # NHL.com's own API embeds real logo URLs directly in every schedule/standings response
    # (confirmed live: Toronto -> assets.nhle.com/logos/nhl/svg/TOR_light.svg, Dallas ->
    # .../DAL_light.svg) -- a plain string format off the abbreviation, no per-team lookup
    # table or extra network call needed, unlike every other sport's numeric-id-keyed CDN.
    return {abbr: f"https://assets.nhle.com/logos/nhl/svg/{abbr}_light.svg"
            for abbr in nhl_teams.FULL_NAMES}


def soccer_logo_map(league: str) -> dict:
    """{abbr: logo url}, scoped to ONE league -- team abbreviations collide a lot across the
    14-league Soccer HUB (75 real collisions found live, e.g. "MON" is a different actual
    club in Ligue 1 vs Serie A), so unlike every other sport's global abbr-keyed map, this
    one MUST be re-built per selected league or it will show the wrong crest for teams whose
    abbreviation happens to repeat in another league. Same numeric-id CDN pattern as MLB/CFB
    (confirmed live: AFC Bournemouth id 349 -> a.espncdn.com/i/teamlogos/soccer/500/349.png),
    not NFL's abbreviation-keyed one.
    """
    try:
        return {abbr: f"https://a.espncdn.com/i/teamlogos/soccer/500/{info['id']}.png"
                for abbr, info in soccer_teams.TEAMS.get(league, {}).items()}
    except Exception:
        return {}


def todays_games(sport: str, date_str: str, league: str | None = None) -> list[dict] | None:
    """Real, live schedule for the BUILD stage's matchup cards AND the header's game count --
    reuses each sport's own already-existing get_schedule (no new data source; every sport's
    get_schedule already returns the same {home, away, venue, time_utc, ...} shape, confirmed
    live). Returns None (not []) on any fetch failure so the template can show "unavailable"
    instead of a false "0 games" -- the same distinction sport.evaluate() already makes."""
    try:
        if sport == "mlb":
            from sports.mlb import mlb_api
            return mlb_api.get_schedule(date_str)
        if sport == "nfl":
            from sports.nfl import espn_api
            return espn_api.get_schedule(date_str)
        if sport == "cfb":
            from sports.cfb import espn_api
            return espn_api.get_schedule(date_str)
        if sport == "soccer":
            from sports.soccer import espn_api
            return espn_api.get_schedule(date_str, league or SPORTS["soccer"]["league_default"])
        if sport == "nhl":
            from sports.nhl import nhl_api
            return nhl_api.get_schedule(date_str)
        if sport == "tennis":
            # Tennis has no per-date schedule pull (see sports/tennis/checklist.py's module
            # docstring: The Odds API's currently-active tournaments/events ARE the schedule,
            # not date-filterable the way every other sport's schedule is) -- date_str is
            # ignored here on purpose, not a bug. Reuses the exact same free (unbilled)
            # discovery calls Bundle itself makes, just ahead of a real run for the BUILD
            # stage's preview cards.
            from sports.tennis import odds as tennis_odds
            games = []
            for t in tennis_odds.get_active_tournaments():
                for ev in tennis_odds.get_events(t["key"]):
                    games.append({"home": ev["player_b"], "away": ev["player_a"],
                                  "venue": t["title"], "time_utc": ev.get("commence")})
            return games
    except Exception:
        return None
    return None


def date_options(days_ahead: int = 13) -> list[tuple[str, str]]:
    """-> [(iso_date, label), ...] for a plain dropdown of selectable dates -- today plus
    the next `days_ahead` days. Real calendar dates only (no fabricated/past options);
    "present or future date" per the user's own request, so no dates before today."""
    today = date.today()
    out = []
    for i in range(days_ahead + 1):
        d = today + timedelta(days=i)
        if i == 0:
            label = f"Today — {d.strftime('%a, %b %-d')}"
        elif i == 1:
            label = f"Tomorrow — {d.strftime('%a, %b %-d')}"
        else:
            label = d.strftime("%a, %b %-d")
        out.append((d.isoformat(), label))
    return out


# Populate the 5 open-field cup/continental leagues (efl_cup, coppa_italia,
# copa_libertadores, copa_sudamericana, europa_league) before SPORTS["soccer"]["team_choices"]
# is built below -- that dict comprehension runs once, now, at import time, so it would
# otherwise permanently miss these leagues' rosters for the life of this process (they start
# empty in TEAMS; the run_checklist.py/check_setup.py CLI path refetches lazily per
# invocation instead, so this call is webapp-specific -- see teams.py's
# ensure_all_dynamic_teams_loaded docstring). Restart the server to refresh their rosters.
soccer_teams.ensure_all_dynamic_teams_loaded()

SPORTS = {
    "mlb": {
        "label": "MLB",
        "team_choices": sorted(mlb_teams.FULL_NAMES.items(), key=lambda kv: kv[1]),
        "prop_choices": list(MLB_PROP_LABEL.items()),
        "default_props": ["hits", "hrr", "hr"],
        "season_default": int(os.environ.get("MLB_SEASON", "2026")),
        "supports_statcast": True,
        "supports_offline": True,
        "supports_simulate": False,
        "logo_map": mlb_logo_map,
    },
    "nfl": {
        "label": "NFL",
        "team_choices": sorted(nfl_teams.FULL_NAMES.items(), key=lambda kv: kv[1]),
        "prop_choices": list(NFL_PROP_LABEL.items()),
        "default_props": ["pass_yds", "rush_yds", "rec_yds"],
        "season_default": int(os.environ.get("NFL_SEASON", "2025")),
        "supports_statcast": False,
        "supports_offline": False,
        "supports_simulate": False,
        "logo_map": nfl_logo_map,
    },
    "cfb": {
        "label": "CFB",
        "team_choices": sorted(cfb_teams.FULL_NAMES.items(), key=lambda kv: kv[1]),
        "prop_choices": list(CFB_PROP_LABEL.items()),
        "default_props": ["pass_yds", "rush_yds", "rec_yds"],
        "season_default": int(os.environ.get("CFB_SEASON", "2025")),
        "supports_statcast": False,
        "supports_offline": False,
        "supports_simulate": False,
        "logo_map": cfb_logo_map,
    },
    "nhl": {
        "label": "NHL",
        "team_choices": sorted(nhl_teams.FULL_NAMES.items(), key=lambda kv: kv[1]),
        "prop_choices": list(NHL_PROP_LABEL.items()),
        "default_props": ["goals", "assists", "points"],
        "season_default": int(os.environ.get("NHL_SEASON", "2025")),
        "supports_statcast": False,
        "supports_offline": False,
        "supports_simulate": False,
        "logo_map": nhl_logo_map,
    },
    "soccer": {
        "label": "Soccer",
        # {league_key: [(abbr, display_name), ...]} -- a real shape divergence from every
        # other sport's flat team_choices list, since abbreviations aren't globally unique
        # across 14 leagues (see soccer_logo_map's docstring). templates/index.html renders
        # one team-checkbox group per league and shows only the selected one.
        "team_choices": {lg: sorted(((abbr, info["display"]) for abbr, info in teams.items()),
                                     key=lambda kv: kv[1])
                         for lg, teams in soccer_teams.TEAMS.items()},
        "leagues": [(lg, LEAGUES[lg]["label"]) for lg in LEAGUES],
        "league_default": "epl",
        "prop_choices": list(SOCCER_PROP_LABEL.items()),
        "default_props": ["goals", "assists", "match_result", "btts"],
        "season_default": int(os.environ.get("SOCCER_SEASON", "2025")),
        "supports_statcast": False,
        "supports_offline": False,
        "supports_simulate": True,  # match_result/btts/correct_score wired to common/simulate.py
        "logo_map": soccer_logo_map,
    },
    "tennis": {
        "label": "Tennis",
        # No team roster to check against (individual players, a rotating tournament
        # calendar, not a fixed set of teams) -- an empty flat list renders zero checkboxes
        # in the existing generic non-soccer team-fallback markup, which degrades gracefully
        # (see templates/index.html's "Or pick teams directly" block).
        "team_choices": [],
        "prop_choices": list(TENNIS_PROP_LABEL.items()),
        "default_props": ["ml", "total_games"],
        "season_default": 0,  # no season concept -- see sports/tennis/__init__.py's add_args
        "supports_statcast": False,
        "supports_offline": False,
        "supports_season": False,
        "logo_map": lambda: {},  # no team-logo CDN concept for individual players
    },
}


def form_defaults():
    return {
        "sport": "mlb",
        "date": date.today().isoformat(),
        "league": SPORTS["soccer"]["league_default"],
        "teams": [],
        "props": SPORTS["mlb"]["default_props"],
        "season": SPORTS["mlb"]["season_default"],
        "odds": False,
        "statcast": False,
        "form": False,
        "offline": False,
        "parlay_math": False,
        "simulate": False,
        "min_score": 1,
    }


def read_form(f):
    sport = f.get("sport", "mlb")
    if sport not in SPORTS:
        sport = "mlb"
    return {
        "sport": sport,
        "date": f.get("date", "").strip(),
        "league": f.get("league", SPORTS["soccer"]["league_default"]).strip(),
        "teams": f.getlist("teams"),
        "props": f.getlist("props"),
        "season": f.get("season", "").strip(),
        "odds": f.get("odds") == "on",
        "statcast": f.get("statcast") == "on",
        "form": f.get("form") == "on",
        "offline": f.get("offline") == "on",
        "parlay_math": f.get("parlay_math") == "on",
        "simulate": f.get("simulate") == "on",
        "min_score": f.get("min_score", "1").strip(),
    }


def build_argv(fv):
    if not fv["props"]:
        raise ValueError("Select at least one prop category.")
    cfg = SPORTS[fv["sport"]]
    argv = ["--sport", fv["sport"]]
    if fv["sport"] == "soccer" and fv["league"]:
        argv += ["--league", fv["league"]]
    offline = fv["offline"] and cfg["supports_offline"]
    if fv["date"] and not offline:
        argv += ["--date", fv["date"]]
    if fv["teams"]:
        argv += ["--teams", *fv["teams"]]
    argv += ["--props", *fv["props"]]
    if fv["season"] and cfg.get("supports_season", True):
        argv += ["--season", str(fv["season"])]
    if fv["odds"]:
        argv.append("--odds")
    if fv["statcast"] and cfg["supports_statcast"]:
        argv.append("--statcast")
    if fv["form"]:
        argv.append("--form")
    if offline:
        argv.append("--offline")
    if fv["min_score"]:
        argv += ["--min-score", str(fv["min_score"])]
    if fv["parlay_math"]:
        argv.append("--parlay-math")
    if fv["simulate"] and cfg["supports_simulate"]:
        argv.append("--simulate")
    return argv


@app.route("/", methods=["GET", "POST"])
def index():
    # A bare GET (no query string) is a fresh page load -- same form_defaults() as before.
    # A GET WITH a query string is the BUILD stage's sport/league/date switcher navigating
    # (see templates/index.html's sport-tabs and league-select, now real <a>/auto-submitting
    # <form method="get"> controls instead of pure client-side toggling) -- read_form already
    # works generically against any Werkzeug MultiDict, so request.args reuses it as-is. This
    # is additive: it only changes behavior when a query string is actually present, and it
    # never runs sport.evaluate() -- that still only happens on POST, unchanged.
    initial_fv = read_form(request.args) if request.args else form_defaults()
    context = {"sports": SPORTS, "fv": initial_fv, "result": None, "error": None,
               "warning": None, "games": [], "team_logos": {}, "eligible_count": None}

    if request.method == "POST":
        fv = read_form(request.form)
        context["fv"] = fv
        try:
            argv = build_argv(fv)
            args = run_checklist.parse_args(argv)
            if any(p in args.props for p in ("laser", "moonshot")) and not getattr(args, "statcast", False):
                context["warning"] = ("laser/moonshot requested without Statcast: those categories "
                                       "will be empty (never fabricated).")
            sport = args.sport_module
            game_headers, out, blocked = sport.evaluate(args)
            if not game_headers:
                context["error"] = "No games found for that date/teams."
            else:
                context["games"] = game_headers
                context["result"] = sport.build_report(args, out, blocked)
                logo_map_fn = SPORTS[fv["sport"]]["logo_map"]
                context["team_logos"] = logo_map_fn(args.league) if fv["sport"] == "soccer" else logo_map_fn()
                # Real count of distinct names/teams actually recommended -- derived from
                # evaluate()'s own output, not a separate guess (a "pick" from a team-only
                # prop like moneyline/match_result uses the team name here, same as it does
                # everywhere else this row already appears).
                context["eligible_count"] = len({r.get("player") for rows in out.values()
                                                  for r in rows if r.get("player")})
        except SystemExit as e:
            context["error"] = str(e) if str(e) else "Invalid selection -- check date/teams/props and try again."
        except Exception as e:  # data-source failures (injury gate, missing API key, etc.)
            context["error"] = f"{type(e).__name__}: {e}"

    fv = context["fv"]
    resolved_date = fv["date"] or date.today().isoformat()
    # Real schedule for the BUILD stage's matchup cards -- same get_schedule() every sport
    # already exposes, just fetched before a run instead of only after one. None (not [])
    # on a fetch failure -- see todays_games's own docstring for why that distinction matters.
    schedule = todays_games(fv["sport"], resolved_date, fv.get("league"))
    context["schedule"] = schedule or []

    # {abbr: full display name} for the matchup cards' team labels -- built from the SAME
    # team_choices data already used to render the (now-secondary) team checkboxes, not a
    # new source. Soccer's shape is {league: [(abbr, name), ...]} instead of a flat list.
    cfg = SPORTS[fv["sport"]]
    if fv["sport"] == "soccer":
        team_names = dict(cfg["team_choices"].get(fv.get("league") or cfg["league_default"], []))
    else:
        team_names = dict(cfg["team_choices"])
    context["team_names"] = team_names

    context["today_info"] = {
        "date": resolved_date,
        "games": len(context["games"]) if context["games"] else (len(schedule) if schedule is not None else None),
        "ready": context["result"] is not None,
        "errored": context["error"] is not None,
    }
    # If fv.date isn't one of the dropdown's own options (e.g. an old bookmarked link, or
    # --offline leaving it blank), add it so the <select> always has a matching value to
    # show instead of silently snapping to whatever option happens to be first.
    context["date_options"] = date_options()
    if resolved_date not in {d for d, _ in context["date_options"]}:
        context["date_options"] = [(resolved_date, resolved_date)] + context["date_options"]
    return render_template("index.html", **context)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5050, threaded=True)
