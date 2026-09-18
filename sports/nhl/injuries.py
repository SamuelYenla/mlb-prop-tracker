"""
NHL injury sourcing -- feeds the shared common.injury_gate.InjuryGate.

Same real situation as CFB: NHL.com's own API has no structured injury feed anywhere found
during this build (club-stats/roster/player-landing all carry zero injury signal) -- the real
source is RotoWire's free hockey injury news feed
(rotowire.com/hockey/news.php?view=injuries -- NOT injury-report.php, which is JS-rendered and
returns zero parseable rows, confirmed live). Free-form journalism prose, not a structured
status enum -- classifying blocked-vs-not is keyword matching over the headline + news text,
same CFB-style approach and same _BLOCKING_PHRASES list (plus 2 NHL-specific additions below),
not exact status codes. Treat NHL picks with the same caution as CFB's.

One real markup divergence from CFB's/soccer's RotoWire pages, verified live: hockey's
`news-update__pos` team name is plain text (`<b class="news-update__pos">RW</b>Philadelphia
Flyers`), NOT wrapped in a `<a href=...>` link the way CFB's `news-update__pos` is -- so CFB's
exact `_POS_TEAM_RE` doesn't match hockey's markup at all (verified live: zero rows parsed
using CFB's regex against a real fetch). Team resolution here instead uses the injury entry's
own team-logo `<img class="news-update__logo" ... alt="PHI">` -- verified live against 25 real
entries, this alt attribute is ALREADY the canonical-looking abbreviation (PHI, MTL, DAL, ...),
a more reliable source than parsing "Philadelphia Flyers" text would be (sidesteps any
accent-mark/abbreviation-ambiguity alias-table work entirely -- every one of the 25 sampled
codes matched sports/nhl/teams.py's CANONICAL keys with zero aliasing needed). Parsing is
split-based (`html.split(ENTRY_MARKER)`) rather than a single regex spanning one whole entry's
closing </div> tags -- more robust against this page's real nesting depth than trying to count
closing divs the way CFB's _ENTRY_RE does.
"""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

import requests

from common.injury_gate import InjuryGate

from .teams import norm_team

NEWS_URL = "https://www.rotowire.com/hockey/news.php"
CACHE_DIR = Path(os.environ.get("NHL_CACHE_DIR", ".cache"))
_CACHE_FILE = CACHE_DIR / "nhl_rotowire_injuries.html"
_CACHE_TTL_SEC = 900

_ENTRY_MARKER = '<div class="news-update is-injured">'
_PLAYER_RE = re.compile(r'news-update__player-link"[^>]*>([^<]+)</a>')
_HEADLINE_RE = re.compile(r'news-update__headline"[^>]*>([^<]+)</a>')
_TEAM_RE = re.compile(r'news-update__logo"\s+src="[^"]*"\s+alt="([A-Z]+)"')
_POS_RE = re.compile(r'news-update__pos">([^<]*)</b>')
_INJ_RE = re.compile(r'news-update__inj">([^<]*)</div>')
_DATE_RE = re.compile(r'news-update__timestamp">([^<]*)</div>')
_NEWS_RE = re.compile(r'news-update__news">(.*?)</div>', re.S)
_TAG_RE = re.compile(r'<[^>]+>')

# Same availability-language phrases CFB's _BLOCKING_PHRASES uses (see sports/cfb/injuries.py
# for the live-verified reasoning: broad "out for"/"out vs" phrasing, not just season-ending
# language), plus 2 real NHL-specific additions -- "on IR" and "placed on LTIR" (long-term
# injured reserve) are hockey-specific jargon CFB's list has no reason to include.
_BLOCKING_PHRASES = [
    "out for", "out vs", "out against", "out indefinitely",
    "will miss", "miss the season", "miss the remainder", "miss the rest",
    "season-ending", "season is over",
    "ruled out", "will not play", "won't play", "not be available",
    "in line to sit", "trending toward not", "will sit out", "will sit",
    "suspended", "suspension", "injured reserve", "placed on ir", "on ir",
    "placed on ltir", "medically retire",
]


