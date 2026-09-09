"""Weather via Open-Meteo (api.open-meteo.com) -- free, no key, wind speed and direction.

Converts conditions at game time into the checklist's -1 / 0 / +1 factor:
  +1  hot (>=85F) or wind blowing out >=10 mph
  -1  cool (<=58F) or wind blowing in >=10 mph
   0  otherwise, and ALWAYS 0 for dome / likely-closed retractable roofs

Sport-agnostic: takes a venue dict ({name, lat, lon, roof, cf_bearing}) rather than
looking up a team table itself, so each sport supplies its own venue data. `cf_bearing`
(compass bearing from home plate/scrimmage toward the "out" direction) is optional -- a
sport without a bearing table just gets the wind-direction bonus skipped, not a crash.
"""
from __future__ import annotations

from datetime import datetime, timezone

import requests

OM_URL = "https://api.open-meteo.com/v1/forecast"


def fetch_hourly(lat: float, lon: float) -> dict:
    r = requests.get(OM_URL, params={
        "latitude": lat, "longitude": lon,
        "hourly": "temperature_2m,wind_speed_10m,wind_direction_10m,precipitation_probability",
        "temperature_unit": "fahrenheit", "wind_speed_unit": "mph", "timezone": "auto", "forecast_days": 2,
    }, timeout=30)
    r.raise_for_status()
    return r.json()


def parse_at_time(payload: dict, target_iso_local: str) -> dict:
    """Pick the hourly row closest to target local time ('YYYY-MM-DDTHH:MM')."""
    h = payload.get("hourly", {})
    times = h.get("time", [])
    if not times:
        return {}
    target = datetime.fromisoformat(target_iso_local[:16])
    best_i, best_d = 0, None
    for i, t in enumerate(times):
        d = abs((datetime.fromisoformat(t[:16]) - target).total_seconds())
        if best_d is None or d < best_d:
            best_i, best_d = i, d
    return {
        "time": times[best_i],
        "temp_f": h.get("temperature_2m", [None])[best_i],
        "wind_mph": h.get("wind_speed_10m", [None])[best_i],
        "wind_dir_deg": h.get("wind_direction_10m", [None])[best_i],
        "precip_pct": h.get("precipitation_probability", [None])[best_i],
    }


def _angle_diff(a: float, b: float) -> float:
    d = abs((a - b) % 360)
    return min(d, 360 - d)


def weather_factor(venue: dict, conditions: dict) -> tuple[int, str]:
    """-> (-1|0|+1, human note). Roofed venues are neutral regardless of forecast."""
    if venue["roof"] in ("dome", "retractable"):
        return 0, f"{venue['name']}: {venue['roof']} roof -- weather treated as neutral"
    if not conditions:
        return 0, "no forecast available -- weather left neutral"
    temp = conditions.get("temp_f")
    wind = conditions.get("wind_mph") or 0
    wdir = conditions.get("wind_dir_deg")
    precip = conditions.get("precip_pct")
    cf_bearing = venue.get("cf_bearing")
    notes = []
    score = 0
    if temp is not None:
        notes.append(f"{temp:.0f}F")
        if temp >= 85:
            score += 1
        elif temp <= 58:
            score -= 1
    if wdir is not None and wind >= 10 and cf_bearing is not None:
        # wind_direction is where wind comes FROM; blowing toward the bearing means it comes FROM the opposite
        from_bearing = wdir
        toward = (from_bearing + 180) % 360
        if _angle_diff(toward, cf_bearing) <= 45:
            score += 1
            notes.append(f"wind {wind:.0f} mph blowing OUT")
        elif _angle_diff(from_bearing, cf_bearing) <= 45:
            score -= 1
            notes.append(f"wind {wind:.0f} mph blowing IN")
        else:
            notes.append(f"crosswind {wind:.0f} mph")
    elif wind:
        notes.append(f"wind {wind:.0f} mph (light)")
    if precip is not None and precip >= 50:
        notes.append(f"{precip:.0f}% precip -- delay risk")
    score = max(-1, min(1, score))
    return score, f"{venue['name']}: " + ", ".join(notes)


def get_weather_factor(venue: dict, game_time_utc_iso: str | None) -> tuple[int, str, dict]:
    if venue["roof"] in ("dome", "retractable"):
        f, note = weather_factor(venue, {})
        return f, note, {}
    payload = fetch_hourly(venue["lat"], venue["lon"])
    # Open-Meteo returns local times when timezone=auto; convert game UTC -> that local zone by offset
    target = None
    if game_time_utc_iso:
        try:
            utc = datetime.fromisoformat(game_time_utc_iso.replace("Z", "+00:00")).astimezone(timezone.utc)
            offset_s = payload.get("utc_offset_seconds", 0)
            local = utc.timestamp() + offset_s
            target = datetime.utcfromtimestamp(local).strftime("%Y-%m-%dT%H:%M")
        except Exception:
            target = None
    cond = parse_at_time(payload, target) if target else parse_at_time(payload, payload["hourly"]["time"][0])
    f, note = weather_factor(venue, cond)
    return f, note, cond
