import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

import boto3

from mlb_parks import MLB_PARKS, ROOF_FIXED_DOME

secretsmanager = boto3.client("secretsmanager")
s3 = boto3.client("s3")
cloudwatch = boto3.client("cloudwatch")

ANTHROPIC_SECRET_ARN = os.environ["ANTHROPIC_SECRET_ARN"]
OUTPUT_BUCKET = os.environ["OUTPUT_BUCKET"]
# SPORTS_DATA_SECRET_ARN is still provisioned (see secrets.tf) but unused
# below — nothing wired up yet needs a key. It's there for whenever a
# keyed source gets added, e.g. a paid Statcast vendor.

MLB_BASE = "https://statsapi.mlb.com/api/v1"
NWS_BASE = "https://api.weather.gov"
# NWS asks that requests identify the app + a contact — swap this for
# something real before this runs unattended.
NWS_USER_AGENT = "(playbook-guy-lambda, replace-with-your-email@example.com)"


def _get_secret(secret_arn):
    return secretsmanager.get_secret_value(SecretId=secret_arn)["SecretString"]


def _http_get_json(url, headers, retries=2):
    req = urllib.request.Request(url, headers=headers)
    last_error = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError) as exc:
            last_error = exc
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
    raise last_error


def _mlb_get(path, params, retries=2):
    """GET against the free, unofficial MLB Stats API. No key required.

    This is an undocumented API — field names below match what the
    open-source community (MLB-StatsAPI, Public-MLB-API) has relied on
    for years, and the parsing here has been checked against mocked
    responses matching that shape, not a live call. Worth a quick
    manual diff against a real response if numbers ever look off.
    """
    url = MLB_BASE + path + "?" + urllib.parse.urlencode(params)
    return _http_get_json(url, {"User-Agent": "playbook-guy/1.0"}, retries)


def _nws_get(path_or_url, retries=2):
    """GET against the National Weather Service API. Free, no key,
    official US government source — but US coverage only, so this
    returns nothing useful for Toronto's Rogers Centre.
    """
    url = path_or_url if path_or_url.startswith("http") else NWS_BASE + path_or_url
    return _http_get_json(
        url, {"User-Agent": NWS_USER_AGENT, "Accept": "application/geo+json"}, retries
    )


def _batch_season_stats(person_ids, group):
    """Season stats for many players in a handful of calls instead of
    one per player — a full slate's active rosters run 300+ players.
    """
    stats = {}
    ids = [str(pid) for pid in person_ids if pid]
    if not ids:
        return stats
    for i in range(0, len(ids), 50):  # ~50/call is comfortable in practice, not a documented hard limit
        chunk = ids[i : i + 50]
        data = _mlb_get(
            "/people",
            {
                "personIds": ",".join(chunk),
                "hydrate": f"stats(group=[{group}],type=[season])",
            },
        )
        for person in data.get("people", []):
            splits = []
            for stat_block in person.get("stats", []):
                splits.extend(stat_block.get("splits", []))
            stats[person.get("id")] = splits[0].get("stat", {}) if splits else {}
    return stats


def _parse_wind_mph(wind_speed_str):
    """NWS reports wind as a string — '5 mph' or a range like '10 to
    15 mph'. A range is averaged rather than taking either end.
    """
    if not wind_speed_str:
        return None
    nums = [int(n) for n in re.findall(r"\d+", wind_speed_str)]
    return sum(nums) / len(nums) if nums else None


def _closest_period(periods, game_dt):
    if not periods or not game_dt:
        return None

    def _delta(period):
        try:
            start = datetime.fromisoformat(period["startTime"])
        except (KeyError, ValueError):
            return float("inf")
        return abs((start - game_dt).total_seconds())

    return min(periods, key=_delta)


def get_weather(lat, lon, game_dt):
    """Hourly NWS forecast closest to first pitch."""
    points = _nws_get(f"/points/{lat},{lon}")
    hourly_url = points.get("properties", {}).get("forecastHourly")
    if not hourly_url:
        return None
    periods = _nws_get(hourly_url).get("properties", {}).get("periods", [])
    period = _closest_period(periods, game_dt)
    if not period:
        return None
    return {
        "temperature_f": period.get("temperature"),
        "wind_mph": _parse_wind_mph(period.get("windSpeed")),
        "wind_direction": period.get("windDirection"),
        "forecast_time": period.get("startTime"),
    }


def get_park_context(team_id, game_dt):
    """Roof type, HR park factor (where known), and weather (where it
    applies) for a team's home venue. Wind direction is left as a raw
    compass string ('SW', 'NNE', ...) rather than pre-classified as
    'blowing out' or 'blowing in' — that judgment depends on each
    park's orientation and belongs in score_picks' reasoning, not
    baked into the data pull.
    """
    park = MLB_PARKS.get(team_id)
    if not park:
        return None
    context = {
        "venue": park["venue"],
        "roof": park["roof"],
        "park_factor_hr": park["park_factor_hr"],
        "weather": None,
    }
    if park["roof"] != ROOF_FIXED_DOME and park["lat"] is not None:
        try:
            context["weather"] = get_weather(park["lat"], park["lon"], game_dt)
        except (urllib.error.URLError, TimeoutError):
            context["weather"] = None  # one venue's forecast failing shouldn't fail the whole run
    return context