def _clean(html_fragment: str) -> str:
    return re.sub(r"\s+", " ", _TAG_RE.sub(" ", html_fragment)).strip()


def get_rotowire_injuries_html() -> str:
    """Small text-only disk cache, same pattern as sports/cfb/injuries.py's (common.http_cache
    is JSON-only, this page is HTML)."""
    if _CACHE_FILE.exists() and (time.time() - _CACHE_FILE.stat().st_mtime) < _CACHE_TTL_SEC:
        return _CACHE_FILE.read_text()
    r = requests.get(NEWS_URL, params={"view": "injuries"}, timeout=30)
    r.raise_for_status()
    CACHE_DIR.mkdir(exist_ok=True)
    _CACHE_FILE.write_text(r.text)
    return r.text


def parse_rotowire_injuries(html: str) -> list[dict]:
    """-> [{name, team (canonical abbr), reason}]. Skips entries whose logo alt code isn't a
    recognized current NHL abbreviation (a real, expected case if a defunct/relocated code
    ever appears, or a non-NHL logo slips into the feed) -- out of this module's coverage,
    not a bug."""
    rows = []
    for chunk in html.split(_ENTRY_MARKER)[1:]:
        player_m = _PLAYER_RE.search(chunk)
        team_m = _TEAM_RE.search(chunk)
        if not (player_m and team_m):
            continue
        name = _clean(player_m.group(1))
        headline_m = _HEADLINE_RE.search(chunk)
        headline = _clean(headline_m.group(1)) if headline_m else ""
        pos_m = _POS_RE.search(chunk)
        position = _clean(pos_m.group(1)) if pos_m else ""
        inj_m = _INJ_RE.search(chunk)
        inj_type = _clean(inj_m.group(1)) if inj_m else ""
        date_m = _DATE_RE.search(chunk)
        date = _clean(date_m.group(1)) if date_m else ""
        news_m = _NEWS_RE.search(chunk)
        news_text = _clean(news_m.group(1)) if news_m else ""

        try:
            abbr = norm_team(team_m.group(1))
        except ValueError:
            continue  # not a current NHL abbreviation -- out of scope, not an error

        haystack = f"{headline} {news_text}".lower()
        if not any(p in haystack for p in _BLOCKING_PHRASES):
            continue  # e.g. "day-to-day" / "questionable" alone -- routinely still plays

        reason_bits = [headline]
        if inj_type and inj_type.lower() != "undisclosed":
            reason_bits.append(inj_type)
        if date:
            reason_bits.append(f"({date})")
        reason = " ".join(reason_bits) + (f" [{position}]" if position else "")
        rows.append({"name": name, "team": abbr, "reason": reason})
    return rows


def gate_from_html(html: str) -> InjuryGate:
    """Used offline/tests -- separated from the network fetch, same pattern as every other
    sport's gate_from_html/gate_from_rows."""
    return InjuryGate({"rotowire": parse_rotowire_injuries(html)}, norm_team=norm_team)


def build_gate(teams: list[str]) -> tuple[InjuryGate, set[str]]:
    """Returns (gate, unverified_teams) -- same two-tuple shape as NFL's/CFB's build_gate: a
    single source means a failed fetch is zero coverage, not degraded coverage, so the caller
    must exclude affected teams entirely.

    Like CFB's (and unlike NFL's per-team ESPN call), RotoWire's feed is NOT team-scoped -- one
    fetch covers every current NHL team's injury news at once. Either ALL requested teams are
    "unverified" (the fetch itself failed) or NONE are."""
    requested = {norm_team(t) for t in teams}
    try:
        html = get_rotowire_injuries_html()
    except Exception as e:
        print(f"[injury-gate] RotoWire fetch failed ({e}); excluding all requested teams "
              f"this run -- no injury coverage without it")
        return None, requested
    return gate_from_html(html), set()
