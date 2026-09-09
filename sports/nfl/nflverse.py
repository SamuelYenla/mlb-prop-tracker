"""
nflverse EPA/CPOE data -- real per-play efficiency signal replacing the two permanently-
stubbed matchup/recent-form factors in sports/nfl/core.py (opponent_vuln, recent_form_factor).

Source, live-verified 2026-09-07: nflverse's play-by-play releases
(github.com/nflverse/nflverse-data, "pbp" release tag) are genuinely current -- the 2025
season file is complete (18 REG weeks + playoffs); 2026 doesn't exist yet because the season
hasn't started (Week 1 kicks off 2026-09-10, same fact already in this sport's known-
limitations doc). nflverse's separate pre-aggregated "player_stats" release is STALE, capped
at the 2024 season (confirmed live) -- so this module aggregates the raw play-by-play itself
rather than depending on that convenience file.

ID crosswalk: nflverse's play-by-play keys players by GSIS id (e.g. "00-0033119"), but every
player_id in this codebase is ESPN's numeric athlete id (sourced from espn_api.parse_roster's
`a.get("id")`). nflverse's own `players.csv` release has an `espn_id` column -- cross-checked
live against a real ESPN roster pull (Jacoby Brissett: nflverse espn_id 2578570.0 == ESPN
roster player_id '2578570', exact match) with 3801/3824 (99.4%) coverage among players active
2024+, so this module joins through that column rather than fuzzy name-matching.

common.http_cache.cached_get is JSON-only (calls r.json()/json.dumps) -- can't be reused for
these gzipped CSV files, same reason sports/soccer/injuries.py's RotoWire HTML pull couldn't
reuse it either. _cached_bytes below is a small sibling cache using the identical
mtime-TTL-check skeleton, adapted for bytes instead of text/JSON (established pattern, not a
new one -- see sports/soccer/injuries.py's get_rotowire_injuries_html).

No new dependency: pandas>=2.0 is already pinned and reads .csv.gz natively via the stdlib
gzip module -- pyarrow/fastparquet (needed only for nflverse's parquet releases, which this
module deliberately avoids) are NOT required.

Bucketing (opponent_vuln/recent_form_factor in core.py) uses a z-score against the league's
OWN observed defense-EPA-allowed standard deviation for that category, computed from the same
live pull rather than a hardcoded absolute threshold -- self-calibrating the same way Soccer
HUB's tiers are calibrated against that model's own computed baseline output, not guessed.
"""
from __future__ import annotations

import io
import os
import time
from pathlib import Path

import pandas as pd
import requests

CACHE_DIR = Path(os.environ.get("NFL_CACHE_DIR", ".cache"))
_PBP_TTL_SEC = 21600  # 6h -- nflverse updates nightly in-season, no need to refetch more often
_PLAYERS_TTL_SEC = 86400  # 24h -- id crosswalk barely changes

PBP_URL = "https://github.com/nflverse/nflverse-data/releases/download/pbp/play_by_play_{season}.csv.gz"
PLAYERS_URL = "https://github.com/nflverse/nflverse-data/releases/download/players/players.csv"

PBP_COLUMNS = ["season", "week", "season_type", "posteam", "defteam", "play_type", "epa",
               "passer_player_id", "rusher_player_id", "receiver_player_id"]


def _cached_bytes(url: str, cache_key: str, ttl_sec: int) -> bytes | None:
    """Small binary disk cache -- same mtime-TTL-check skeleton as
    sports/soccer/injuries.py's get_rotowire_injuries_html, adapted for bytes. Returns None
    (not raise) on a 404 -- a missing season file is a normal, expected state (the season
    hasn't started yet), not a fetch failure."""
    f = CACHE_DIR / f"{cache_key}.bin"
    if f.exists() and (time.time() - f.stat().st_mtime) < ttl_sec:
        return f.read_bytes()
    r = requests.get(url, timeout=60)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    CACHE_DIR.mkdir(exist_ok=True)
    f.write_bytes(r.content)
    return r.content


def _load_pbp(season: int) -> pd.DataFrame | None:
    data = _cached_bytes(PBP_URL.format(season=season), f"nflverse_pbp_{season}", _PBP_TTL_SEC)
    if data is None:
        return None
    df = pd.read_csv(io.BytesIO(data), compression="gzip", low_memory=False, usecols=PBP_COLUMNS)
    return df[df["season_type"] == "REG"]  # regular season only -- playoffs skew small-sample rates


