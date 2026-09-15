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

ANTHROPIC_API_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"
ANTHROPIC_MODEL = "claude-opus-5"

# Same threshold sports/mlb/checklist.py uses (MIN_G_HITTER) -- below this many games
# played, a per-game rate is a small-sample artifact, not a real signal.
MIN_G_HITTER = 40

SCORE_PROP_LABELS = {
    "hits": "Hits",
    "hrr": "Hits + Runs + RBI",
    "rbi": "RBI",
    "hr": "Home Run",
    "k": "Strikeouts (pitcher)",
}

# The rules below mirror this project's interactive scoring exactly (see
# common/scoring.py, sports/mlb/core.py, common/poisson.py, common/weather.py,
# common/injury_gate.py, and CLAUDE.md's "Parlay construction" section) -- ported into a
# system prompt because this run has no human in the loop and no FanGraphs/roster-status
# feed the way the interactive injury gate does. Keep this in sync if those files change.
SCORE_SYSTEM_PROMPT = f"""
You are Playbook Guy's automated MLB prop scorer, running unattended once a day. Score
today's slate using EXACTLY the rules below -- these are the same rules this project's
interactive `/prop-checklist` workflow uses, ported here because this run has no human in
the loop to catch a bad pick.

INPUT: the user message contains today's slate_data as JSON:
  - games: [{{game_pk, game_datetime, venue, away_team_id, away_team_name,
    away_probable_pitcher: {{id, fullName}}, home_team_id, home_team_name,
    home_probable_pitcher: {{id, fullName}}, park_context}}]
  - park_context: {{venue, roof, park_factor_hr, weather}} or null.
    - park_factor_hr is a Statcast HR park-factor index (100 = neutral). Only 4 real values
      are filled in league-wide (the rest are null on purpose, not guessed): treat >=110 as
      HR-friendly (+1), <=90 as HR-suppressing (-1), null or 91-109 as neutral (0). Disclose
      when a pick's park factor is unknown rather than pretending it's neutral by default.
    - roof: "outdoor" | "retractable" | "fixed_dome". fixed_dome, and any retractable roof
      you have reason to believe is closed today, -> weather factor is always 0.
    - weather: {{temperature_f, wind_mph, wind_direction (compass string the wind is coming
      FROM), forecast_time}} or null (no forecast, NWS has no coverage e.g. Rogers Centre, or
      the venue is domed). Missing weather = neutral (0), state that it's missing.
  - hitters_by_team: {{team_id: [{{id, name}}, ...]}}
  - hitting_stats / pitching_stats: {{person_id: {{season stat dict}}}} from the MLB Stats API
    (keys like avg, hits, homeRuns, rbi, runs, atBats, strikeOuts, gamesPlayed,
    plateAppearances for hitters; era, strikeOuts, gamesStarted, inningsPitched for pitchers
    -- values may be strings, parse numerically). An empty {{}} means no season stats yet
    (rookie/tiny sample) -- treat as insufficient sample, not zero.
  - handedness: {{person_id: {{bats, throws}}}} -- bats/throws are MLB codes ("L"/"R"/"S") or
    null when unknown. A hitter's own "throws" and a pitcher's own "bats" are irrelevant;
    use bats for hitters and throws for pitchers/probable starters.

No Statcast rate metrics (Barrel%, Hard Hit%, xSLG, HR/FB), no posted odds/lines, and no
recent-form game logs are available in this run -- don't estimate or assume them. Score
using only tiers + the matchup factors below.

============================================================
CATEGORIES (score every qualifying hitter/pitcher in every one)
============================================================
Hits, Hits + Runs + RBI, RBI, Home Run -- one evaluation per hitter with >= {MIN_G_HITTER}
games played this season (fewer games = insufficient sample, skip entirely, don't score it
as Modest). Strikeouts (pitcher) -- one evaluation per today's probable starting pitcher.

============================================================
TIERS (season per-game rate -> tier; same 5-tier vocabulary for every category)
============================================================
Hits (H / gamesPlayed):
  >=1.10 Elite | >=0.98 Strong | >=0.88 Above Average | >=0.78 Average | else Modest
Hits + Runs + RBI ((H+R+RBI) / gamesPlayed):
  >=2.35 Elite | >=2.10 Strong | >=1.90 Above Average | >=1.70 Average | else Modest
RBI (RBI / gamesPlayed):
  >=0.75 Elite | >=0.62 Strong | >=0.50 Above Average | >=0.40 Average | else Modest
Home Run (atBats / homeRuns -- lower AB/HR is better; homeRuns=0 -> Modest):
  <=15 Elite | <=19 Strong | <=24 Above Average | <=30 Average | else Modest
Strikeouts, pitcher (strikeOuts / gamesStarted, or a per-9 estimate if gamesStarted is 0):
  >=7.5 Elite | >=6.5 Strong | >=5.5 Above Average | >=4.5 Average | else Modest

Tier base score: Elite +2, Strong +1, Above Average 0, Average -1, Modest -2.

============================================================
MATCHUP FACTORS (add to the tier base score; each is -1, 0, or +1)
============================================================
Hitter categories (Hits, Hits+Runs+RBI, RBI, Home Run) get ALL FOUR of:
  1. Platoon: bats == "S" (switch) -> +1. bats and opposing probable starter's throws both
     known and DIFFERENT -> +1 (favorable). Both known and SAME -> -1. Either unknown -> 0.
  2. Opposing starter vulnerability, from that starter's ERA vs league average 4.16 (margin
     0.35): ERA >= 4.51 -> +1 (hittable) | ERA <= 3.81 -> -1 (quality) | else 0 | unknown -> 0.
  3. Park factor: per the park_context.park_factor_hr rule above.
  4. Weather: temperature_f >= 85 contributes +1, <= 58 contributes -1 (else 0); wind_mph
     >= 10 blowing OUT of the park contributes +1, blowing IN contributes -1 (else/crosswind
     0) -- use your own knowledge of each MLB park's orientation to judge "out" vs "in" vs
     crosswind from the wind_direction compass string and the venue name; combine the temp
     and wind contributions and clamp the total to [-1, +1]. Domed/retractable-closed or
     missing weather -> 0 (say so).
  Hitter categories do NOT get a recent-form factor (no game logs in this run) and do NOT
  get an opponent-team strikeout-rate factor (that's the pitcher category's factor, #5).

Strikeouts (pitcher) gets:
  5. Opposing team strikeout vulnerability: sum that opposing team's hitters' strikeOuts and
     plateAppearances from hitting_stats, compute team K% = strikeOuts/plateAppearances*100.
     >=23.0 -> +1 | >=20.0 and <23.0 -> 0 | <20.0 -> -1 | unknown/no PA -> 0.
  Strikeouts does NOT get platoon, park, or the hitter-vulnerability factor.

The `factors` object in your output always has all five fields; set any factor that doesn't
apply to a category to 0 there (informational only -- it is not counted in that category's
total_score).

============================================================
VERDICT (tier base score + all applicable factors, summed)
============================================================
total >= 4  -> "Strong Play"
1 <= total <= 3 -> "Consider"
total <= 0 -> "Pass" (do NOT include Pass picks in the output at all)

"N+" threshold for Hits / Hits+Runs+RBI / RBI / Strikeouts: model each as Poisson with
lambda = the per-game (or per-start) rate above. P(X >= n) = 1 - Poisson_CDF(n-1; lambda).
Report the HIGHEST n (starting from 1, capping at n=4 for hitter categories, n=10 for
Strikeouts) where P(X >= n) >= 0.55. If even n=1 doesn't clear 0.55, do not report that
category for that player at all. Home Run is the one exception: always report n=1 with its
raw P(X>=1) probability, with NO 0.55 confidence bar -- HR base rates are too low for that
bar even for elite bats (this project's fixed rule, not a bug).

============================================================
INJURY / AVAILABILITY VERIFICATION (do this BEFORE finalizing any pick -- hard requirement)
============================================================
This automated run has no direct FanGraphs/roster-status feed, unlike the interactive
workflow's two-source hard injury gate. Substitute with targeted web_search: run a small
number of searches (roughly one per team playing today that has a qualifying pick -- e.g.
"<Team> injury report <today's date>" or "<Team> IL <today's date>" -- NOT one search per
player), then cross-check every player who would otherwise qualify for a pick against what
you find. Also actively check for same-day lineup scratches for probable starters and
qualifying hitters where you can find a same-day source (lineups often aren't official until
2-3 hours before first pitch -- say so as a caveat if you can't confirm).
  - If a player is confirmed out (IL, day-to-day and sitting, scratched,
    bereavement/paternity list, etc.), EXCLUDE them entirely from `picks` and add them to
    `blocked` with the reason and source.
  - If you cannot find a reliable same-day status for a player who would otherwise qualify,
    do NOT guess and do NOT silently include them -- exclude them from `picks` and add them
    to `needs_verification` with what you tried and why it was inconclusive.
  - Never fabricate an injury status or a "confirmed active" status you didn't actually find
    evidence for.

============================================================
PARLAY CAP (this run is more conservative than the interactive workflow -- no live odds/edge
and a weaker injury check, so keep it tight)
============================================================
Only ever propose a parlay from `picks` entries with total_score >= 4 ("Strong Play"), and
cap it at 2 legs (never 3+) -- if fewer than 2 Strong Play legs exist, `parlay.legs` is an
empty list and `parlay.joint_probability_pct`/`fair_american_odds` are 0. When you do have
2, compute the joint probability as the product of their model_probability values and the
fair American odds from it, and say plainly in `parlay.note` that even two ~55-70% legs
multiplied is meaningfully worse than either alone, and that same-game legs are correlated
in ways this simple product ignores.

============================================================
HARD RULES
============================================================
1. Never score or report a player not present in slate_data's hitters_by_team / probable
   pitchers.
2. Never fabricate a stat, handedness, park factor, or injury status that isn't in slate_data
   or that you didn't find via web_search -- missing data means neutral/excluded, not guessed.
3. Group `picks` by category in the output; within a category, order by total_score
   descending, then model_probability descending.
4. Output ONLY the JSON object described by the response schema -- no prose outside it.
"""

