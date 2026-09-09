"""Soccer sport module -- same interface as sports.mlb / sports.nfl / sports.cfb:
PROP_LABEL, add_args(parser), finalize_args(args), evaluate(args),
build_report(args, out, blocked), print_report(...).

One real divergence from every other sport: a `--league` flag. Soccer's ESPN/Odds API
coverage is per-league (see sports/soccer/leagues.py's 14-entry LEAGUES registry), and team
abbreviations are NOT globally unique across leagues (75 real collisions found live, e.g.
"MON" is a different actual club in Ligue 1 vs Serie A) -- so `--teams` must be resolved
through the league-aware `norm_team(value, league)` AFTER `--league` is known, not before.
"""
from __future__ import annotations

import os
from datetime import date

from .checklist import PROP_LABEL, build_report, evaluate, print_report  # noqa: F401
from .leagues import LEAGUES
from .teams import norm_team

NAME = "Soccer"


def add_args(ap):
    ap.add_argument("--league", default="epl", choices=list(LEAGUES.keys()),
                    help="one of the 14 Soccer HUB leagues (default: epl)")
    ap.add_argument("--props", nargs="+", default=["goals", "assists", "match_result", "btts"],
                    choices=list(PROP_LABEL.keys()))
    ap.add_argument("--season", type=int, default=int(os.environ.get("SOCCER_SEASON", "2025")),
                    help="defaults to 2025 (the 2025-26 season, labeled by its start year)")


def finalize_args(args):
    if not args.date:
        args.date = date.today().isoformat()
    args.teams = [norm_team(t, args.league) for t in (args.teams or [])]
    if args.offline:
        raise SystemExit("Soccer has no offline fixtures yet -- offline mode is MLB-only for now.")
    if args.form:
        print("[warn] --form has no effect yet for Soccer: recent-form isn't wired to real "
              "game logs (see sports/soccer/core.py's recent_form_factor stub).")
