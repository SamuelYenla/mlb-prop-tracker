"""MLB sport module -- the interface run_checklist.py / webapp.py / check_setup.py dispatch to.

Every sport module exposes this same shape: PROP_LABEL, add_args(parser),
finalize_args(args), evaluate(args), build_report(args, out, blocked), print_report(...).
"""
from __future__ import annotations

import os
from datetime import date

from .checklist import PROP_LABEL, build_report, evaluate, print_report  # noqa: F401
from .teams import FULL_NAMES, norm_team

NAME = "MLB"


def add_args(ap):
    """Register this sport's own CLI flags onto the shared argparse parser."""
    ap.add_argument("--props", nargs="+", default=["hits", "hrr", "hr"],
                    choices=list(PROP_LABEL.keys()))
    ap.add_argument("--season", type=int, default=int(os.environ.get("MLB_SEASON", "2026")))
    ap.add_argument("--statcast", action="store_true", help="pull Statcast HR profiles (needed for laser/moonshot)")


def finalize_args(args):
    """Post-parse defaults/normalization specific to this sport."""
    if not args.date and not args.offline:
        args.date = date.today().isoformat()
    args.teams = [norm_team(t) for t in (args.teams or [])]
    if any(p in args.props for p in ("laser", "moonshot")) and not args.statcast:
        print("[warn] laser/moonshot requested without --statcast: those categories will be empty (never fabricated).")
    if args.simulate:
        print("[warn] --simulate has no effect yet for MLB: only Soccer's match-level props are wired to "
              "common/simulate.py so far (see sports/soccer/checklist.py).")
