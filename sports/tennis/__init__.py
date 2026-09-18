"""Tennis sport module -- same interface as sports.mlb / sports.nfl / sports.cfb / sports.soccer:
PROP_LABEL, add_args(parser), finalize_args(args), evaluate(args),
build_report(args, out, blocked), print_report(...).

Two real divergences from every other sport (see sports/tennis/checklist.py's module
docstring for the full reasoning): The Odds API is required unconditionally (it's the only
live schedule source, not just the `--odds` edge source), and there's no `--teams` flag --
tennis has no fixed roster to filter against, so `--players` filters by player name instead,
and `--tournament` (optional; a currently-ACTIVE Odds API tennis sport_key, discovered live
via sports/tennis/odds.py's get_active_tournaments -- not a static registry like soccer's
14-league LEAGUES, since tennis has no fixed set of leagues, just a rotating tournament
calendar) narrows to one specific tournament when more than one is running at once.
"""
from __future__ import annotations

import argparse
import os

from .checklist import PROP_LABEL, build_report, evaluate, print_report  # noqa: F401

NAME = "Tennis"


def add_args(ap):
    ap.add_argument("--props", nargs="+", default=["ml", "total_games"], choices=list(PROP_LABEL.keys()))
    ap.add_argument("--players", nargs="*", help="filter to matches involving these player names; default = all active matches")
    ap.add_argument("--tournament", help="a specific active Odds API tennis sport_key (default: every currently active tournament)")
    # --season doesn't mean anything for tennis (no season concept -- a rotating tournament
    # calendar instead), but webapp.py's Advanced panel always posts a `season` field
    # regardless of sport (not sport-scoped in the template, same as every other cross-sport
    # field) -- accepted and ignored here rather than crashing argparse on an unrecognized flag.
    ap.add_argument("--season", type=int, default=0, help=argparse.SUPPRESS)


def finalize_args(args):
    if not os.environ.get("ODDS_API_KEY"):
        raise SystemExit("Tennis requires ODDS_API_KEY (it's the only live schedule source for "
                          "tennis in this build, not just the --odds edge source -- see "
                          "sports/tennis/checklist.py's module docstring).")
    if args.offline:
        raise SystemExit("Tennis has no offline fixtures -- offline mode is MLB-only for now.")
    if args.form:
        print("[warn] --form has no effect for Tennis: there's no recent-form factor here "
              "(the Elo rating itself already reflects recent results).")
    args.teams = None  # tennis has no team abstraction; template/webapp code that checks
    # args.teams generically (e.g. team-checkbox filtering) should see None, not crash on a
    # missing attribute -- args.players is the real per-player filter (see add_args above).
