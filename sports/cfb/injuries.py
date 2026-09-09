"""
CFB injury sourcing -- feeds the shared common.injury_gate.InjuryGate.

UNLIKE NFL (single source but a clean structured enum from ESPN), CFB has no usable ESPN
injury data at all -- verified live 2026-09-03: both the roster-embedded injuries[] field
and ESPN's dedicated core-API injuries endpoint came back completely empty across every
major program tested (Alabama, Auburn, Notre Dame, Michigan, Georgia, plus a wider sample);
the one non-empty hit found was a stale record from 2022, not current data. ESPN simply
doesn't maintain a structured CFB injury feed -- college football has no league mandate for
injury reporting the way the NFL does.

The one confirmed real source: RotoWire's free CFB injury news feed
(rotowire.com/cfootball/news.php?view=injuries) -- real 2026-season entries, works with a
plain default UA, permitted by robots.txt (`Disallow:` only excludes /users/login.php,
/account/, /forum/ -- not /cfootball/). The paywall only gates the "ANALYSIS" commentary
block, not the factual status line, which is exactly what the gate needs.

Because this is free-form journalism prose (not a structured enum like ESPN gives NFL),
classifying blocked-vs-not is keyword matching over the headline + full news text, not an
exact status code. This is inherently less precise than NFL's gate -- treat CFB picks with
even more caution than NFL's single-source ones, and expect to revisit _BLOCKING_PHRASES /
_NON_BLOCKING_HINTS if RotoWire's phrasing drifts. "Questionable"/"day-to-day" alone do NOT
block (same over-filtering concern as NFL); "out for"/"will miss"/"suspended"/etc. do.
"""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

import requests

from common.injury_gate import InjuryGate

from . import teams as cfb_teams
from .teams import norm_team

NEWS_URL = "https://www.rotowire.com/cfootball/news.php"
CACHE_DIR = Path(os.environ.get("CFB_CACHE_DIR", ".cache"))
_CACHE_FILE = CACHE_DIR / "cfb_rotowire_injuries.html"
_CACHE_TTL_SEC = 900

_ENTRY_RE = re.compile(
    r'<div class="news-update is-injured">(.*?)</div>\s*</div>\s*</div>', re.S)
_PLAYER_RE = re.compile(r'news-update__player-link"[^>]*>([^<]+)</a>')
_HEADLINE_RE = re.compile(r'news-update__headline"[^>]*>([^<]+)</a>')
_POS_TEAM_RE = re.compile(
    r'news-update__pos">([^<]*)</b><a href="[^"]*">([^<]+)</a>')
_INJ_RE = re.compile(r'news-update__inj">([^<]*)</div>')
_DATE_RE = re.compile(r'news-update__timestamp">([^<]*)</div>')
_NEWS_RE = re.compile(r'news-update__news">(.*?)</div>', re.S)
_TAG_RE = re.compile(r'<[^>]+>')

# Phrases meaning "not expected to be available" -- block on any match. Deliberately about
# availability language, not injury-severity language (e.g. NOT matching on "torn ACL" alone,
# since that could appear in backward-looking analysis text about an old, resolved injury).
# "out for"/"out vs"/"out against" are deliberately broad (not just "out for the season") --
# verified live against a real 25-entry sample that RotoWire's headlines use bare "Out for
# 2026" and "Out vs. Miami" just as often as the season-ending phrasing; narrower phrasing
# missed both. Ambiguous headlines ("not listed on depth chart", "expected back soon") are
# deliberately left unmatched -- same over-filtering concern as "Questionable" not blocking.
_BLOCKING_PHRASES = [
    "out for", "out vs", "out against", "out indefinitely",
    "will miss", "miss the season", "miss the remainder", "miss the rest",
    "season-ending", "season is over",
    "ruled out", "will not play", "won't play", "not be available",
    "in line to sit", "trending toward not", "will sit out", "will sit",
    "suspended", "suspension", "injured reserve", "placed on ir",
    "medically retire", "retiring from football",
]


