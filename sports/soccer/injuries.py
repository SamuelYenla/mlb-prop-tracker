"""
Soccer injury sourcing -- feeds the shared common.injury_gate.InjuryGate.

Same finding as CFB: ESPN has no usable soccer injury data (verified live 2026-09-04 --
both the roster-embedded injuries[] field and the dedicated core-API injuries endpoint came
back completely empty across every EPL team tested). RotoWire's free soccer injury news feed
(rotowire.com/soccer/news.php?view=injuries) is real and current -- but its markup is
genuinely different from CFB's page, not a copy-paste target:
  - the team name is bare text after the position `<b>` tag, no `<a>` wrapper at all
    (`<div><b class="news-update__pos">M</b>Marseille</div>` -- CFB's page links the team)
  - the injury-type field uses short structured codes ("OUT", "GTD") instead of CFB's free
    text ("Undisclosed") -- verified live across a 25-entry sample, only those two codes
    appeared. This is a CLEANER signal than CFB's prose-only classification: "OUT" is the
    primary blocking signal, "GTD" ("game-time decision" -- routinely still plays, same
    over-filtering concern as "Questionable" elsewhere in this project) does not block.
    Headline/news-text phrase matching (same idiom as CFB's _BLOCKING_PHRASES) is kept as a
    supplementary signal in case a suspension or long-term injury doesn't get tagged "OUT".

The feed is not scoped to the 14 leagues in this build's Soccer HUB -- it spans many more
leagues/divisions (a 25-entry sample included German 2. Bundesliga teams). Entries whose
team doesn't match the requested league are skipped, same "real, expected, not a bug"
reasoning as CFB skipping FCS opponents.
"""
from __future__ import annotations

import html as html_lib
import os
import re
import time
from pathlib import Path

import requests

from common.injury_gate import InjuryGate

from . import teams as soccer_teams

NEWS_URL = "https://www.rotowire.com/soccer/news.php"
CACHE_DIR = Path(os.environ.get("SOCCER_CACHE_DIR", ".cache"))
_CACHE_FILE = CACHE_DIR / "soccer_rotowire_injuries.html"
_CACHE_TTL_SEC = 900

_ENTRY_RE = re.compile(r'<div class="news-update is-injured[^"]*">(.*?)</div>\s*</div>\s*</div>', re.S)
_PLAYER_RE = re.compile(r'news-update__player-link"[^>]*>([^<]+)</a>')
_HEADLINE_RE = re.compile(r'news-update__headline"[^>]*>([^<]+)</a>')
_POS_TEAM_RE = re.compile(r'news-update__pos">([^<]*)</b>([^<]+)</div>')
_INJ_RE = re.compile(r'news-update__inj">([^<]*)</div>')
_DATE_RE = re.compile(r'news-update__timestamp">([^<]*)</div>')
_NEWS_RE = re.compile(r'news-update__news">(.*?)</div>', re.S)
_TAG_RE = re.compile(r"<[^>]+>")

# Supplementary text signal alongside the primary "OUT" code check -- same reasoning and
# broad-"out for"/"out vs" phrasing as sports/cfb/injuries.py's _BLOCKING_PHRASES (verified
# live there that RotoWire headlines use bare "Out for X" as often as fuller phrasing).
_BLOCKING_PHRASES = [
    "out for", "out vs", "out against", "out indefinitely",
    "will miss", "miss the season", "miss the remainder", "miss the rest",
    "season-ending", "ruled out", "will not play", "won't play",
    "suspended", "suspension", "banned",
]


def _clean(html_fragment: str) -> str:
    """Strip tags AND decode HTML entities -- a real bug found live: RotoWire encodes
    accented team names as numeric/named entities in this page's raw markup (confirmed:
    "Mönchengladbach" appears literally as "M&ouml;nchengladbach"), and without
    html.unescape() every accented team name silently fails to match teams.py's
    norm_short_name (which compares against ESPN's already-decoded display strings)."""
    return html_lib.unescape(re.sub(r"\s+", " ", _TAG_RE.sub(" ", html_fragment)).strip())


def get_rotowire_injuries_html() -> str:
    """Small text-only disk cache, same pattern as sports/cfb/injuries.py's (RotoWire's
    page is HTML, not JSON, so common.http_cache.cached_get -- which calls r.json() -- can't
    be reused directly)."""
    if _CACHE_FILE.exists() and (time.time() - _CACHE_FILE.stat().st_mtime) < _CACHE_TTL_SEC:
        return _CACHE_FILE.read_text()
    r = requests.get(NEWS_URL, params={"view": "injuries"}, timeout=30)
    r.raise_for_status()
    CACHE_DIR.mkdir(exist_ok=True)
    _CACHE_FILE.write_text(r.text)
    return r.text


