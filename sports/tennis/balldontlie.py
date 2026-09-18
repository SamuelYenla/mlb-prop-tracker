"""BallDontLie (api.balldontlie.io) -- real ATP + WTA rankings and tournament surface data.

Researched and live-verified 2026-09-18 against six candidate tennis data providers
(SportsDataIO, Sportradar, The Odds API, BallDontLie, JeffSackmann's archive, Enetpulse) --
see CLAUDE.md's Tennis section for the full comparison. SportsDataIO/Sportradar/Enetpulse are
all enterprise, contact-sales-only products (~$500-1,000+/mo per third-party estimates) --
not obtainable for this personal tool. BallDontLie is the one genuinely self-serve option
(published pricing: Free $0/mo, All-Star $9.99/mo/sport, GOAT $39.99/mo/sport), confirmed
live with the user's own real API key.

**Auth, confirmed live**: `Authorization: <raw key>` header (no `Bearer` prefix needed,
though both work) -- `BALLDONTLIE_API_KEY` in `.env`, same pattern as `ODDS_API_KEY`.

**Real, confirmed tier boundary**: this integration uses ONLY the Free tier
(`/players`, `/tournaments`, `/rankings` for both `atp/v1/` and `wta/v1/` -- confirmed live,
200 OK). `/matches`/`atp_race` (All-Star) and `/match_stats`/`/player_career_stats`/
`/head_to_head`/`/odds`/`/odds/opening` (GOAT) all returned 401 Unauthorized live against the
key this was built with -- those are real, documented future upgrades (live match tracking,
real per-match serve/return stats for the Elo model, a real head-to-head endpoint, and a
second odds feed with opening lines for line-movement detection), not attempted here.

**Real, confirmed rate limit**: Free tier is 5 requests/minute -- hit a live 429 ("Too many
requests") after ~12 rapid probe requests during this build. Every call here is cached to
disk with a 24h TTL (`common.http_cache.cached_get`); never loop these live.

**What this actually fixes**: `sports/tennis/wta_api.py`'s `resolve_surface` only ever
covered WTA (no ATP source existed at all -- ATP's own site blocks scraping). BallDontLie's
`/tournaments` endpoint carries a real `surface` field for BOTH tours, confirmed live against
2025 season data matched to real-world knowledge (Australian Open/Miami Open/Dubai all
correctly "Hard"; Rio Open/Argentina Open/Chile Open all correctly "Clay" -- only team-format
events like United Cup/Davis Cup show `null`, which is reasonable, not a data quality gap).
`get_tournament_surface` below replaces `wta_api.resolve_surface` as the primary surface
source for both tours in `sports/tennis/checklist.py`'s `Bundle`.

**Graceful, not required**: unlike `ODDS_API_KEY` (tennis's schedule source -- hard-required),
`BALLDONTLIE_API_KEY` is optional. Every function here returns `None`/`[]` if the key is
unset or a request fails, matching this project's "never fabricate, degrade honestly" pattern
-- surface data is a real accuracy improvement, not something the pipeline needs to run at all.
"""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import requests

from common.http_cache import cached_get

BASE = "https://api.balldontlie.io"
CACHE_DIR = Path(os.environ.get("TENNIS_CACHE_DIR", ".cache"))

_session: requests.Session | None = None


def _key() -> str | None:
    return os.environ.get("BALLDONTLIE_API_KEY")


def _get_session() -> requests.Session | None:
    global _session
    key = _key()
    if not key:
        return None
    if _session is None:
        _session = requests.Session()
        _session.headers.update({"Authorization": key})
    return _session


def _fetch_all(path: str, params: dict, cache_key: str, ttl: int = 86400, max_pages: int = 10) -> list[dict]:
    session = _get_session()
    if session is None:
        return []
    rows: list[dict] = []
    cursor = None
    for _ in range(max_pages):
        p = dict(params, per_page=100)
        if cursor is not None:
            p["cursor"] = cursor
        try:
            data = cached_get(f"{BASE}/{path}", p, CACHE_DIR, f"{cache_key}_p{cursor or 0}", ttl, session=session)
        except requests.HTTPError as e:
            print(f"[balldontlie] {path} unavailable ({e}) -- this account's tier may not include it")
            break
        page = data.get("data", [])
        rows.extend(page)
        cursor = (data.get("meta") or {}).get("next_cursor")
        if not cursor or not page:
            break
    return rows


def get_rankings(tour: str) -> list[dict]:
    """-> real current rankings: [{"rank", "points", "movement", "player": {...}}, ...]."""
    return _fetch_all(f"{tour}/v1/rankings", {}, f"bdl_{tour}_rankings")


def get_tournaments(tour: str, season: int | None = None) -> list[dict]:
    season = season or datetime.now().year
    return _fetch_all(f"{tour}/v1/tournaments", {"season": season}, f"bdl_{tour}_tournaments_{season}")


def _title_tokens(title: str) -> set[str]:
    stop = {"atp", "wta", "open", "tour", "championships", "cup", "international", "presented",
            "by", "co", "the", "and"}
    return {t.lower().strip(".,") for t in title.replace("-", " ").split() if t.lower() not in stop}


def get_tournament_surface(tour: str, title: str, season: int | None = None) -> str | None:
    """Best-effort token-overlap match against BallDontLie's real tournament list for this
    tour/season -- no match, or the matched entry has a null surface (a real, expected case
    for team-format events like United Cup/Davis Cup), returns None rather than guessing."""
    try:
        tournaments = get_tournaments(tour, season)
    except Exception:
        return None
    want = _title_tokens(title)
    if not want:
        return None
    best, best_overlap = None, 0
    for t in tournaments:
        overlap = len(want & _title_tokens(t.get("name") or ""))
        if overlap > best_overlap:
            best, best_overlap = t, overlap
    return best.get("surface") if best and best_overlap >= 1 else None
