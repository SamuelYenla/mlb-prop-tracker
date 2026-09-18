"""ESPN's hidden API (site.api.espn.com) -- a second, free tennis schedule source, WTA only.

Researched 2026-09-19 after the user asked to expand tennis tournament coverage. The Odds
API (this build's primary schedule+odds source) and BallDontLie both cover main ATP/WTA tour
only. ESPN's `tennis` vertical turned out to have a real, confirmed gap-filler for exactly
ONE of the requested lower tiers -- but getting there took two real corrections, kept here
instead of silently cleaned up, because both are the kind of live-verification mistake this
project's own conventions exist to catch:

1. First guess: ESPN's `atp` scoreboard carries Challenger-tier matches too (an event named
   "Open Occitanie" had unrecognized player names). WRONG -- cross-checked against
   BallDontLie's own authoritative tournament `category` field and it's a real ATP 250, not
   Challenger. Re-verified properly by diffing ESPN's `atp` scoreboard against BallDontLie's
   known main-tour tournament list across two full weeks (2026-02-12, 2026-10-12/13/19):
   exact match, zero extras, both weeks. **ESPN's `atp` scoreboard is main-tour only** --
   this module deliberately does NOT query it (no new ATP schedule value over what The Odds
   API already provides).
2. **ESPN's `wta` scoreboard DOES carry real WTA 125-series matches**, confirmed twice:
   "Tolentino 125" and "Ankara 125" (live 2026-09-22 WTA scoreboard) both cross-checked
   against BallDontLie's authoritative `category: "WTA 125"` tag for the same tournaments.
   This is the one real, confirmed gap this module fills.

**Same known ESPN quirk as every other sport's `espn_api.py` in this codebase**: wants curl's
plain default User-Agent; a descriptive/custom one gets a 403 (verified live again here).

**A second, more important correction, on the MODEL side, not the schedule side**: Jeff
Sackmann's historical archive (`sports/tennis/elo.py`) does NOT separately track WTA 125
results the way it does main tour -- checked live: WTA's regular `tourney_level` codes
(`D, F, G, I, O, P, PM, W`) don't include a 125-specific one, and the `I` ("International")
code's real tournament cities are disjoint from BallDontLie's real WTA-125 list (1 overlap
in ~25 vs ~36 names checked). So a WTA-125 match only gets a real Elo pick when BOTH players
have some real tour-level (250+) match history in elo.py's own 7-season window -- genuinely
common (players moving between tours, wildcards, ranking rebuilds) but not universal. A
125-only specialist correctly produces no pick at all, same never-fabricate behavior already
established everywhere else in this project (e.g. CFB's roster-turnover games -- see
CLAUDE.md's CFB limitations section for that exact precedent). This is a real, honest partial
feature, not full WTA-125 coverage.
"""
from __future__ import annotations

import os
from pathlib import Path

from common.http_cache import cached_get

BASE = "https://site.api.espn.com/apis/site/v2/sports/tennis"
CACHE_DIR = Path(os.environ.get("TENNIS_CACHE_DIR", ".cache"))


def _cached_get(url: str, params: dict, cache_key: str, ttl: int = 1800):
    return cached_get(url, params, CACHE_DIR, cache_key, ttl)


def get_scoreboard(date: str) -> list[dict]:
    """date: 'YYYY-MM-DD'. -> [{event_id, player_a, player_b, commence, tournament_title}],
    singles only (women's doubles groupings skipped), draws not yet set (TBD vs TBD) skipped."""
    ymd = date.replace("-", "")
    data = _cached_get(f"{BASE}/wta/scoreboard", {"dates": ymd}, f"tennis_espn_wta_{ymd}")
    return parse_scoreboard(data)


def parse_scoreboard(data: dict) -> list[dict]:
    """A real quirk found live, not assumed: `dates=YYYYMMDD` scopes which TOURNAMENTS are
    returned (any event whose date range covers that day), but each returned event still
    lists its FULL multi-day bracket -- including already-completed matches from earlier in
    the week (confirmed live: querying "today" returned real matches dated 5 days earlier,
    all `status.type.state == "post"`). Only `state == "pre"` (not yet started) is kept --
    recommending a pick against an already-decided match would be a real, serious bug, not a
    cosmetic one."""
    out = []
    for event in data.get("events", []):
        title = event.get("name", "")
        for grouping in event.get("groupings", []):
            if grouping.get("grouping", {}).get("slug") != "womens-singles":
                continue
            for comp in grouping.get("competitions", []):
                if comp.get("status", {}).get("type", {}).get("state") != "pre":
                    continue
                competitors = comp.get("competitors", [])
                if len(competitors) != 2:
                    continue
                names = {}
                for c in competitors:
                    name = c.get("athlete", {}).get("displayName")
                    names[c.get("homeAway")] = name
                a, b = names.get("home"), names.get("away")
                if not a or not b or a == "TBD" or b == "TBD":
                    continue
                out.append({"event_id": comp.get("id"), "player_a": a, "player_b": b,
                            "commence": comp.get("date"), "tournament_title": title})
    return out