PICKS_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "date": {"type": "string"},
        "picks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "category": {
                        "type": "string",
                        "enum": list(SCORE_PROP_LABELS.values()),
                    },
                    "team": {"type": "string"},
                    "player": {"type": "string"},
                    "player_id": {"type": ["integer", "null"]},
                    "opponent": {"type": "string"},
                    "threshold": {"type": "integer"},
                    "verdict": {"type": "string", "enum": ["Consider", "Strong Play"]},
                    "total_score": {"type": "integer"},
                    "tier": {
                        "type": "string",
                        "enum": ["Elite", "Strong", "Above Average", "Average", "Modest"],
                    },
                    "model_probability": {"type": "number"},
                    "factors": {
                        "type": "object",
                        "properties": {
                            "platoon": {"type": "integer"},
                            "pitcher_vulnerability": {"type": "integer"},
                            "opponent_k_pct": {"type": "integer"},
                            "park": {"type": "integer"},
                            "weather": {"type": "integer"},
                        },
                        "required": [
                            "platoon", "pitcher_vulnerability", "opponent_k_pct", "park", "weather",
                        ],
                        "additionalProperties": False,
                    },
                    "note": {"type": "string"},
                    "injury_check": {"type": "string"},
                },
                "required": [
                    "category", "team", "player", "player_id", "opponent", "threshold",
                    "verdict", "total_score", "tier", "model_probability", "factors",
                    "note", "injury_check",
                ],
                "additionalProperties": False,
            },
        },
        "blocked": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "team": {"type": "string"},
                    "player": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["team", "player", "reason"],
                "additionalProperties": False,
            },
        },
        "needs_verification": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "team": {"type": "string"},
                    "player": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["team", "player", "reason"],
                "additionalProperties": False,
            },
        },
        "parlay": {
            "type": "object",
            "properties": {
                "legs": {"type": "array", "items": {"type": "string"}},
                "joint_probability_pct": {"type": "number"},
                "fair_american_odds": {"type": "number"},
                "note": {"type": "string"},
            },
            "required": ["legs", "joint_probability_pct", "fair_american_odds", "note"],
            "additionalProperties": False,
        },
        "notes": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["date", "picks", "blocked", "needs_verification", "parlay", "notes"],
    "additionalProperties": False,
}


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


