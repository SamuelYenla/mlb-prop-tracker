"""
MLB injury sourcing -- feeds the shared common.injury_gate.InjuryGate.

Every wrong recommendation in the original build (Kurtz, Langeliers, Soderstrom, Wood,
Stowers, Pages, Judge) was an injured-list player that slipped through a manual research
step. Two independent sources on purpose -- they update at different times of day, and an
IL move that posted an hour ago may be on one but not yet the other.

Source 1: FanGraphs RosterResource injury report (HTML table, updated several times daily,
          includes stints that started weeks ago -- the ones news searches stop surfacing).
Source 2: MLB Stats API 40-man roster status codes (official; D10/D15/D60 = injured list).
"""
from __future__ import annotations

from io import StringIO

import pandas as pd
import requests

from common.injury_gate import InjuryGate
from common.names import norm_name

from . import mlb_api
from .teams import norm_team

FG_INJURY_URL = "https://www.fangraphs.com/roster-resource/injury-report"
_UA = {"User-Agent": "mlb-prop-tracker/1.0 (personal research tool; one pull per run)"}


# ---------------- FanGraphs ----------------
def parse_fangraphs_injury_html(html: str) -> list[dict]:
    """
    Parse every injury table on the page into
    [{name, team, pos, injury, status, latest_update}]. Tolerant of the duplicated
    tables FanGraphs renders and of column-name drift (matches by substring).
    """
    try:
        tables = pd.read_html(StringIO(html))
    except ValueError:
        return []
    rows = []
    for t in tables:
        cols = {c: str(c).strip().lower() for c in t.columns}
        name_c = next((c for c, l in cols.items() if l == "name"), None)
        team_c = next((c for c, l in cols.items() if l == "team"), None)
        status_c = next((c for c, l in cols.items() if l == "status"), None)
        if not (name_c and team_c and status_c):
            continue
        pos_c = next((c for c, l in cols.items() if l == "pos"), None)
        inj_c = next((c for c, l in cols.items() if "injury" in l and "date" not in l), None)
        upd_c = next((c for c, l in cols.items() if "latest" in l or "update" in l), None)
        for _, r in t.iterrows():
            try:
                team = norm_team(str(r[team_c]))
            except ValueError:
                continue
            rows.append({
                "name": str(r[name_c]).strip(),
                "team": team,
                "pos": str(r[pos_c]).strip() if pos_c else "",
                "injury": str(r[inj_c]).strip() if inj_c else "",
                "status": str(r[status_c]).strip(),
                "latest_update": str(r[upd_c]).strip() if upd_c else "",
            })
    # de-dupe (FanGraphs renders each table twice)
    seen, out = set(), []
    for r in rows:
        k = (norm_name(r["name"]), r["team"])
        if k not in seen:
            seen.add(k)
            out.append(r)
    return out


def get_fangraphs_injuries() -> list[dict]:
    r = requests.get(FG_INJURY_URL, headers=_UA, timeout=45)
    r.raise_for_status()
    return parse_fangraphs_injury_html(r.text)


# ---------------- adapt raw rows -> common.injury_gate's {name, team, reason} shape ----------------
def _fg_source_rows(fg_rows: list[dict]) -> list[dict]:
    return [{"name": r["name"], "team": r["team"],
              "reason": f"{r['status']} -- {r['injury']} ({r['latest_update']})".strip(" -")}
            for r in fg_rows]


def _roster_source_rows(roster_rows_by_team: dict[str, list[dict]] | None) -> list[dict]:
    out = []
    for team, rows in (roster_rows_by_team or {}).items():
        for r in rows:
            if r.get("on_il"):
                out.append({"name": r["name"], "team": team,
                             "reason": f"MLB roster status {r['status_code']} {r['status_desc']}".strip()})
    return out


def gate_from_rows(fg_rows: list[dict] | None, roster_rows_by_team: dict[str, list[dict]] | None = None) -> InjuryGate:
    """Build the gate from already-fetched/parsed rows -- used offline and by tests."""
    sources = {"fangraphs": _fg_source_rows(fg_rows or []), "mlb_api": _roster_source_rows(roster_rows_by_team)}
    return InjuryGate(sources, norm_team=norm_team)


def build_gate(teams: list[str], season: int | None = None) -> InjuryGate:
    """Fetch both live sources and build the gate. One source failing doesn't kill the
    run (the other still gates); both failing raises via InjuryGate's own empty-check."""
    fg = []
    try:
        fg = get_fangraphs_injuries()
    except Exception as e:
        print(f"[injury-gate] FanGraphs unavailable ({e}); relying on MLB API roster status only")
    rosters = {}
    try:
        ids = mlb_api.get_team_ids()
        for t in teams:
            t = norm_team(t)
            if t in ids:
                rosters[t] = mlb_api.get_roster(ids[t])
    except Exception as e:
        print(f"[injury-gate] MLB API roster pull failed ({e}); relying on FanGraphs only")
    return gate_from_rows(fg, rosters)
