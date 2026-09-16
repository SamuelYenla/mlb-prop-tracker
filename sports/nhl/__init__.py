"""NHL sport module -- same interface as sports.mlb / sports.nfl / sports.cfb / sports.soccer:
PROP_LABEL, add_args(parser), finalize_args(args), evaluate(args), build_report(args, out,
blocked), print_report(...).

Real divergence from every other sport: NHL does NOT use ESPN. See sports/nhl/nhl_api.py's
module docstring for why (NHL.com's own api-web.nhle.com is cleaner and cheaper for this
project's needs, verified live) -- a deliberate choice, not an oversight.
"""
from __future__ import annotations

import os
from datetime import date

from .checklist import PROP_LABEL, build_report, evaluate, print_report  # noqa: F401
from .teams import FULL_NAMES, norm_team  # noqa: F401

NAME = "NHL"


def add_args(ap):
    ap.add_argument("--props", nargs="+", default=["goals", "assists", "points"],
                    choices=list(PROP_LABEL.keys()))
    ap.add_argument("--season", type=int, default=int(os.environ.get("NHL_SEASON", "2025")),
                    help="defaults to 2025 (the 2025-26 season, labeled by its start year) "
                         "until 2026-27 games accumulate")


def finalize_args(args):
    if not args.date:
        args.date = date.today().isoformat()
    args.teams = [norm_team(t) for t in (args.teams or [])]
    if args.offline:
        raise SystemExit("NHL offline fixtures aren't built yet -- offline mode is MLB-only for now.")
    if args.form:
        print("[warn] --form has no effect yet for NHL: matchup/recent-form factors are stubbed "
              "neutral until a real opponent-defense/game-log data source is identified (see CLAUDE.md).")
    if args.simulate:
        print("[warn] --simulate has no effect yet for NHL: only Soccer's match-level props are wired to "
              "common/simulate.py so far.")
