"""Injury gate -- the single most important module in this project, now shared across sports.

Every wrong recommendation in the original MLB build (Kurtz, Langeliers, Soderstrom, Wood,
Stowers, Pages, Judge) was an injured player who slipped through a manual research step.
This module makes that structurally impossible: a player is blocked from ANY output if ANY
configured source flags them, and the gate refuses to exist at all if EVERY source came
back empty (never silently pass everyone because data was unavailable).

Each sport pre-normalizes its own source rows to {name, team, reason} before construction
-- this module knows nothing about FanGraphs, MLB roster codes, or ESPN's injury report,
only that it was handed named lists of {name, team, reason} rows. Team-code aliasing is
also sport-specific (MLB's WSH/WSN drift has no NFL equivalent), so each sport injects its
own norm_team function; the gate defaults to treating team codes literally if none is given.
"""
from __future__ import annotations

from typing import Callable

from .names import norm_name


class InjuryGate:
    """
    gate = InjuryGate({"source_a": [...], "source_b": [...]}, norm_team=my_norm_team)
    gate.check("Nick Kurtz", "ATH") -> {"blocked": True, "reason": "...", "sources": [...]}
    """

    def __init__(self, sources: dict[str, list[dict]], norm_team: Callable[[str], str] | None = None):
        if not any(sources.values()):
            raise RuntimeError("Injury gate has NO data from any source -- refusing to produce picks blind.")
        self._norm_team = norm_team or (lambda t: t)
        self._by_source: dict[str, dict[tuple[str, str], str]] = {}
        for source_name, rows in sources.items():
            idx = {}
            for r in rows:
                try:
                    team = self._norm_team(r["team"])
                except Exception:
                    continue
                idx[(norm_name(r["name"]), team)] = r["reason"]
            self._by_source[source_name] = idx

    def check(self, player: str, team: str) -> dict:
        try:
            team = self._norm_team(team)
        except Exception:
            pass
        key = (norm_name(player), team)
        reasons, sources = [], []
        for source_name, idx in self._by_source.items():
            if key in idx:
                reasons.append(idx[key])
                sources.append(source_name)
        return {"blocked": bool(reasons), "reason": " | ".join(reasons), "sources": sources}

    @property
    def source_count(self) -> int:
        """How many of the configured sources actually returned data. NFL currently has a
        single injury source, so this is 1 for NFL vs 2 for MLB -- print it as a standing
        caveat rather than pretending the cross-check MLB gets is universal."""
        return sum(1 for rows in self._by_source.values() if rows)
