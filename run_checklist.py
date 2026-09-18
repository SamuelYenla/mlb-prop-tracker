#!/usr/bin/env python3
"""
Unified game-day prop runner -- multi-sport dispatcher.

    python run_checklist.py --sport mlb --date 2026-09-01 --teams NYY LAD PHI --props hits hrr rbi hr k
    python run_checklist.py --sport mlb --date 2026-09-01 --teams NYY --props hits hrr --odds --statcast --form
    python run_checklist.py --sport mlb --offline --props hits hrr hr laser moonshot k      # fixture smoke test

`--sport` selects which sport package under sports/ handles the run (default: mlb). Each
sport module contributes its own flags (e.g. MLB's --props choices and --statcast) via
add_args(), and its own evaluate()/build_report()/print_report() do the actual work --
this file only parses args and dispatches.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except Exception:
    pass

from sports import cfb as cfb_sport  # noqa: E402
from sports import mlb as mlb_sport  # noqa: E402
from sports import nfl as nfl_sport  # noqa: E402
from sports import nhl as nhl_sport  # noqa: E402
from sports import soccer as soccer_sport  # noqa: E402
from sports import tennis as tennis_sport  # noqa: E402

SPORTS = {"mlb": mlb_sport, "nfl": nfl_sport, "cfb": cfb_sport, "soccer": soccer_sport,
          "nhl": nhl_sport, "tennis": tennis_sport}


def parse_args(argv=None):
    if argv is None:
        argv = sys.argv[1:]

    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--sport", choices=list(SPORTS.keys()), default="mlb")
    pre_ns, _ = pre.parse_known_args(argv)
    sport = SPORTS[pre_ns.sport]

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sport", choices=list(SPORTS.keys()), default="mlb", help="which sport package to run")
    ap.add_argument("--date", help="YYYY-MM-DD (default: today)")
    ap.add_argument("--teams", nargs="*", help="canonical team codes; default = all teams playing")
    ap.add_argument("--odds", action="store_true", help="pull posted lines from The Odds API and compute edge")
    ap.add_argument("--form", action="store_true", help="pull game logs for recent-form factor")
    ap.add_argument("--offline", action="store_true", help="use tests/fixtures instead of live APIs")
    ap.add_argument("--json", help="also write full results to this path")
    ap.add_argument("--min-score", type=int, default=1,
                    help="only print legs with Total Score >= this (1 = all Consider+; use 2-3 for parlay legs; 4 = Strong Play only)")
    ap.add_argument("--parlay-math", action="store_true",
                    help="print the joint model probability of ALL printed legs and the fair odds -- compare to the book before parlaying")
    ap.add_argument("--simulate", action="store_true",
                    help="run a Monte Carlo simulation batch (see common/simulate.py) alongside the closed-form model and "
                         "attach a plain-English narrative to each pick; currently wired for Soccer's match-level props only "
                         "-- other sports print a one-time [warn] and ignore it (see each sport's finalize_args)")
    ap.add_argument("--sim-trials", type=int, default=10_000,
                    help="trial count for --simulate (default 10,000, matching the project's own convergence check in "
                         "tests/common/test_simulate.py -- lower it for a faster/noisier dev run)")
    sport.add_args(ap)

    args = ap.parse_args(argv)
    args.sport_module = sport
    sport.finalize_args(args)
    return args


def main():
    args = parse_args()
    sport = args.sport_module

    game_headers, out, blocked = sport.evaluate(args)
    if not game_headers:
        print("No games found for that date/teams.")
        return

    report = sport.build_report(args, out, blocked)
    sport.print_report(game_headers, report, args)

    if args.json:
        Path(args.json).write_text(json.dumps({"picks": out, "blocked": blocked}, indent=2, default=str))
        print(f"\n[wrote {args.json}]")


if __name__ == "__main__":
    main()