def _load_players_crosswalk() -> dict[str, str]:
    """gsis_id -> espn_id (as a string, matching player_id's format elsewhere in this
    codebase), dropping rows with no espn_id (see module docstring's coverage figure)."""
    data = _cached_bytes(PLAYERS_URL, "nflverse_players", _PLAYERS_TTL_SEC)
    if data is None:
        return {}
    df = pd.read_csv(io.BytesIO(data), usecols=["gsis_id", "espn_id"], low_memory=False)
    df = df.dropna(subset=["espn_id", "gsis_id"])
    return {row.gsis_id: str(int(row.espn_id)) for row in df.itertuples()}


def get_epa_context(season: int) -> dict:
    """Single entry point -- loads and parses the season's play-by-play ONCE and returns
    every EPA view sports/nfl/checklist.py's Bundle needs:

        {"league_avg": {"passing": float, "rushing": float, "receiving": float},
         "defense_std": {...same 3 keys...},   # league-wide std of defense EPA allowed --
                                                # the z-score unit both new core.py factors use
         "defense": {team_abbr: {...same 3 keys...}},   # EPA/play ALLOWED, season-to-date
         "player_weekly": {espn_id: [{"week": int, "passing": float|None,
                                       "rushing": float|None, "receiving": float|None}, ...]}}

    Returns {} entirely (every sub-dict empty) if the season's play-by-play isn't published
    yet -- e.g. before Week 1 -- which sports/nfl/checklist.py treats as "stay neutral," not
    an error (this is an enrichment source, not the injury gate; degrading to neutral is not
    the same failure class as hard rule 6's "no data from any source" for injuries).

    "receiving" reuses the same pass-play rows as "passing" at the LEAGUE/DEFENSE level on
    purpose -- a defense's pass-coverage vulnerability is one real number whether you're
    evaluating the opposing QB or the opposing WR on those same plays. At the PLAYER level,
    passing/rushing/receiving are computed separately per player (a QB's own passing EPA is
    not the same number as a specific receiver's receiving EPA on the same plays).
    """
    df = _load_pbp(season)
    if df is None or df.empty:
        return {"league_avg": {}, "defense_std": {}, "defense": {}, "player_weekly": {}}
    return aggregate_epa(df, _load_players_crosswalk())


def aggregate_epa(df: pd.DataFrame, crosswalk: dict[str, str]) -> dict:
    """Pure aggregation step, split out from get_epa_context so it's testable with a small
    hand-built DataFrame -- no network, no cache -- same parse_*/get_* separation this
    codebase already uses everywhere else (e.g. espn_api.parse_schedule vs get_schedule).
    `df` must already be regular-season-filtered play-by-play rows with PBP_COLUMNS;
    `crosswalk` is a gsis_id -> espn_id dict (see _load_players_crosswalk)."""
    pass_rows = df[df["play_type"] == "pass"]
    run_rows = df[df["play_type"] == "run"]

    league_avg: dict = {}
    defense_std: dict = {}
    defense: dict[str, dict] = {}
    for rows, keys in ((pass_rows, ("passing", "receiving")), (run_rows, ("rushing",))):
        if rows.empty:
            continue
        league_mean = float(rows["epa"].mean())
        by_def = rows.groupby("defteam")["epa"].mean()
        std = float(by_def.std())
        for k in keys:
            league_avg[k] = league_mean
            defense_std[k] = std
        for team, val in by_def.items():
            d = defense.setdefault(team, {})
            for k in keys:
                d[k] = float(val)

    per_player_week: dict[tuple[str, int], dict] = {}
    if crosswalk:
        def _accumulate(rows, id_col, category):
            sub = rows.dropna(subset=[id_col])
            if sub.empty:
                return
            for (gsis_id, week), val in sub.groupby([id_col, "week"])["epa"].mean().items():
                espn_id = crosswalk.get(gsis_id)
                if not espn_id:
                    continue
                per_player_week.setdefault((espn_id, week), {})[category] = float(val)

        _accumulate(pass_rows, "passer_player_id", "passing")
        _accumulate(run_rows, "rusher_player_id", "rushing")
        _accumulate(pass_rows, "receiver_player_id", "receiving")

    player_weekly: dict[str, list[dict]] = {}
    for (espn_id, week), vals in per_player_week.items():
        row = {"week": int(week), "passing": vals.get("passing"), "rushing": vals.get("rushing"),
               "receiving": vals.get("receiving")}
        player_weekly.setdefault(espn_id, []).append(row)
    for rows in player_weekly.values():
        rows.sort(key=lambda r: r["week"])

    return {"league_avg": league_avg, "defense_std": defense_std, "defense": defense,
            "player_weekly": player_weekly}
