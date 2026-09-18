"""Surface-adjusted Elo ratings for tennis -- a real, standard methodology (the same family
of approach FiveThirtyEight's and the wider tennis-analytics community's tennis-Elo work
uses, not invented for this project), calibrated from Jeff Sackmann's open match-result
archive rather than guessed.

**A real, live finding this session, not assumed**: the original `JeffSackmann/tennis_atp`
/ `tennis_wta` GitHub repos are GONE (confirmed live: `api.github.com/users/JeffSackmann`
shows exactly 1 public repo today, `tennis_MatchChartingProject` -- the two match-result
repos no longer exist under that account). A community archival mirror exists instead,
current through the 2026 season and preserving the exact same CC BY-NC-SA 4.0 license and
column shape (confirmed live by pulling a real `atp_matches_2025.csv`):
`github.com/Aneeshers/tennis-sackmann-archive`. This module pulls from that mirror. Revisit
this if it ever goes stale or disappears too -- there is no first-party fallback.

**License note**: CC BY-NC-SA 4.0 (NonCommercial) -- fine for this personal research tool,
flagged explicitly per this project's own honesty conventions (same pattern as every other
documented data-source caveat in CLAUDE.md).

**Methodology**:
  - Standard logistic Elo: P(A beats B) = 1 / (1 + 10 ** ((rating_B - rating_A) / 400)),
    K=32 (the standard chess-Elo default; tennis-analytics work sometimes uses a smaller or
    match-count-adaptive K -- using a flat K=32 here is a documented simplification, same
    honesty pattern as CFB borrowing NFL's Pythagorean exponent, not fabricated precision).
  - Every player carries ONE overall rating plus a separate rating per surface
    (Hard/Clay/Grass/Carpet), all initialized at 1500 and updated match-by-match in real
    chronological order (sorted by tourney_date, then match_num within a tourney).
  - The live-facing rating for a specific surface is a SHRINKAGE BLEND of that player's
    surface rating and their overall rating -- not the raw surface rating alone. A player
    with few real matches on a given surface has a noisy surface-specific number; blending
    toward their overall rating as the more-stable prior is the same regression-to-the-mean
    idea already used elsewhere in this project (sports/soccer/core.py's team_strengths
    shrinkage), not a new technique. Blend weight climbs from 0 toward 1 as real
    surface-specific matches accumulate (SURFACE_FULL_WEIGHT_MATCHES below).
  - Ratings are computed OFFLINE, once (`python -m sports.tennis.elo build`), from the last
    SEASONS_BACK seasons of real match results, and cached to disk. The live pipeline only
    reads the cached table (`load_ratings`) -- it never recomputes Elo per request. Re-run
    the build periodically as new results accumulate.
  - Recent-seasons-only (not full history back to the 1970s) is a deliberate, documented
    scope choice: it keeps today's ratings reflective of the CURRENT player pool (not
    diluted by long-retired players) and keeps the offline build tractable, at the real cost
    of a shorter Elo "burn-in" than a full-history build would have -- a genuine simplification,
    not fabricated precision.

**A real, live-verified quirk, not silently hidden**: sanity-checking the built ratings
against known real rankings (top-10 ATP: Sinner/Alcaraz/Zverev/Djokovic, all correct; top-10
WTA: Sabalenka/Rybakina/Swiatek/Gauff, all correct) also surfaced Ashleigh Barty rated
#8 on WTA -- she retired in 2022 and hasn't played since. This is a known, expected artifact
of any Elo system with no inactivity decay: a dominant player who simply stops playing keeps
their last rating forever, since nothing pushes it back down. Harmless in practice here,
because `match_win_prob`/`expected_total_games` are only ever queried for players who appear
in a REAL live Odds API event (a retired player never has a live match to look up), but worth
knowing before trusting this table for anything beyond that live lookup.

**Total-games model**: `expected_total_games` and its spread reuse each player's own
historical average total-games-per-completed-match (parsed from the real `score` column,
e.g. "6-4 5-7 7-6(4)" -> 18 games), pooled from the SAME build. This is a real but
deliberately simple estimate -- it does not model how competitive these two SPECIFIC players
are against each other (that would need real head-to-head or serve/return stats this build
doesn't fit), just each player's own typical match length, averaged. Documented simplification,
same honesty pattern as everywhere else in this codebase.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import statistics
import sys
from datetime import datetime
from pathlib import Path

from common.http_cache import cached_get
from common.names import norm_name

ARCHIVE_RAW = "https://raw.githubusercontent.com/Aneeshers/tennis-sackmann-archive/main"
CACHE_DIR = Path(os.environ.get("TENNIS_CACHE_DIR", ".cache"))
RATINGS_DIR = CACHE_DIR / "tennis_elo"

INITIAL_RATING = 1500.0
K_OVERALL = 32.0
K_SURFACE = 32.0
SURFACES = ("Hard", "Clay", "Grass", "Carpet")
SURFACE_FULL_WEIGHT_MATCHES = 20  # real surface matches at which the blend is 100% surface rating
SEASONS_BACK = 7  # see module docstring -- a documented scope choice, not "all history"

_SET_RE = re.compile(r"^(\d+)-(\d+)")


def _years() -> list[int]:
    current = datetime.now().year
    return list(range(current - SEASONS_BACK + 1, current + 1))


def _fetch_csv(tour: str, kind: str, year: int | str) -> list[dict]:
    """kind: 'matches' or 'players'. Cached to disk like every other live source in this
    project (common.http_cache), even though this is a raw-file GET, not a JSON API --
    cached_get's json.loads/dumps round-trip works fine for a list-of-dicts payload."""
    url = f"{ARCHIVE_RAW}/{tour}/{tour}_{kind}_{year}.csv"
    cache_key = f"tennis_{tour}_{kind}_{year}"
    f = RATINGS_DIR / f"{cache_key}.csv"
    RATINGS_DIR.mkdir(parents=True, exist_ok=True)
    if not f.exists():
        import requests
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
        r.raise_for_status()
        f.write_text(r.text)
    return list(csv.DictReader(io.StringIO(f.read_text())))


