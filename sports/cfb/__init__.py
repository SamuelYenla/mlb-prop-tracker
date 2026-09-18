"""CFB (college football) sport module -- same interface as sports.mlb / sports.nfl:
PROP_LABEL, add_args(parser), finalize_args(args), evaluate(args),
build_report(args, out, blocked), print_report(...).
"""
from __future__ import annotations

import os
from datetime import date

from .checklist import PROP_LABEL, build_report, evaluate, print_report  # noqa: F401
from .teams import FULL_NAMES, norm_team

NAME = "CFB"


def add_args(ap):
    ap.add_argument("--props", nargs="+", default=["pass_yds", "rush_yds", "rec_yds"],
                    choices=list(PROP_LABEL.keys()))
    ap.add_argument("--season", type=int, default=int(os.environ.get("CFB_SEASON", "2025")),
                    help="defaults to 2025 (the last completed season) until 2026 games accumulate")


def finalize_args(args):
    if not args.date:
        args.date = date.today().isoformat()
    args.teams = [norm_team(t) for t in (args.teams or [])]
    if args.offline:
        raise SystemExit("CFB offline fixtures aren't built yet -- offline mode is MLB-only for now.")
    if args.form:
        print("[warn] --form has no effect yet for CFB: recent-form isn't wired to real game logs (see sports/cfb/core.py).")
    if args.simulate:
        print("[warn] --simulate has no effect yet for CFB: only Soccer's match-level props are wired to "
              "common/simulate.py so far (see sports/soccer/checklist.py).")