def parse_rotowire_injuries(html: str) -> list[dict]:
    """-> [{name, team (RAW RotoWire team text, NOT yet resolved to a canonical abbr),
    reason}] for every blocking entry on the page, across every league the feed covers (far
    more than this build's 14). League-scoping is deliberately NOT done here -- see
    gate_from_html below: a real bug found live is that pre-filtering to one league here made
    an entirely normal state (RotoWire's fetch succeeded, but zero CURRENT blocking injuries
    happen to exist for that one league's teams right now -- a common, unremarkable case, not
    a data-source failure) look identical to a genuine fetch failure to InjuryGate's
    "no source returned anything" check, incorrectly hard-raising a run for a healthy league.
    Resolving each row's team is deferred to InjuryGate's own norm_team callable instead,
    which already silently drops any row whose team doesn't resolve -- the correct place for
    per-league scoping, since it doesn't affect whether the SOURCE itself is considered to
    have data."""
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
        team_text = _clean(pos_team_m.group(2))
        inj_code = _clean(inj_m.group(1)) if inj_m else ""
        date = _clean(date_m.group(1)) if date_m else ""
        news_text = _clean(news_m.group(1)) if news_m else ""

        haystack = f"{headline} {news_text}".lower()
        blocked = inj_code == "OUT" or any(p in haystack for p in _BLOCKING_PHRASES)
        if not blocked:
            continue  # e.g. "GTD" alone -- routinely still plays

        reason_bits = [headline]
        if inj_code:
            reason_bits.append(f"({inj_code})")
        if date:
            reason_bits.append(date)
        reason = " ".join(reason_bits) + f" [{position}]"
        rows.append({"name": name, "team": team_text, "reason": reason})
    return rows


def _require_short_name(team_text: str, league: str) -> str:
    """Adapter for InjuryGate's norm_team callable, which is expected to raise on an
    unresolvable team (its per-row try/except then just drops that row) -- norm_short_name
    returns None on a miss instead (see its own docstring: a miss there means "not in this
    league," a normal, frequent case given the feed spans far more leagues than this build's
    14), so this wraps that into the raise-on-miss contract InjuryGate expects."""
    abbr = soccer_teams.norm_short_name(team_text, league)
    if not abbr:
        raise ValueError(f"{team_text!r} not in league {league!r}")
    return abbr


def gate_from_html(html: str, league: str) -> InjuryGate:
    """Used offline/tests -- separated from the network fetch, same pattern as
    sports/cfb/injuries.py's gate_from_html. norm_team is closed over `league` here since
    common.injury_gate.InjuryGate's norm_team callable is single-argument -- soccer's own
    norm_short_name(value, league) needs a league fixed per gate, which is correct anyway:
    one checklist run always operates within one selected league (see
    sports/soccer/__init__.py's --league flag), never across leagues at once. Rows passed in
    are UNFILTERED (every league the feed covers, not just `league`) -- InjuryGate's own
    per-row try/except silently drops whatever doesn't resolve for `league`, which is what
    correctly limits the "no data" check (below) to whether the fetch worked at all, not
    whether `league` specifically has any currently-blocked players (see
    parse_rotowire_injuries's docstring for the real bug this fixes)."""
    rows = parse_rotowire_injuries(html)
    return InjuryGate({"rotowire": rows}, norm_team=lambda t: _require_short_name(t, league))


def build_gate(teams: list[str], league: str) -> tuple[InjuryGate | None, set[str]]:
    """Returns (gate, unverified_teams) -- same two-tuple shape as CFB's build_gate, same
    reason: a single source means a fetch failure is zero coverage, not degraded coverage,
    so the caller must exclude affected teams entirely (see checklist.py). RotoWire's feed
    isn't team-scoped (one fetch covers every team in every league), so either ALL requested
    teams are unverified (the fetch failed) or NONE are."""
    requested = {soccer_teams.norm_team(t, league) for t in teams}
    try:
        html = get_rotowire_injuries_html()
    except Exception as e:
        print(f"[injury-gate] RotoWire fetch failed ({e}); excluding all requested teams "
              f"this run -- no injury coverage without it")
        return None, requested
    return gate_from_html(html, league), set()