def pull_slate_data(today):
    """Today's games (with park/weather context), probable pitchers,
    and each team's active-roster hitters with season stats —
    everything score_picks needs.

    Active roster = who's actually eligible to play today, which
    filters out IL/optioned/restricted/suspended players. It will NOT
    catch a same-day scratch (a healthy-looking active player who sits
    a few hours before first pitch) — that still needs the existing
    injury-verification pass on top of this, not a replacement for it.

    Also note the obvious: at 6am, lineups aren't posted. This works
    off probable pitchers and season-to-date stats, not confirmed
    batting order.
    """
    schedule = _mlb_get(
        "/schedule", {"sportId": 1, "date": today, "hydrate": "team,probablePitcher"}
    )

    games = []
    team_ids = set()
    for date_block in schedule.get("dates", []):
        for game in date_block.get("games", []):
            teams = game.get("teams", {})
            away = teams.get("away", {})
            home = teams.get("home", {})
            home_team_id = home.get("team", {}).get("id")

            game_dt = None
            raw_game_date = game.get("gameDate")
            if raw_game_date:
                try:
                    game_dt = datetime.fromisoformat(raw_game_date.replace("Z", "+00:00"))
                except ValueError:
                    game_dt = None

            games.append(
                {
                    "game_pk": game.get("gamePk"),
                    "game_datetime": raw_game_date,
                    "venue": game.get("venue", {}).get("name"),
                    "away_team_id": away.get("team", {}).get("id"),
                    "away_team_name": away.get("team", {}).get("name"),
                    "away_probable_pitcher": away.get("probablePitcher", {}),
                    "home_team_id": home_team_id,
                    "home_team_name": home.get("team", {}).get("name"),
                    "home_probable_pitcher": home.get("probablePitcher", {}),
                    "park_context": get_park_context(home_team_id, game_dt),
                }
            )
            team_ids.add(away.get("team", {}).get("id"))
            team_ids.add(home_team_id)
    team_ids.discard(None)

    hitters_by_team = {}
    pitcher_ids = set()
    for tid in team_ids:
        roster = _mlb_get(f"/teams/{tid}/roster", {"rosterType": "active"})
        players = []
        for entry in roster.get("roster", []):
            person = entry.get("person", {})
            position = entry.get("position", {}).get("abbreviation", "")
            if position == "P":
                pitcher_ids.add(person.get("id"))
                continue
            players.append({"id": person.get("id"), "name": person.get("fullName")})
        hitters_by_team[tid] = players

    for g in games:
        for side in ("away_probable_pitcher", "home_probable_pitcher"):
            pid = g[side].get("id")
            if pid:
                pitcher_ids.add(pid)

    all_hitter_ids = [
        p["id"] for players in hitters_by_team.values() for p in players if p["id"]
    ]

    return {
        "date": today,
        "games": games,
        "hitters_by_team": hitters_by_team,
        "hitting_stats": _batch_season_stats(all_hitter_ids, "hitting"),
        "pitching_stats": _batch_season_stats(list(pitcher_ids), "pitching"),
    }


def score_picks(anthropic_api_key, slate_data):
    """Run the same scoring rules your Claude Code project already uses.

    slate_data is real (see pull_slate_data above):
      - games: list of {game_pk, game_datetime, venue,
        {away,home}_team_id/_name, {away,home}_probable_pitcher:
        {id, fullName}, park_context}
      - park_context: {venue, roof, park_factor_hr, weather} or None.
        park_factor_hr is None for parks not yet filled in (see
        mlb_parks.py). weather is None for fixed-dome parks, for
        venues outside NWS coverage (Rogers Centre), or if the
        forecast call failed — treat None as "no signal," not neutral
        or zero. weather, when present: {temperature_f, wind_mph,
        wind_direction (raw compass string), forecast_time}
      - hitters_by_team: {team_id: [{id, name}, ...]}
      - hitting_stats / pitching_stats: {person_id: {season stat
        dict}}, e.g. hitting_stats[646240] -> {"avg": ".282",
        "homeRuns": 32, ...}. Empty {} means no season stats yet
        (rookie, tiny sample) — treat as "insufficient sample," not
        zero.

    Statcast-derived rate metrics (Barrel%, Hard Hit%, xSLG, xBA,
    HR/FB) are NOT in slate_data — Baseball Savant has no official
    API and the reliable path (season-long Custom Leaderboard export)
    is a separate, not-yet-built piece. Don't assume those fields
    exist here.

    TODO: call the Anthropic Messages API with the Consider/Strong Play
    bar, injury verification, category grouping, and the 1-2 leg parlay
    cap — the same system prompt, just invoked programmatically instead
    of in a chat turn.
    """
    raise NotImplementedError


def lambda_handler(event, context):
    anthropic_api_key = _get_secret(ANTHROPIC_SECRET_ARN)

    today = time.strftime("%Y-%m-%d")
    slate_data = pull_slate_data(today)
    picks = score_picks(anthropic_api_key, slate_data)

    key = f"picks/{today}.json"
    s3.put_object(
        Bucket=OUTPUT_BUCKET,
        Key=key,
        Body=json.dumps(picks, indent=2),
        ContentType="application/json",
    )

    # Publishes even when picks is empty — a real zero is different
    # from never having run at all, and the zero-picks alarm cares
    # about that distinction.
    cloudwatch.put_metric_data(
        Namespace="PlaybookGuy",
        MetricData=[
            {"MetricName": "PicksProduced", "Value": len(picks), "Unit": "Count"}
        ],
    )

    return {"status": "ok", "picks_produced": len(picks), "s3_key": key}