def _clean(html_fragment: str) -> str:
    return re.sub(r"\s+", " ", _TAG_RE.sub(" ", html_fragment)).strip()


def get_rotowire_injuries_html() -> str:
    """Small text-only disk cache mirroring common.http_cache.cached_get's pattern -- that
    helper is JSON-specific (calls r.json()), and this page is HTML, so it can't be reused
    directly here."""
    if _CACHE_FILE.exists() and (time.time() - _CACHE_FILE.stat().st_mtime) < _CACHE_TTL_SEC:
        return _CACHE_FILE.read_text()
    r = requests.get(NEWS_URL, params={"view": "injuries"}, timeout=30)
    r.raise_for_status()
    CACHE_DIR.mkdir(exist_ok=True)
    _CACHE_FILE.write_text(r.text)
    return r.text


def parse_rotowire_injuries(html: str) -> list[dict]:
    """-> [{name, team (canonical abbr), reason}]. Skips entries whose team short name isn't
    a recognized FBS school (a real, expected case -- RotoWire's feed isn't FBS-scoped, and a
    non-FBS opponent's injury news is out of this module's coverage, not a bug)."""
    rows = []
    for m in _ENTRY_RE.finditer(html):
        block = m.group(1)
        player_m = _PLAYER_RE.search(block)
        headline_m = _HEADLINE_RE.search(block)
        pos_team_m = _POS_TEAM_RE.search(block)
        inj_m = _INJ_RE.search(block)
        date_m = _DATE_RE.search(block)
        news_m = _NEWS_RE.search(block)
        if not (player_m and headline_m and pos_team_m):
            continue
        name = _clean(player_m.group(1))
        headline = _clean(headline_m.group(1))
        position = _clean(pos_team_m.group(1))
        team_short = _clean(pos_team_m.group(2))
        inj_type = _clean(inj_m.group(1)) if inj_m else ""
        date = _clean(date_m.group(1)) if date_m else ""
        news_text = _clean(news_m.group(1)) if news_m else ""

        abbr = cfb_teams.norm_short_name(team_short)
        if not abbr:
            continue  # non-FBS opponent mentioned in the feed -- out of scope, not an error

        haystack = f"{headline} {news_text}".lower()
        if not any(p in haystack for p in _BLOCKING_PHRASES):
            continue  # e.g. "questionable" / "day-to-day" alone -- routinely still plays

        reason_bits = [headline]
        if inj_type and inj_type.lower() != "undisclosed":
            reason_bits.append(inj_type)
        if date:
            reason_bits.append(f"({date})")
        reason = " ".join(reason_bits) + f" [{position}]"
        rows.append({"name": name, "team": abbr, "reason": reason})
    return rows


def gate_from_html(html: str) -> InjuryGate:
    """Used offline/tests -- separated from the network fetch the same way MLB's
    gate_from_rows / NFL's gate_from_rosters are."""
    return InjuryGate({"rotowire": parse_rotowire_injuries(html)}, norm_team=norm_team)


def build_gate(teams: list[str]) -> tuple[InjuryGate, set[str]]:
    """Returns (gate, unverified_teams) -- same two-tuple shape as NFL's build_gate, for the
    same reason: a single source means a failed fetch is zero coverage, not degraded
    coverage, so the caller must exclude affected teams entirely (see checklist.py).

    UNLIKE NFL's per-team ESPN injuries call, RotoWire's feed is NOT team-scoped -- one fetch
    covers every FBS team's current injury news at once. So either ALL requested teams are
    "unverified" (the fetch itself failed) or NONE are (it succeeded, and any specific team
    simply has zero current entries, which the InjuryGate/checklist treats as no news, not as
    unverifiable)."""
    requested = {norm_team(t) for t in teams}
    try:
        html = get_rotowire_injuries_html()
    except Exception as e:
        print(f"[injury-gate] RotoWire fetch failed ({e}); excluding all requested teams "
              f"this run -- no injury coverage without it")
        return None, requested
    return gate_from_html(html), set()