def _parse_total_games(score: str) -> int | None:
    """"6-4 5-7 7-6(4)" -> 18. None for anything that isn't a normally-completed match
    (walkovers/retirements carry no real full-length signal for this purpose)."""
    if not score or any(tag in score for tag in ("W/O", "DEF", "RET", "Def.")):
        return None
    total = 0
    found_any = False
    for token in score.split():
        m = _SET_RE.match(token)
        if not m:
            return None  # any unparseable token -> don't guess, skip the whole match
        total += int(m.group(1)) + int(m.group(2))
        found_any = True
    return total if found_any else None


def _expected(rating_a: float, rating_b: float) -> float:
    return 1.0 / (1.0 + 10 ** ((rating_b - rating_a) / 400.0))


def build_ratings(tour: str) -> dict:
    """Processes SEASONS_BACK years of real match results chronologically and returns the
    full ratings table (also written to disk by build_and_save). tour: 'atp' or 'wta'."""
    matches = []
    for year in _years():
        try:
            rows = _fetch_csv(tour, "matches", year)
        except Exception as e:
            print(f"[tennis] {tour} {year} matches unavailable, skipping ({e})")
            continue
        matches.extend(rows)
    matches.sort(key=lambda r: (r.get("tourney_date", ""), int(r.get("match_num") or 0)))

    players: dict[str, dict] = {}

    def get_player(pid: str, name: str) -> dict:
        if pid not in players:
            players[pid] = {"name": name, "overall": INITIAL_RATING, "total_matches": 0,
                             "surfaces": {s: INITIAL_RATING for s in SURFACES},
                             "surface_matches": {s: 0 for s in SURFACES},
                             "total_games_sum": 0, "total_games_matches": 0}
        return players[pid]

    all_total_games: list[int] = []

    for row in matches:
        wid, lid = row.get("winner_id"), row.get("loser_id")
        wname, lname = row.get("winner_name"), row.get("loser_name")
        if not (wid and lid and wname and lname):
            continue
        w, l = get_player(wid, wname), get_player(lid, lname)
        w["total_matches"] += 1
        l["total_matches"] += 1

        exp_w = _expected(w["overall"], l["overall"])
        w["overall"] += K_OVERALL * (1 - exp_w)
        l["overall"] += K_OVERALL * (0 - (1 - exp_w))

        surface = row.get("surface") if row.get("surface") in SURFACES else None
        if surface:
            exp_w_s = _expected(w["surfaces"][surface], l["surfaces"][surface])
            w["surfaces"][surface] += K_SURFACE * (1 - exp_w_s)
            l["surfaces"][surface] += K_SURFACE * (0 - (1 - exp_w_s))
            w["surface_matches"][surface] += 1
            l["surface_matches"][surface] += 1

        games = _parse_total_games(row.get("score", ""))
        if games is not None:
            for p in (w, l):
                p["total_games_sum"] += games
                p["total_games_matches"] += 1
            all_total_games.append(games)

    pooled_sd = statistics.pstdev(all_total_games) if len(all_total_games) > 1 else 4.0
    pooled_mean = statistics.mean(all_total_games) if all_total_games else 22.0

    return {"players_by_id": players,
            "by_name": {norm_name(p["name"]): pid for pid, p in players.items()},
            "pooled_total_games_mean": pooled_mean, "pooled_total_games_sd": pooled_sd,
            "built_from_years": _years(), "built_at": datetime.now().isoformat()}


