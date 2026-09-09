"""
NFL injury sourcing -- feeds the shared common.injury_gate.InjuryGate.

UNLIKE MLB, this has only ONE confirmed source: ESPN's roster+injuries endpoint, which
mirrors the NFL's official weekly injury report. common.injury_gate.InjuryGate still
hard-stops if this comes back empty (same "never produce picks blind" guarantee MLB gets),
but there is no second, independent source to cross-check a report that's merely stale
rather than empty. Treat NFL picks with more caution than MLB's until a second source
exists -- see CLAUDE.md.

Block criteria (decided in espn_api.parse_roster, not here): Out / Injured Reserve /
Doubtful / Suspended / PUP, plus anyone not on the active roster (practice squad).
"Questionable"/"Day-To-Day" alone do NOT block -- those players routinely play, and
blocking them would over-filter a legitimate prop rather than protect against one.
"""
from __future__ import annotations

from common.injury_gate import InjuryGate

from . import espn_api
from .teams import norm_team


def _source_rows(roster_rows: list[dict]) -> list[dict]:
    return [{"name": r["name"], "team": team, "reason": r["block_reason"]}
            for team, rows in roster_rows for r in rows if r["blocked"]]


def gate_from_rosters(rosters_by_team: dict[str, list[dict]]) -> InjuryGate:
    """rosters_by_team: {team_abbr: [espn_api.parse_roster() rows]} -- used offline/tests."""
    rows = [(team, rows) for team, rows in rosters_by_team.items()]
    return InjuryGate({"espn": _source_rows(rows)}, norm_team=norm_team)


def build_gate(teams: list[str]) -> tuple[InjuryGate, set[str]]:
    """Returns (gate, unverified_teams). unverified_teams is NOT just diagnostic -- NFL has
    only one injury source, so a team whose roster pull failed has ZERO injury coverage.
    Unlike MLB (where a second source still gates), the caller MUST exclude that team's
    players from evaluation entirely rather than let them through ungated -- see checklist.py."""
    rosters = {}
    unverified = set()
    for t in teams:
        t = norm_team(t)
        try:
            rosters[t] = espn_api.get_team_roster(t)
        except Exception as e:
            print(f"[injury-gate] ESPN roster pull failed for {t} ({e}); "
                  f"excluding {t} this run -- no injury coverage without it")
            unverified.add(t)
    return gate_from_rosters(rosters), unverified
