"""
Baseball Savant / Statcast -- unlocks Lasers and Moonshots.

FanDuel definitions (verified during original research):
  Laser    = home run with exit velocity >= 105 mph
  Moonshot = home run with distance     >= 400 ft

Rather than model these from averages, we pull each tracked hitter's actual batted-ball
events for the season from the Statcast search CSV endpoint, filter to events == 'home_run',
and compute the EMPIRICAL share of their homers that met each threshold. Then:

  P(Laser)    = P(HR) * share_of_HRs_105plus
  P(Moonshot) = P(HR) * share_of_HRs_400plus

That is grounded in what the player has actually done this year, not a guess. Small
samples are flagged: with fewer than 8 HR on the season, the share is unreliable and
the runner marks the pick "low sample" rather than trusting it.

Endpoint shape (documented Savant CSV search, batter-level, season-filtered, details view):
  https://baseballsavant.mlb.com/statcast_search/csv?all=true&player_type=batter
      &hfSea=<season>|&batters_lookup[]=<mlbam_id>&type=details&min_pitches=0
Columns used: events, launch_speed, hit_distance_sc, game_date
This is the module most likely to need a parameter tweak on first live run -- Savant's
query string is finicky. The parser is exercised offline against a fixture CSV.
"""
from __future__ import annotations

import os
import time
from io import StringIO
from pathlib import Path

import pandas as pd
import requests

SAVANT_CSV = "https://baseballsavant.mlb.com/statcast_search/csv"
CACHE_DIR = Path(os.environ.get("MLB_CACHE_DIR", ".cache"))
_UA = {"User-Agent": "mlb-prop-tracker/1.0 (personal research tool; one pull per player per day)"}

LASER_EV = 105.0
MOONSHOT_FT = 400.0
MIN_HR_SAMPLE = 8


def fetch_player_events_csv(mlbam_id: int, season: int) -> str:
    CACHE_DIR.mkdir(exist_ok=True)
    f = CACHE_DIR / f"savant_{mlbam_id}_{season}.csv"
    if f.exists() and time.time() - f.stat().st_mtime < 6 * 3600:
        return f.read_text()
    params = {
        "all": "true", "player_type": "batter", "hfSea": f"{season}|",
        "batters_lookup[]": mlbam_id, "type": "details", "min_pitches": 0,
        "group_by": "name", "sort_col": "pitches", "sort_order": "desc",
    }
    r = requests.get(SAVANT_CSV, params=params, headers=_UA, timeout=60)
    r.raise_for_status()
    f.write_text(r.text)
    time.sleep(1.0)  # be polite; Savant rate-limits aggressive pulls
    return r.text


def parse_hr_profile(csv_text: str) -> dict:
    """
    -> {hr_count, laser_share, moonshot_share, avg_hr_ev, avg_hr_dist, low_sample}
    Works on any CSV that has events/launch_speed/hit_distance_sc columns.
    """
    if not csv_text or not csv_text.strip():
        return {"hr_count": 0, "laser_share": None, "moonshot_share": None,
                "avg_hr_ev": None, "avg_hr_dist": None, "low_sample": True}
    df = pd.read_csv(StringIO(csv_text))
    cols = {c.lower(): c for c in df.columns}
    ev_c = cols.get("launch_speed")
    dist_c = cols.get("hit_distance_sc")
    events_c = cols.get("events")
    if not (events_c and ev_c and dist_c):
        return {"hr_count": 0, "laser_share": None, "moonshot_share": None,
                "avg_hr_ev": None, "avg_hr_dist": None, "low_sample": True,
                "error": f"missing columns; have {list(df.columns)[:10]}"}
    hr = df[df[events_c].astype(str).str.lower() == "home_run"].copy()
    hr[ev_c] = pd.to_numeric(hr[ev_c], errors="coerce")
    hr[dist_c] = pd.to_numeric(hr[dist_c], errors="coerce")
    n = len(hr)
    if n == 0:
        return {"hr_count": 0, "laser_share": None, "moonshot_share": None,
                "avg_hr_ev": None, "avg_hr_dist": None, "low_sample": True}
    ev_known = hr[ev_c].dropna()
    dist_known = hr[dist_c].dropna()
    return {
        "hr_count": int(n),
        "laser_share": float((ev_known >= LASER_EV).mean()) if len(ev_known) else None,
        "moonshot_share": float((dist_known >= MOONSHOT_FT).mean()) if len(dist_known) else None,
        "avg_hr_ev": float(ev_known.mean()) if len(ev_known) else None,
        "avg_hr_dist": float(dist_known.mean()) if len(dist_known) else None,
        "low_sample": n < MIN_HR_SAMPLE,
    }


def get_hr_profile(mlbam_id: int, season: int) -> dict:
    try:
        return parse_hr_profile(fetch_player_events_csv(mlbam_id, season))
    except Exception as e:
        return {"hr_count": 0, "laser_share": None, "moonshot_share": None,
                "avg_hr_ev": None, "avg_hr_dist": None, "low_sample": True, "error": str(e)}