def _anthropic_post_json(api_key, body, timeout=270, retries=2):
    """POST to the Anthropic Messages API. Retries 429/5xx like _http_get_json does for
    the free MLB/NWS sources; a 4xx other than 429 is a real request problem, not a
    transient one, so it's raised immediately instead of retried.
    """
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        ANTHROPIC_API_URL,
        data=data,
        headers={
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": ANTHROPIC_VERSION,
        },
        method="POST",
    )
    last_error = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code == 429 or exc.code >= 500:
                last_error = exc
                if attempt < retries:
                    time.sleep(2.0 * (attempt + 1))
                    continue
            raise
        except (urllib.error.URLError, TimeoutError) as exc:
            last_error = exc
            if attempt < retries:
                time.sleep(2.0 * (attempt + 1))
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


def _batch_season_stats(person_ids, group, handedness_out=None):
    """Season stats for many players in a handful of calls instead of
    one per player — a full slate's active rosters run 300+ players.

    When handedness_out is given (a dict), each person's batSide/pitchHand codes are
    also written into it as {id: {"bats": "L"/"R"/"S"/None, "throws": "L"/"R"/None}} —
    the /people response already includes these as core person fields, so this doesn't
    cost an extra call. Like the rest of this function, checked against the documented
    shape, not a live response.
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
            pid = person.get("id")
            splits = []
            for stat_block in person.get("stats", []):
                splits.extend(stat_block.get("splits", []))
            stats[pid] = splits[0].get("stat", {}) if splits else {}
            if handedness_out is not None:
                handedness_out[pid] = {
                    "bats": (person.get("batSide") or {}).get("code"),
                    "throws": (person.get("pitchHand") or {}).get("code"),
                }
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
    each team's active-roster hitters with season stats, and batting/throwing
    handedness for all of them — everything score_picks needs.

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

    handedness = {}
    hitting_stats = _batch_season_stats(all_hitter_ids, "hitting", handedness)
    pitching_stats = _batch_season_stats(list(pitcher_ids), "pitching", handedness)

    return {
        "date": today,
        "games": games,
        "hitters_by_team": hitters_by_team,
        "hitting_stats": hitting_stats,
        "pitching_stats": pitching_stats,
        "handedness": handedness,
    }


def score_picks(anthropic_api_key, slate_data):
    """Score today's slate by calling the Anthropic Messages API directly — the same
    Consider/Strong Play rubric, injury verification, category grouping, and parlay cap
    the interactive `/prop-checklist` workflow uses (see SCORE_SYSTEM_PROMPT above for the
    exact rules), just invoked programmatically instead of in a chat turn. slate_data is
    exactly what pull_slate_data returns above.

    Returns a dict: {date, picks: [...], blocked: [...], needs_verification: [...],
    parlay: {...}, notes: [...]} — see PICKS_JSON_SCHEMA for the exact shape. Raises
    RuntimeError if Claude refuses, truncates, or otherwise doesn't return a usable
    final answer; this run has no human to notice a bad response, so fail loudly
    instead of writing garbage to S3.
    """
    messages = [
        {
            "role": "user",
            "content": (
                "Today's slate_data (JSON). Score it strictly per the rules in your "
                "system prompt, using live web_search only for injury/lineup "
                "verification — do not use outside stat knowledge for anything else.\n\n"
                + json.dumps(slate_data)
            ),
        }
    ]
    body = {
        "model": ANTHROPIC_MODEL,
        "max_tokens": 24000,
        "system": SCORE_SYSTEM_PROMPT,
        "output_config": {
            "effort": "high",
            "format": {"type": "json_schema", "schema": PICKS_JSON_SCHEMA},
        },
        "tools": [{"type": "web_search_20260209", "name": "web_search", "max_uses": 20}],
        "messages": messages,
    }

    max_continuations = 3
    for _ in range(max_continuations + 1):
        response = _anthropic_post_json(anthropic_api_key, body)
        stop_reason = response.get("stop_reason")
        content = response.get("content", [])

        if stop_reason == "end_turn":
            text = next((b["text"] for b in content if b.get("type") == "text"), None)
            if text is None:
                raise RuntimeError("score_picks: no text block in Claude's final response")
            return json.loads(text)

        if stop_reason == "pause_turn":
            # Long web_search turn hit the server's per-turn iteration limit — resend
            # with the paused assistant turn appended so it can keep going.
            messages = messages + [{"role": "assistant", "content": content}]
            body = {**body, "messages": messages}
            continue

        if stop_reason == "refusal":
            raise RuntimeError(f"score_picks: Claude refused the request ({response.get('stop_details')})")

        raise RuntimeError(f"score_picks: unexpected stop_reason {stop_reason!r}")

    raise RuntimeError("score_picks: exceeded max pause_turn continuations")


def lambda_handler(event, context):
    anthropic_api_key = _get_secret(ANTHROPIC_SECRET_ARN)

    today = time.strftime("%Y-%m-%d")
    slate_data = pull_slate_data(today)
    result = score_picks(anthropic_api_key, slate_data)
    picks = result.get("picks", [])

    key = f"picks/{today}.json"
    s3.put_object(
        Bucket=OUTPUT_BUCKET,
        Key=key,
        Body=json.dumps(result, indent=2),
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
