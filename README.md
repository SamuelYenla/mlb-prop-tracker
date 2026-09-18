# Prop Tracker (Claude Code edition)

Decision-support for player props, multi-sport. **MLB** is fully built — Hits, Hits+Runs+RBI, RBI,
Home Run, Laser, Moonshot, and pitcher Strikeouts — with a hard injury gate, live data, posted-line
edge, and Statcast. **NFL** and **CFB** are live too, plugging into the same shared `common/` core
(scoring, injury gate, odds math, weather) that MLB was refactored onto. **Soccer** is a 25-league
"Soccer HUB" (`--sport soccer --league <key>`) with its own goal-expectancy model powering Match
Result, Both Teams to Score, Correct Score, Double Chance, Either Team to Score, Asian
Handicap, and Total Goals Over/Under, plus a real Monte Carlo Same Game Parlay and a
match-level Corners/Goal-Method data pipeline, alongside the usual per-player Goals/Assists/
Shots/Anytime Goalscorer/Either-to-Assist/Either-to-Score-First props -- see CLAUDE.md's
"Soccer HUB" section for the full rundown.
**NHL** is live too — Goals/Assists/Points/Shots on Goal/Blocked Shots/Power Play Points/
Anytime Goalscorer for skaters, Saves for goalies, plus Moneyline and a real structured-field
Goal Method prop (by shot type, not text classification) — the one sport in this build that
deliberately does NOT use ESPN, sourcing schedule/roster/stats straight from NHL.com's own
API instead (a real, verified, better fit for this project — see CLAUDE.md's "NHL — known
limitations" section for why and what's still unverified). **Tennis** (`--sport tennis`)
covers ATP + WTA with two match-level props (Match Winner, Total Games) powered by a real
surface-adjusted Elo rating system, not a raw odds passthrough — see CLAUDE.md's Tennis
section for its real, unusual scope limits (match-level props only, no injury gate exists
for either tour) before trusting a pick.

Built from a claude.ai project where the two biggest sources of error were (1) injured players
slipping through manual research and (2) hand-transcribed stat tables. Both are now handled in code.

## Setup (5 minutes)

```bash
git clone <your repo> && cd mlb-prop-tracker
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
python3 -m pip install -r requirements.txt             # plain `pip` isn't always on PATH
cp .env.example .env                                   # add your ODDS_API_KEY
python -m unittest discover -s tests -t . -p 'test_*.py' -v   # 307 tests, all offline
python check_setup.py                                  # hits every live MLB source once, reports OK/FAIL + Odds quota
python run_checklist.py --offline --props hits hrr hr laser moonshot k --odds --statcast --form
python -m sports.tennis.elo build                       # one-time: builds cached Elo ratings for Tennis (see below)
```

Optional: install LibreOffice for pre-computed formula validation in the Excel builders
(`build/recalc.py` skips gracefully without it — Excel computes the formulas on open).

## First live run — this is the integration test

The fetch layer (`sports/mlb/`) was written against each API's documented response shape and every
parser is exercised against fixtures modeled on real responses — but it was **not live-tested** (the
build environment had no outbound network). Expect to touch one or two `parse_*` functions on day one.

Run these in order and fix what breaks; each is independent:

```bash
python -c "from sports.mlb import mlb_api; print(mlb_api.get_schedule('2026-09-01')[:2])"
python -c "from sports.mlb import mlb_api; print(mlb_api.get_hitting_stats(2026)[:2])"
python -c "from sports.mlb import injuries; print(injuries.get_fangraphs_injuries()[:3])"
python -c "from common import weather; from sports.mlb import teams; print(weather.get_weather_factor(teams.venue_for('BOS'), '2026-09-01T22:45:00Z'))"
python -c "from sports.mlb import odds; print(odds.get_events()[:2])"                 # needs ODDS_API_KEY
python -c "from sports.mlb import statcast; print(statcast.get_hr_profile(660271, 2026))"  # Ohtani's MLBAM id
```

Raw responses are cached under `.cache/` so you can inspect exactly what came back. The Statcast
query string is the most likely to need a tweak; the MLB Stats API is the least likely.

## Daily use

```bash
python run_checklist.py --sport mlb --date 2026-09-01 --teams NYY LAD PHI --props hits hrr hr --odds --form
python run_checklist.py --props hits hrr rbi hr laser moonshot k --odds --statcast --form   # everything (--sport defaults to mlb)
python run_checklist.py --sport nfl --teams SF LAR --props pass_yds rush_yds rec_yds anytime_td --odds
python run_checklist.py --sport cfb --teams ALA AUB --props pass_yds rush_yds rec_yds anytime_td --odds
python run_checklist.py --sport mlb --props ml --odds   # moneyline (team-level, MLB/NFL/CFB)
python run_checklist.py --sport soccer --league la_liga --teams VAL BAR \
    --props goals assists shots goalscorer match_result btts correct_score --odds

python run_checklist.py --sport soccer --props match_result btts correct_score --odds --simulate
    # adds a Monte Carlo batch (10,000 trials by default, --sim-trials to change it) and a
    # plain-English narrative per pick -- see CLAUDE.md's "Simulations" section. Soccer's
    # match-level props only for now; other sports print a one-time warning and ignore it.

python run_checklist.py --sport nhl --teams DAL BUF \
    --props goals assists points shots_on_goal goalscorer saves power_play_points blocked_shots goal_method ml --odds
python run_checklist.py --sport tennis --props ml total_games --odds   # ATP+WTA, whatever's active right now
```

Or in Claude Code: `/prop-checklist run tonight for the Yankees and Dodgers with odds`.

Moneyline (`ml`) is a team-level game-winner pick available in MLB/NFL/CFB — a real
Pythagorean-expectation + log5 win-probability model (see CLAUDE.md's "Moneyline" section for
the methodology and its sample-maturity caveats), not a raw odds passthrough. It has no
player and skips the injury gate entirely by design.

Soccer needs `--league` (defaults to `epl`; 25 leagues total — see CLAUDE.md's "Soccer HUB"
section for the full list). Match Result, Both Teams to Score, and Correct Score are the
soccer-only analog of moneyline — team/match-level, no player, no injury gate — powered by a
real independent-Poisson goal-expectancy model, not a raw odds passthrough. `ml` also works for
soccer (`--props ml`) as a pure alias of Match Result, so the flag is consistent across all
four sports — it's the same 3-way Home/Draw/Away pick, not a separate model. Leagues Cup, and
all 11 leagues added 2026-09-15, have no confirmed Odds API coverage (a documented gap, not a
crash — `--odds` just returns nothing for them), and the Anytime Goalscorer and Either to
Score First markets can't be devigged the normal way (see CLAUDE.md) — their book% is always
labeled "NOT devigged," never presented as a fair price.

NFL, CFB, and Soccer have real, documented limitations (single injury source each, provisional
tier cutoffs, no `--offline`, no weather) — CFB's and Soccer's matchup/recent-form factors are
still stubbed neutral; NFL's are real as of the 2026-09-07 build, sourced from nflverse's
play-by-play EPA data (`sports/nfl/nflverse.py`), not stubbed. CFB's and Soccer's overall
situation is rougher still (a different, prose-based injury source than NFL's, plus CFB's much
higher season-to-season roster turnover and Soccer's 25-league team-name reconciliation). See
the "NFL — known limitations", "CFB — known limitations", and "Soccer HUB" sections of CLAUDE.md
before trusting any of those picks the way you'd trust an MLB one.

Every evaluated game also carries real head-to-head history (`--sport <any> ...`, shown
alongside the post-run "games evaluated" list, web UI included) — the last few real meetings
between the two teams, with real dates/scores. Display-only, not fed into scoring. Each
sport caps how far back it looks (MLB/Soccer play often enough that this is always recent;
NFL/CFB cap at 6 years since some pairs otherwise wouldn't have met in over a decade) — a
genuinely infrequent pair correctly shows fewer than 5 meetings, or none, rather than
reaching arbitrarily far into history. See CLAUDE.md's "Head-to-head" section. (Tennis has no
head-to-head display yet — its own real player-vs-player history is a real follow-up, not
wired in for v1.)

Tennis is a real departure from the other four: it needs `ODDS_API_KEY` even without `--odds`
(The Odds API is the only live schedule source for tennis in this build, not just the edge
source), has no injury gate at all (no injury/withdrawal feed exists for either tour), and
its win-probability model is a surface-adjusted Elo rating calibrated offline from real
historical match data (`python -m sports.tennis.elo build`, once, then periodically as new
results accumulate) rather than the season-stats-driven models every other sport uses.
Tennis also pulls WTA 125-series matches from ESPN (The Odds API doesn't carry that tier) —
these show up as model-only picks with no book line, since no odds source prices them, and
only render a pick at all when both players have real main-tour Elo history (a 125-only
specialist correctly produces nothing rather than a fabricated coin-flip). See CLAUDE.md's
"Tennis" section before trusting a pick.

### Web UI — "The Playbook Guy"

```bash
python webapp.py     # open http://127.0.0.1:5050
```

Same pipeline as the CLI (`run_checklist.parse_args`, then the dispatched sport module's
`evaluate` / `build_report`) behind a form — pick date, teams, props, and flags, click Run,
and the picks/parlay-math/injury-gate blocks render as a stat-sheet-style board instead of
terminal text, with an interactive parlay-slip builder (player headshots, team logos, live
joint probability). Selecting the Soccer tab reveals a second selector for its 25 leagues;
the team checkboxes below it swap to that league's teams (the 5 open-field cup/continental
leagues -- EFL Cup, Coppa Italia, Copa Libertadores, Copa Sudamericana, UEFA Europa League --
fetch their current entrants live from ESPN at server start instead of a hardcoded list).

Output follows one format, grouped by category, only Consider/Strong Play, blocks listed separately:

```
**Hits + Runs + RBI**
Yankees: Luis García Jr. 2+ Hits + Runs + RBI   [Strong Play | model 64% | book line 1.5 @ 51% fair | edge +12.8 pts]

**Not in Lineup / Blocked (injury gate)**
Athletics: Nick Kurtz -- 60-Day IL -- Strained thumb (right) | MLB roster status D60 Injured 60-Day
```

`edge` = model P(over) − vig-free book P(over), in percentage points. Treat < +3 as noise.

## Data sources

| Need | Source | Key? | Notes |
|---|---|---|---|
| Schedule, probables, rosters/IL, season stats, game logs, handedness | MLB Stats API (`statsapi.mlb.com`) | No | Official. Preferred for everything it covers. |
| Injury list (second source) | FanGraphs RosterResource injury report | No | One HTML pull per run. Be polite. |
| Weather incl. wind | Open-Meteo | No | Roofed parks auto-neutral. |
| Posted prop lines → edge | The Odds API | **Yes** (free tier ~500 req/mo) | Cached 20 min. Run once daily, not interactively. |
| Laser / Moonshot shares | Baseball Savant Statcast CSV | No | One pull per player per day, 1s delay. |
| Soccer schedule, rosters, standings, season stats | ESPN's hidden API (`site.api.espn.com`, per-league) | No | 25 leagues, `sports/soccer/espn_api.py`. No usable soccer injury data (see below). |
| Soccer injury feed | RotoWire soccer injury news | No | One fetch covers every league it lists, not just this build's 25 — league-scoped after the fact. |
| Soccer posted lines → edge | The Odds API (`soccer_*` sport keys, per league) | **Yes** | 13 of 25 leagues covered — Leagues Cup and the 11 leagues added 2026-09-15 have none confirmed yet (documented gap, pending live verification once a key exists). Total Goals (`totals`, added 2026-09-16) is a real, documented market key but its response shape was NOT independently verified live in this environment — same caveat as Corners'/Either-to-Score-First's own unverified wiring. |
| Soccer corner counts (Corners prop) | ESPN's per-match boxscore (`wonCorners`) | No | A team's own last 10 completed games, fetched per team — the one soccer data pull that costs API calls proportional to games played, not one call per run. |
| Soccer first-goal method (Goal Method prop) | ESPN's per-goal commentary text, keyword-classified | No | League-scoped, pooled across today's playing teams' recent matches — not match-specific; see CLAUDE.md. |
| NHL schedule, rosters, season stats, standings | NHL.com's own API (`api-web.nhle.com`) | No | The one sport that does NOT use ESPN — deliberate, verified better fit; see CLAUDE.md. |
| NHL blocked shots (per player, no season aggregate) | NHL.com per-game boxscore | No | A player's own last 10 completed team games, fetched per player — same cost profile as Soccer's Corners prop. |
| NHL goal method (by shot type) | NHL.com per-goal play-by-play `shotType` field | No | Real structured field, not text-classified — pooled across today's playing teams' recent games, not match-specific. |
| NHL injury feed | RotoWire hockey injury news | No | Free-text injury type, no status code — CFB-tier keyword matching, not soccer's cleaner code-based check. |
| NHL posted lines → edge | The Odds API (`icehockey_nhl`) | **Yes** | Market keys confirmed via public docs only — book-coverage depth and goalscorer's devig shape are unverified until a key is used live. |
| Tennis schedule AND posted lines | The Odds API (`tennis_atp_*`/`tennis_wta_*`, discovered dynamically) | **Yes, unconditionally** | The only live schedule source tennis has — required even without `--odds`. |
| Tennis win-probability model | Offline Elo built from `github.com/Aneeshers/tennis-sackmann-archive` (CC BY-NC-SA 4.0) | No | Build once (`python -m sports.tennis.elo build`), re-run periodically. Not a live API. |
| Tennis surface lookup (both tours) | BallDontLie (`api.balldontlie.io`, Free tier) | Optional | Real ATP+WTA surface data; tennis still runs (surface=None) without a key. 5 req/min free-tier cap. |
| Tennis WTA 125-series schedule | ESPN's hidden API (`site.api.espn.com/.../tennis/wta`) | No | The Odds API doesn't carry this tier; model-only picks (no book line) since no odds source prices it. |

Scraping etiquette: FanGraphs and Baseball Savant are pulled once per run with an identifying
User-Agent and on-disk caching. Don't loop these interactively.

## Layout

```
run_checklist.py      thin --sport dispatcher (start here); webapp.py is its web UI
check_setup.py        first-run integration check, also --sport dispatched
common/               sport-agnostic: poisson.py, normal_model.py, scoring.py, odds_math.py,
                       names.py, injury_gate.py, weather.py, http_cache.py, simulate.py
                       (Monte Carlo over the same models), narrative.py (sentence templater)
sports/mlb/           everything MLB-specific: teams.py, mlb_api.py, injuries.py, odds.py,
                       statcast.py, core.py (tiers/factors), checklist.py (the pipeline)
sports/nfl/           everything NFL-specific: teams.py, espn_api.py, injuries.py, odds.py,
                       core.py (tiers/factors, real caveats -- see CLAUDE.md), checklist.py
sports/cfb/           everything CFB-specific: teams.py (138 FBS teams), espn_api.py,
                       injuries.py (RotoWire, not ESPN -- see CLAUDE.md), odds.py, core.py,
                       checklist.py
sports/soccer/        25-league Soccer HUB, league-parameterized throughout: leagues.py
                       (the 25-league registry), teams.py (326+ teams across the 20 leagues
                       with a hardcoded roster, two alias tables, and the 5 open-field cup/
                       continental leagues fetched live instead -- see CLAUDE.md), espn_api.py,
                       injuries.py (RotoWire, league-scoped
                       inside InjuryGate not by pre-filtering -- see CLAUDE.md), odds.py,
                       core.py (the goal-expectancy model), checklist.py
sports/nhl/           everything NHL-specific -- the one sport that does NOT use ESPN:
                       teams.py (32 teams, real ids pulled live), nhl_api.py (NHL.com's own
                       api-web.nhle.com -- see CLAUDE.md for why), injuries.py (RotoWire,
                       CFB-style free-text keyword matching, team resolved via the feed's own
                       logo alt attribute, not name text), odds.py, core.py (goalies evaluated
                       separately from skaters, like MLB's pitcher/hitter split), checklist.py
sports/tennis/        ATP+WTA, no teams.py (individual players, no roster) and no injury
                       gate (see CLAUDE.md): odds.py (Odds API is the schedule source too --
                       dynamic per-tournament sport_key discovery), elo.py (offline
                       surface-adjusted Elo build + live lookup), balldontlie.py (real ATP+WTA
                       tournament surface data, optional -- see CLAUDE.md), espn_api.py
                       (WTA 125-series schedule, model-only picks -- see CLAUDE.md), core.py,
                       checklist.py
build/                Excel workbook builders (HR, K, Hits/HRR) + recalc.py -- MLB-only, self-contained
.claude/skills/       /prop-checklist, /hr-tracker, /k-tracker, /hits-tracker
tests/common/         tests for the shared core (synthetic sources, no live sport data)
tests/mlb/            MLB-specific tests + fixtures modeled on real API responses
tests/nfl/, tests/cfb/, tests/soccer/, tests/tennis/  offline skeleton tests (synthetic payloads, no fixtures directory)
CLAUDE.md             always-loaded rules, output format, watchlist
```

## Scheduling

Claude Code routines can run `/prop-checklist` daily. Routines only load skills committed to this
repo's `.claude/skills/` — keep them here, not in `~/.claude/skills/`.

## What this is not

A model of season-average rates plus a matchup rubric. It doesn't know a pitcher's stuff is off
tonight, an umpire's zone, or a lineup that changed ten minutes ago. Lineups aren't official until
~2-3 hours before first pitch — check before acting on anything close.