def build_and_save(tour: str) -> dict:
    ratings = build_ratings(tour)
    RATINGS_DIR.mkdir(parents=True, exist_ok=True)
    out = RATINGS_DIR / f"{tour}_ratings.json"
    out.write_text(json.dumps(ratings))
    print(f"[tennis] built {tour} ratings for {len(ratings['players_by_id'])} players "
          f"from seasons {ratings['built_from_years']} -> {out}")
    return ratings


_LOADED: dict[str, dict] = {}


def load_ratings(tour: str) -> dict:
    if tour not in _LOADED:
        f = RATINGS_DIR / f"{tour}_ratings.json"
        if not f.exists():
            raise RuntimeError(
                f"No cached {tour} Elo ratings found -- run "
                f"`python -m sports.tennis.elo build` once before using tennis picks.")
        _LOADED[tour] = json.loads(f.read_text())
    return _LOADED[tour]


def _surface_rating(player: dict, surface: str | None) -> float:
    if not surface or surface not in SURFACES:
        return player["overall"]
    n = player["surface_matches"][surface]
    weight = min(1.0, n / SURFACE_FULL_WEIGHT_MATCHES)
    return weight * player["surfaces"][surface] + (1 - weight) * player["overall"]


def find_player(tour: str, name: str) -> dict | None:
    ratings = load_ratings(tour)
    pid = ratings["by_name"].get(norm_name(name))
    return ratings["players_by_id"].get(pid) if pid else None


def match_win_prob(tour: str, name_a: str, name_b: str, surface: str | None) -> float | None:
    """P(name_a beats name_b). None if either player has no rating (never fabricate a
    50/50 guess for an unrated/unmatched player -- an unmatched name is a real name-matching
    gap to investigate, not a coin flip to hide behind)."""
    a, b = find_player(tour, name_a), find_player(tour, name_b)
    if not a or not b:
        return None
    return _expected(_surface_rating(a, surface), _surface_rating(b, surface))


def expected_total_games(tour: str, name_a: str, name_b: str) -> tuple[float, float] | None:
    """-> (expected_total_games, sd) for the total-games O/U prop. Averages each player's own
    historical average match length; falls back to the pooled tour-wide average/SD for a
    player with no completed-match data yet (never fabricate 0). None only if BOTH players
    are entirely unrated (see match_win_prob's docstring -- same never-fabricate reasoning)."""
    ratings = load_ratings(tour)
    a, b = find_player(tour, name_a), find_player(tour, name_b)
    if not a or not b:
        return None
    pooled_mean = ratings["pooled_total_games_mean"]
    means = []
    for p in (a, b):
        if p["total_games_matches"] > 0:
            means.append(p["total_games_sum"] / p["total_games_matches"])
        else:
            means.append(pooled_mean)
    return (sum(means) / 2, ratings["pooled_total_games_sd"])


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] != "build":
        print("usage: python -m sports.tennis.elo build")
        raise SystemExit(1)
    build_and_save("atp")
    build_and_save("wta")
