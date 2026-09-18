# MLB Prop Tracker — project instructions for Claude Code

This repo is a multi-sport decision-support tool for player-prop research.
**MLB** is fully built (Hits, Hits+Runs+RBI, RBI, Home Run, Laser, Moonshot, pitcher
Strikeouts). **NFL** and **CFB** are live under `sports/nfl/` and `sports/cfb/` (Passing/
Rushing/Receiving Yards, Passing/Rushing/Receiving TDs, Interceptions, Anytime TD) with real
caveats below — read them before trusting an NFL or CFB pick the way you'd trust an MLB one.
CFB in particular has a rougher injury-data situation than NFL (different vendor, prose-based
classification) and much higher season-to-season roster turnover than NFL — see its
limitations section. **Moneyline** (`ml`) is a fourth prop available in MLB/NFL/CFB — a
team-level game-winner pick, structurally different from every other prop (see the Moneyline
section below: no player, no injury gate, a real but simple win-probability model).
**Soccer** is live under `sports/soccer/` — a "Soccer HUB" spanning 14 leagues (EPL, La Liga,
Ligue 1, Serie A, Bundesliga, MLS, Liga MX, English Championship, Leagues Cup, Champions
League, Brazil Serie A, Argentina Primera División, Portugal Primeira Liga, Turkey Super Lig)
via a `--league` flag, with its own goal-expectancy model powering Goals/Assists/Shots on
Target/Anytime Goalscorer plus three genuinely new team-level props (Match Result, Both Teams
to Score, Correct Score) — see the Soccer HUB section below before trusting a pick, especially
around Leagues Cup's missing odds coverage and goalscorer's un-devigged book price. **Tennis**
is live under `sports/tennis/` — ATP + WTA (Grand Slams included), two match-level props
(Match Winner, Total Games) powered by a real surface-adjusted Elo rating system calibrated
from Jeff Sackmann's open historical match data, not a raw odds passthrough — see the Tennis
section below before trusting a pick, especially around its real scope limits (no per-player
stat props, no injury/withdrawal source at all) and its unusual dependency on The Odds API
for the schedule itself, not just `--odds` edge. None of this is a guarantee of anything;
outcomes have real variance. Present picks as a structured starting point for the user's own
judgment.

## Architecture
- `common/` — sport-agnostic: Poisson math (`poisson.py`), continuous/Normal math for
  yardage-style props (`normal_model.py`), the tier→verdict combiner (`scoring.py`), vig
  removal / consensus odds math (`odds_math.py`), player-name normalization (`names.py`),
  the injury gate (`injury_gate.py`), Open-Meteo weather (`weather.py`, takes a venue
  dict — not a sport-specific team table), a Monte Carlo layer over the same Poisson/Normal
  models (`simulate.py`, see the Simulations section below), and a narrative templater over
  simulate.py's output (`narrative.py`).
- `sports/<sport>/` — everything sport-specific: team codes/venues, live data-source
  wrappers, tier cutoffs, matchup-factor functions, and `checklist.py` (the
  Bundle/evaluate/build_report/print_report pipeline). Each sport package exposes
  `PROP_LABEL`, `add_args(parser)`, `finalize_args(args)`, `evaluate`, `build_report`,
  `print_report` — that's the interface `run_checklist.py`/`webapp.py`/`check_setup.py`
  dispatch against via `--sport`.
- `sports/mlb/`, `sports/nfl/`, `sports/cfb/`, `sports/soccer/`, and `sports/tennis/` all
  exist. Web UI (`webapp.py`) has a sport selector (tabs, not a dropdown) that reads a
  `SPORTS` registry dict — adding a sport normally means adding an entry there plus one
  `sports/<sport>/` package with `templates/index.html` needing no changes (it already loops
  the registry generically). **Soccer is one exception**: it's parameterized by an extra
  `league` dimension (14 leagues, one `sports/soccer/` package, not 14 packages) that no other
  sport has, so `sports/soccer/teams.py`'s `norm_team`/`team_display`/`espn_id` all take a
  `league` argument, `sports/soccer/espn_api.py`'s and `odds.py`'s functions are all
  league-scoped, `webapp.py`'s `team_choices` for soccer is `{league: [(abbr, name), ...]}`
  instead of a flat list, and `templates/index.html` needed a genuinely new second selector
  level (a `<select>` inside the soccer sport-block, plus an `applyLeague()` JS function
  layered under `applySport()`) — see the Soccer HUB section below for the full list of real
  divergences. **Tennis is the other**: no `teams.py` at all (individual players, not a
  roster), no fixed schedule source independent of The Odds API, and no injury gate (see the
  Tennis section below) — `webapp.py`'s `team_choices` for tennis is an empty list so the
  existing generic non-soccer team-checkbox markup degrades gracefully instead of needing its
  own new template branch.

## Start here
- Primary entry point: `python run_checklist.py --sport mlb` (`--sport` defaults to `mlb`;
  see `/prop-checklist`). NFL: `python run_checklist.py --sport nfl --props pass_yds rush_yds
  rec_yds anytime_td --odds`. CFB: `python run_checklist.py --sport cfb --teams ALA AUB
  --props pass_yds rush_yds rec_yds anytime_td --odds`. Moneyline (MLB/NFL/CFB):
  `python run_checklist.py --sport mlb --props ml --odds`. Soccer (needs `--league`, defaults
  to `epl`): `python run_checklist.py --sport soccer --league la_liga --teams VAL BAR --props
  goals assists shots goalscorer match_result btts correct_score --odds`. Tennis (requires
  `ODDS_API_KEY` even without `--odds` — see the Tennis section below):
  `python run_checklist.py --sport tennis --props ml total_games --odds`. Web UI:
  `python webapp.py`. Workbook builders live in `build/` (MLB-only, self-contained, untouched
  by the multi-sport refactor).
- Setup: `python3 -m pip install -r requirements.txt` (plain `pip` isn't always on PATH),
  copy `.env.example` → `.env` (Odds API key). LibreOffice optional. Tennis also needs its
  Elo ratings built once before first use: `python -m sports.tennis.elo build` (see the
  Tennis section below) — re-run periodically as new results accumulate.
- Tests: `python -m unittest discover -s tests -t . -p 'test_*.py' -v` — run them after
  touching anything in `common/` or `sports/`. (`-t .` matters: without it, `tests/common/`
  collides with the top-level `common/` package under bare discovery.)
- Offline smoke test (no network): `python run_checklist.py --offline --props hits hrr hr laser moonshot k --odds --statcast --form`

## Output format (user's standing preference — always)
Group by stat category, one line per recommended player:
```
**Hits + Runs + RBI**
Athletics: Nick Kurtz 2+ Hits + Runs + RBI
**Hits**
Yankees: Ben Rice 1+ Hits
```
Use full team names (Athletics, Yankees), the `N+` threshold, and the category name. Only Consider /
Strong Play picks. List injury-gate blocks separately with the reason. Never output Laser/Moonshot
without Statcast data (the script won't). Say plainly which optional pulls were skipped.

## Hard rules (each one is a bug that actually happened)
1. **Every player is individually verified against current IL data before appearing anywhere.**
   `common.injury_gate.InjuryGate`, fed by MLB's two sources via `sports.mlb.injuries.build_gate`
   (FanGraphs RosterResource + MLB API roster status). Do not bypass it, do not add a player it
   blocked, do not reason from season stats that a player "looks healthy." Kurtz, Langeliers,
   Soderstrom, Wood, Stowers, Pages, and Judge were all recommended while on the IL before this
   gate existed. NFL's gate (`sports.nfl.injuries.build_gate`) has only ONE confirmed source
   (ESPN) — treat NFL picks with more caution than MLB's until a second source exists. If an
   NFL team's roster pull fails mid-run, that team is excluded entirely (not passed through
   ungated) — see the NFL limitations section below. CFB's gate (`sports.cfb.injuries.build_gate`)
   also has only ONE confirmed source, but a DIFFERENT vendor than NFL's: ESPN has no usable
   CFB injury data at all (verified live — see the CFB limitations section), so CFB uses
   RotoWire's free injury news feed instead, classified via keyword matching over prose
   headlines rather than ESPN's clean status enum. Treat CFB picks with even more caution than
   NFL's single-source ones. Because RotoWire's feed isn't team-scoped (one fetch covers every
   team), a fetch failure excludes ALL requested CFB teams for that run, not just one.
   Soccer's gate (`sports.soccer.injuries.build_gate`) also has only ONE confirmed source
   (RotoWire, same vendor as CFB — ESPN has no usable soccer injury data either, verified
   live), but with an extra real wrinkle: one RotoWire fetch spans every league the feed
   covers, not just the 14 in this build's Soccer HUB, and league-scoping happens by
   filtering INSIDE `InjuryGate` (via its `norm_team` callable), not by pre-filtering the
   rows handed to it — a real bug found live during this build: pre-filtering by league
   first made a perfectly healthy fetch (real data exists, just not for that ONE league's
   teams at that exact moment — a common, unremarkable state) look identical to a total
   source failure, incorrectly hard-raising a run for a league with zero current injuries.
   See the Soccer HUB section below.
   **Moneyline (`ml`), soccer's three match-level props (`match_result`, `btts`,
   `correct_score`), and tennis's two props (`ml`, `total_games`) are the deliberate
   exceptions to this rule** — they're team/match outcomes, not individual player
   recommendations, so there's no player to verify against IL/injury data in the first place.
   Tennis has no injury gate at all (not even a single-source one) — no injury/withdrawal
   feed of any kind was found for either tour, a real, stronger gap than every other sport's
   caveat, which is exactly why tennis's scope stops at match-level props for now. See the
   Moneyline, Soccer HUB, and Tennis sections below.
2. **Never hand-transcribe stats.** Pull from the MLB Stats API (or `pandas.read_html` on
   Baseball-Reference as fallback). Manual transcription dropped columns and mangled accented names.
3. **Normalize team codes through `sports.mlb.teams.norm_team`** (WSH/WSN, SD/SDP, TB/TBR, KC/KCR,
   CWS/CHW, SF/SFG, AZ/ARI). Mismatches silently dropped players from games twice.
4. **Normalize player names through `common.names.norm_name`** for any lookup (accents, Jr./Sr.).
5. **Never hardcode cell letters copied from another workbook builder.** Column counts differ per
   tracker; a copied `$L` once pointed a Verdict formula at itself.
6. If the injury gate has no data from any configured source, the run raises. Report that; don't improvise.
7. Statcast Laser/Moonshot shares with fewer than 8 HR are marked LOW SAMPLE — say so.

## NFL — known limitations (real, not fabricated; recorded 2026-09-03 build)
- **Single injury source.** See hard rule 1. No second free NFL injury source is confirmed yet.
- **Tier cutoffs are provisional.** `sports/nfl/core.py`'s per-game-rate tiers are well-known
  order-of-magnitude benchmarks, NOT calibrated against a real pulled leaderboard the way MLB's
  are — the 2026 season hadn't started as of this build (scoreboard showed Preseason; Week 1
  kicks off 2026-09-10), so there was no current-season leaderboard to calibrate against. Season
  stats default to 2025 (`NFL_SEASON` env var) until 2026 games accumulate. Recalibrate once they do.
- **Matchup/recent-form factors are real, as of the 2026-09-07 build** — sourced from
  `sports/nfl/nflverse.py`, which aggregates nflverse's raw play-by-play
  (`github.com/nflverse/nflverse-data`, "pbp" release) into per-defense and per-player EPA.
  Two real things worth knowing before trusting it: (1) nflverse's OWN pre-aggregated
  `player_stats` release is stale, capped at the 2024 season (confirmed live) — this module
  deliberately re-aggregates raw play-by-play instead of depending on that convenience file;
  (2) the join from nflverse's GSIS-id-keyed data to this codebase's ESPN-id-keyed `player_id`
  goes through nflverse's own `players.csv` `espn_id` column, cross-checked live against a
  real ESPN roster pull (exact match, 99.4% coverage among players active 2024+) rather than
  fuzzy name matching. `opponent_vuln`/`recent_form_factor` bucket a z-score against that
  season's OWN observed defense-EPA-allowed standard deviation (self-calibrating, computed
  live each run — not a hardcoded number) into -1/0/+1; both still return 0 whenever nflverse
  has no data for the resolved season (e.g. before Week 1) or a specific player/team, same
  "never fabricate" fallback as before, just now reachable only when genuinely no data
  exists. `--form` now actually does something for NFL: it gates `recent_form_factor`
  specifically (matching MLB's own `if log else 0` precedent) — `opponent_vuln` is always on
  once real data exists, independent of `--form`. `anytime_td` has no single EPA category (it
  sums rush_td+rec_td) — resolved by position instead (QB/RB → rushing, WR/TE → receiving), a
  deliberate simplification documented in `core.py`, not hidden complexity.
- **Yardage-prop variance is assumed, not measured.** `ASSUMED_YARDAGE_CV = 0.40` in
  `sports/nfl/core.py` stands in for real game-to-game standard deviation (which needs ESPN's
  gamelog endpoint, not yet wired). Documented there; don't tune it without also wiring real data.
- **ESPN's hidden API wants a plain default `User-Agent`.** Unlike MLB's official API and
  FanGraphs/Savant (which want a descriptive one), a custom UA on `sports/nfl/espn_api.py`'s
  session gets a 403. Verified live during this build — don't "fix" this back to a descriptive UA.
- **No `--offline` mode.** NFL has no fixtures yet; `finalize_args` raises a clear error instead of
  silently doing something else if `--offline` is passed.
- **No weather.** Not in NFL v1's requested scope. `common/weather.py`'s venue-dict design means
  adding an NFL venue table later doesn't require touching `common/` again.

## CFB — known limitations (real, not fabricated; recorded 2026-09-03 build)
- **Single injury source, and it's not ESPN.** Verified live: both ESPN's roster-embedded
  `injuries[]` field and its dedicated core-API injuries endpoint came back completely empty
  across every major program tested (Alabama, Auburn, Notre Dame, Michigan, Georgia, plus a
  wider sample) — the one non-empty hit found was a stale record from 2022, not current data.
  ESPN simply doesn't maintain a structured CFB injury feed the way it does for NFL (no league
  mandate). The real source is RotoWire's free CFB injury news feed
  (`sports/cfb/injuries.py`, `rotowire.com/cfootball/news.php?view=injuries`) — free, current,
  permitted by robots.txt, but prose, not a structured enum. `_BLOCKING_PHRASES` there is
  keyword matching over free-form journalism text, not exact status codes — expect to revisit
  it if RotoWire's phrasing drifts, and don't assume it catches every real case a human editor
  would recognize.
- **Much higher season-to-season roster turnover than NFL.** Verified live: pulling the
  CURRENT roster and pairing it with PRIOR-season (2025) stats for a real matchup (Alabama vs.
  East Carolina) produced zero picks, because Alabama's actual 2025 statistical leaders had
  left the current roster entirely (draft/portal/graduation) and the players who replaced them
  had thin or no 2025 usage. This is real and structural, not a bug: college rosters churn far
  more than NFL's year to year. The pipeline correctly produces nothing rather than fabricate
  a pick from a backup's small sample — an empty result for a specific matchup is not
  necessarily wrong. Verified separately that the pipeline DOES produce real picks when a
  genuine returning producer is on the current roster (Miami's Darian Mensah, 331 pass yds/g
  in 2025, correctly scored Elite against Stanford). Once 2026 games accumulate and `--season
  2026` becomes viable, this problem shrinks on its own — see the tier-cutoff note below.
- **Tier cutoffs are provisional, and untested against ANY current-season sample** (worse than
  NFL's situation, where at least the prior-season fallback was directly usable). `sports/cfb/core.py`'s
  per-game-rate tiers are well-known order-of-magnitude CFB benchmarks (college skill players
  post bigger per-game numbers than NFL players against a much less even schedule), scaled up
  from NFL's own provisional cutoffs, not calibrated against a real pulled leaderboard. Season
  stats default to 2025 (`CFB_SEASON` env var) until 2026 games accumulate. Recalibrate once
  they do, and revisit the roster-turnover caveat above at the same time.
- **Matchup/recent-form factors are stubbed at 0 (neutral), on purpose** — same reasoning as
  NFL's: no real opponent-defense or per-game-log data is wired in. `--form` prints a warning
  and does nothing for CFB. Do not invent matchup adjustments manually to compensate.
- **Games-played comes from the team's own schedule, not a stats field.** CFB's season-stats
  endpoint has no `GP` label the way NFL's does (verified live). `sports/cfb/espn_api.py`'s
  `games_played_so_far(team, season)` counts completed games from that team's season-specific
  schedule instead — real, verifiable data, not a fabricated rate. It's season-aware on
  purpose: pairing one season's games-played with a different season's stat totals would
  silently produce a meaningless rate.
- **FBS scope only (138 teams), and the team list needed real live debugging to build
  correctly.** `sports/cfb/teams.py`'s docstring has the details: the plain `/teams` endpoint
  ignores every division filter tried and always returns ~500 teams across every division;
  `/standings?group=80` is the one that actually filters to FBS, and even that silently drops
  Sun Belt's 14 teams (they sit one level deeper, under East/West divisions) unless
  `?group=37` is pulled and merged in separately. If this table is ever regenerated, redo both
  pulls, not just the first.
- **ESPN's hidden API wants a plain default `User-Agent`** — same finding as NFL's, verified
  again independently for the `college-football` endpoints. Don't "fix" this to a descriptive UA.
- **No `--offline` mode, no weather** — same reasoning and same design accommodation as NFL's
  (see NFL's limitations above); `common/weather.py`'s venue-dict design still means adding a
  CFB venue table later needs no changes to `common/`.

## NHL — known limitations (real, not fabricated; recorded 2026-09-15/16 build)

**Deliberately does NOT use ESPN — the one sport in this build that doesn't.** Every other
sport here pulls schedule/roster/stats from ESPN's hidden API; NHL uses NHL.com's own
official API (`api-web.nhle.com` for game/player/team data, `api.nhle.com/stats/rest` for the
historical team-id lookup) instead. This was verified live to be a genuinely better fit, not
a stylistic preference: one call per team (`club-stats`) returns EVERY skater's AND goalie's
full season line (every other sport needs a per-player call), real logo URLs are already
embedded in schedule/standings responses (no CDN-pattern guessing), and — the concrete reason
this matters — ESPN's own NHL `stats` endpoint has a field literally named `shootoutGoals`
labeled `"SOG"`, which reads exactly like "shots on goal" and isn't; NHL.com's own API just
calls the real shots field `shots`, with no equivalent landmine found anywhere in this build.
`sports/nhl/nhl_api.py`'s module docstring has the full endpoint-by-endpoint verification.

**Blocked Shots has no season aggregate anywhere** (checked `club-stats`, the per-player
landing page, and the per-player game-log endpoint — none carry it) — the only place it
exists is the full per-game boxscore. `Bundle.player_blocked_shots_rate` fetches a player's
own last `BLOCKED_SHOTS_SAMPLE_GAMES` (10) completed team games' boxscores individually — the
same real cost profile Soccer's Corners prop already established (a per-game field with no
season aggregate, API calls proportional to games played, not one call per run). Below
`BLOCKED_SHOTS_MIN_SAMPLE_GAMES` (3) real appearances, the prop is skipped for that player
entirely, never estimated from 1-2 games.

**Goal Method is a real structured-field read, not text classification** — unlike Soccer's
build (which had to keyword-match free-text commentary), NHL.com's own play-by-play carries a
real `details.shotType` field per goal (live-verified values: `"wrist"`, `"slap"`, `"snap"`,
`"deflected"` — more real hockey shot types like `"backhand"`/`"tip-in"`/`"wraparound"` are
plausible and not hardcoded against, since `core.goal_method_probs` is open-ended over
whatever the field actually contains). Same pooling design as Soccer's Goal Method though:
`Bundle.league_goal_shot_type_counts` pools real per-game reads across today's playing teams'
own recent completed games into ONE shared distribution for the whole slate (not
match-specific) — a single game's goals are still too small a categorical sample on their own,
even in a higher-scoring sport than soccer. Below `GOAL_METHOD_MIN_SAMPLE` (15) total
classified goals, nothing is reported.

**Goalscorer's book-line devig treatment is ADAPTIVE, not a hardcoded assumption** — real,
confirmed divergence in this codebase already: NFL's `player_anytime_td` market is genuinely
two-sided (both a Yes and a No price), while Soccer's `player_goal_scorer_anytime` is
one-sided (no paired No price at all). Which shape NHL's `player_goal_scorer_anytime` actually
has was NOT checked (no `ODDS_API_KEY` was available in this environment to pull a real
authenticated response). Rather than guess, `evaluate_skaters` checks at evaluation time
whether a real `no_price` came back in the pulled quotes: devigs normally via
`consensus_yesno` if so, falls back to Soccer's raw-implied `not_devigged` approach if not.
Correct either way — but book-coverage depth for every NHL market (how many books actually
price it) is also unverified, same "public docs only, no live authenticated pull" caveat.

**Tier cutoffs are provisional, and there is no current-season sample at all yet** — worse
than NFL's original situation (which at least had a usable prior season from day one), same
as CFB's. As of this build, the 2026-27 season hadn't started (`standings/now` redirects to a
2026-04-17 date — the END of the prior season). `NHL_SEASON` defaults to the last completed
season until 2026-27 games accumulate; recalibrate the real, order-of-magnitude benchmarks in
`sports/nhl/core.py` once they do. **Matchup/recent-form factors are stubbed at 0** (CFB's
posture, not NFL's later-added real-EPA one) — no NHL analog to nflverse's per-play data has
been identified or scoped; `--form` prints a no-op warning.

**Skater props are position-uniform (F and D alike), unlike NFL's per-prop position table** —
a defenseman scoring goals/points/shots is normal hockey, just lower-rate on average, and the
tier function already discounts that; `RELEVANT_POSITIONS` deliberately has no per-prop
position restriction the way NFL's QB-only/RB-WR-only table does. Goalies never go through
this table at all — they get their own `evaluate_goalies`, the same way MLB's probable
pitcher is evaluated separately from its hitter loop, not via a position filter on a shared one.

**RotoWire's hockey injury markup diverges from CFB's/Soccer's real markup in one way, and
diverges usefully in another.** `rotowire.com/hockey/injury-report.php` is JS-rendered and
returns zero parseable rows — the working URL is `rotowire.com/hockey/news.php?view=injuries`.
Unlike CFB's page, hockey's `news-update__pos` team name is plain text, not wrapped in a link
— CFB's exact regex matches zero real hockey rows. Team resolution here instead uses the
injury entry's own team-logo `alt` attribute (`<img class="news-update__logo" ... alt="PHI">`)
— verified live across 25 real entries, every one matched `teams.py`'s canonical abbreviations
directly, a more reliable source than parsing team-name text would have been and one that
needed zero alias-table work. The injury-type field itself is still free text (Upper Body/
Undisclosed/Illness/...), no structured status code — same CFB-tier keyword-matching caution
applies, with two hockey-specific additions to `_BLOCKING_PHRASES` (`"on ir"`, `"placed on
ltir"`) CFB's list had no reason to include.

**Borrowed, unverified Pythagorean exponent.** `PYTHAGOREAN_EXPONENT = 2.37` in
`sports/nhl/core.py` is NFL's Football Outsiders figure, borrowed as an explicit placeholder —
no independently verified/cited hockey-specific exponent was found during this build (real
sabermetric literature likely has one; find and cite it as real follow-up work, don't invent
a decimal without a source).

**ESPN's plain-default-UA requirement does not apply here and was never assumed to** — NHL
doesn't use ESPN at all, so that finding is moot for this sport; whether NHL.com's own API
cares about UA strings was not independently tested (every live pull during this build used
a bare `requests` call with no special headers and worked).

**No `--offline` mode, no weather** — hockey is indoor, arguably a non-issue rather than a
gap, but stated plainly for consistency with every other sport's limitations section.

## Soccer HUB (real, not fabricated; recorded 2026-09-04 build)
14 leagues via `--league` (`sports/soccer/leagues.py`'s `LEAGUES` registry): epl, la_liga,
ligue_1, serie_a, bundesliga, mls, liga_mx, championship, leagues_cup, champions_league,
brazil_serie_a, argentina_primera, portugal_primeira, turkey_super_lig. ONE `sports/soccer/`
package, not 14 — every `teams.py`/`espn_api.py`/`odds.py` function is `league`-scoped.

**`ml` (Moneyline) is a pure alias of `match_result`, added 2026-09-07 by explicit user
choice** (offered as a fork: alias vs. a genuinely new strictly-2-way "Draw No Bet"-style
market — user chose the alias). Same 3-way Home/Draw/Away entries from the same goal-
expectancy model, computed once and appended to `out["match_result"]` and/or `out["ml"]`
depending on which key(s) were requested (`sports/soccer/checklist.py`'s
`evaluate_match_props`) — no separate model, no separate tier function, `ml` exists only so
`--props ml` works the same way it does for MLB/NFL/CFB. Unlike those three sports' `ml`
(strictly 2-way, no draw — a real, different market), soccer's already includes the draw by
default; if a genuine 2-way soccer market is wanted later, it needs new modeling, not a
rename of this one.

**Two real bugs found and fixed 2026-09-08, plus a genuine scoring gap closed.** A user
report ("Strong Play never shows up for Soccer") led to three findings, in order:

1. **Strong Play was mathematically UNREACHABLE for every soccer prop.** Every scoring call
   was `scoring.score(tier, 0)` or `scoring.score(tier, form)` where `form` is permanently
   stubbed at 0 — `TIER_SCORE` tops out at 2 (Elite), but `verdict()` needs a total of 4+ for
   "Strong Play." `edge_pts` (the devigged model-vs-book gap, already computed for every
   prop's display/parlay-math) was never fed into the scored total. Fixed by adding
   `core.edge_factor(edge_pts, trusted)` as a second real factor (`sports/soccer/checklist.py`'s
   `evaluate_offense`/`evaluate_match_props` now resolve odds/edge BEFORE calling
   `scoring.score`, not after). The ±3 "real edge" threshold reuses this project's own
   established convention (README: "edge = model P(over) − vig-free book P(over) ... Treat
   < +3 as noise"), not a new number.
2. **A large edge alone still isn't enough, and forcing it would be dangerous.** Investigating
   the fix surfaced that a large edge only escalates to ±2 (needed to actually reach the 4+
   threshold) once `TRUSTED_SAMPLE_GAMES`/`TRUSTED_SAMPLE_STARTS` (8, matching the same
   "~25% of season" proportion NFL's `MIN_G`/CFB's `MIN_G`/MLB's `MIN_G_HITTER` already use)
   worth of real season data exists for both sides. Verified live: 3-4 games into the EPL
   season, this model showed a +40pt "edge" against real Chelsea/Hull City odds — a gap far
   more likely explained by the model having only 3 games of data than by real value against
   a book pricing in squad quality/history the model has no access to. Grading that up to
   Strong-Play-enabling status would manufacture false confidence from thin-sample noise —
   presented to the user as an explicit choice; they chose the games-played gate over
   enabling it immediately or leaving it capped indefinitely. Early in a season, soccer picks
   stay honestly capped at Consider, same as before this fix — only once real games
   accumulate does Strong Play become reachable, and only via a real, large, trusted edge.
3. **A separate, real model bug**, found while investigating #2: `team_strengths` divided by
   `games_played` with no floor, so a team with a real but small-sample shutout (0 goals
   scored/allowed through just 3 games — confirmed live: 3 of 20 EPL teams had 0 scored, 1
   had 0 allowed at the time) collapsed that side of `expected_goals` to EXACTLY 0.0 (0 ×
   anything = 0), producing absurd predictions (an 80.6% win probability for Hull City driven
   by "Chelsea's expected goals are precisely zero"). Fixed with Bayesian/Laplace shrinkage —
   a standard, real technique for exactly this problem, not invented for this project —
   blending `SHRINKAGE_GAMES` (4, matching NFL's `MIN_G`/CFB's `MIN_G`) of league-average
   performance into the rate before dividing, so small samples regress toward the mean
   instead of collapsing to an impossible extreme. Verified live: the same Chelsea/Hull case
   moved from home_exp=0.0/away_win_prob=80.6% to a sane home_exp=1.12/away_win_prob=48.0%.

**Methodology — a shared goal-expectancy model, not invented for this project.** An
independent-Poisson attack/defense model (lineage traced to Maher 1982, a standard
introductory football-analytics technique): each team's attack strength = its goals-for/game
÷ league-average goals-for/game, defense strength = its goals-against/game ÷ league-average
goals-against/game; expected goals in a match = league-average goals/game × attack strength ×
opponent's defense strength; each team's goal count is then an independent Poisson variable
with that expected value. ONE model (`sports/soccer/core.py`'s `goal_grid`) feeds Match Result
(3-way: home/draw/away), Both Teams to Score, and Correct Score. Goals/Assists/Shots on
Target/Anytime Goalscorer are ordinary per-player Poisson N+/Yes-No props, same pattern as
every other sport, using ESPN's `STRT` (starts) field as the games-played denominator — a
documented proxy, not exact (it's starts, not total appearances including sub apps).
**Documented simplifications** (same honesty pattern as CFB's borrowed Pythagorean exponent /
NFL's `ASSUMED_YARDAGE_CV`): no home/away split in the league-average goals figure (one flat
number feeds both teams, not separate home-average/away-average), and no Dixon-Coles low-score
correlation correction. Both are real follow-up work, not fabricated, not a per-run decision.

**Goalscorer is NOT devigged, on purpose.** The Odds API's `player_goal_scorer_anytime` market
has no paired "No" price (verified live: every outcome named "Yes", zero "No") — a one-sided
field market (many players, each independently priced; not mutually exclusive, since multiple
players can score in the same match), so it can't be devigged the standard 2-way way, and
summing every player's implied probability to normalize to 1 would be mathematically wrong.
`sports/soccer/odds.py`'s `NO_DEVIG_MARKETS = {"goalscorer"}` routes it through raw
`american_to_implied` instead — conservative and honest (still contains the book's margin,
understates true edge rather than fabricating a fair price with no basis). Every place this
renders, it's explicitly labeled "NOT devigged" (CLI's `print_report`, web UI's pick-stats
line) — never present its book% as if it were a fair price.

**Correct Score has no fixed outcome set** (16-59 scorelines per book, verified live) — each
book prices a different number of scorelines, so `common.odds_math.consensus_multiway` (built
for a small fixed set like 3-way match result) doesn't fit. `sports/soccer/checklist.py`
devigs ONE representative book (whichever prices the most scorelines) via `fair_probs` rather
than fabricating a consensus across books with different offerings. Scoreline outcome names
from the Odds API are parsed into normalized `(home_goals, away_goals)` int tuples at parse
time (`sports/soccer/odds.py`'s `_parse_scoreline_name`), not left as opaque name strings —
those names use the Odds API's OWN team-name spelling (not guaranteed to match this app's
`team_display()`), so position-based goal-count parsing sidesteps name-matching entirely.
**Display order matters here**: every other prop's matchup label reads away-first ("Barcelona
@ Valencia", this app's convention throughout), but a correct-score scoreline is always
written in universal home-away order ("0-3" = home 0, away 3) — pairing those two conventions
reads backwards (verified live). `evaluate_match_props`'s correct_score entries use their own
home-first `"{home} vs {away}"` label instead of the shared away-first `matchup` string so the
line agrees with itself, without changing the scoreline's own universal digit order.

**Team abbreviations are NOT globally unique across the 14 leagues** — 75 real collisions
found live (e.g. "MON" is a different actual club in Ligue 1 vs Serie A), which is why
`norm_team`/`team_display`/`espn_id`/logo lookups all take a `league` argument and why
`webapp.py`'s `soccer_logo_map(league)` is rebuilt per selected league rather than being one
global abbr-keyed dict like every other sport's.

**Two separate team-name alias tables, for two separate real mismatches** — don't conflate
them: `sports/soccer/teams.py`'s `ODDS_API_ALIASES` (43+ entries across 11 of 13 odds-covered
leagues) fixes The Odds API's own event team-name spelling vs. ESPN's; `ROTOWIRE_ALIASES` (a
handful so far, e.g. `("mls", "Los Angeles Galaxy"): "LA"` — RotoWire spells out what ESPN's
`location` already abbreviates) fixes RotoWire's injury-feed spelling, a completely different,
independently-verified set of mismatches. `_normalize()` (accent-stripping, `&`→`and`,
club-suffix-token removal) is tried as an automatic fallback before either alias table is
needed, but abbreviation expansions like "Los Angeles" vs "LA" need an explicit alias — expand
these tables as real mismatches are found, don't guess ahead of verifying one live.

**A real bug in `_clean()`, not just naming**: RotoWire's page encodes accented team names as
HTML entities in its raw markup (`&ouml;` for "ö", confirmed live: "Mönchengladbach" appeared
literally as "M&ouml;nchengladbach"). `sports/soccer/injuries.py`'s `_clean()` now calls
`html.unescape()` — without it, every accented team name would silently fail to match no
matter how complete the alias tables are.

**Leagues Cup has no Odds API coverage at all** (not in their soccer sports list — verified
live) — `sports/soccer/odds.py`'s `get_events` returns `[]` for it rather than raising; it
still gets full ESPN-sourced coverage (schedule/roster/stats/injury gate), it just never has
`--odds` data. `check_setup.py --sport soccer --league leagues_cup` reports this as `SKIP`,
not `FAIL` — a documented gap, not a crash.

**Tier cutoffs are provisional**, calibrated against the model's OWN computed baseline output
(two exactly league-average teams produce a ~37%/26%/37% home/draw/away split and ~53% BTTS —
computed and verified live, not guessed), not against a real pulled leaderboard the way MLB's
are — same "provisional, revisit once real data accumulates" honesty as every other sport's
first-build cutoffs. Season stats default to 2025 (`SOCCER_SEASON` env var, the 2025-26 season
labeled by its start year, matching ESPN's own convention).

**Matchup/recent-form factors are stubbed at 0 (neutral), on purpose** — `--form` prints a
warning and does nothing, same reasoning as NFL/CFB. **No `--offline` mode, no weather** — same
design accommodation as NFL/CFB.

## Soccer HUB expansion: 11 leagues, 8 new props (real, not fabricated; recorded 2026-09-15 build)

**11 new leagues, verified live the same way the original 14 were.** EFL Cup, Eredivisie,
Super League (Switzerland), Premiership (Scotland), Coppa Italia, Copa Libertadores, Copa
Sudamericana, Premier League (Israel), UEFA Europa League, England League 1, England League 2
— every ESPN slug hit live against `site.api.espn.com/.../teams` before being added (`leagues.py`).
`odds_sport_key` is `None` for all 11 — no `ODDS_API_KEY` was available in this environment to
verify The Odds API's coverage live; that's a real "not yet checked" gap, not a claim of no
coverage, and `tests/soccer/test_soccer.py`'s `TestLeagues._NO_CONFIRMED_ODDS_COVERAGE` names
them explicitly so the odds-coverage test doesn't silently start passing on a guess.

**Egyptian Premier League and Superettan were requested but are NOT in this build.** Verified
live: ESPN has no slug for Egypt at all (every plausible variant 404s, and it's absent from
ESPN's own 218-competition catalog at `sports.core.api.espn.com/v2/sports/soccer/leagues`);
Superettan (`swe.2`) resolves a league *name* but zero teams and zero events, including for
past dates. Since ESPN is the only schedule/roster/stats source Soccer uses (no fallback),
neither can be wired up without a genuinely new data integration — deferred by explicit user
choice, not faked with a broken entry.

**5 of the 11 are open-field cup/continental competitions with no hardcoded roster.** EFL Cup
(92 possible entrants across the English pyramid), Coppa Italia (46), Copa Libertadores (46),
Copa Sudamericana (56), UEFA Europa League (36) — unlike a closed ~12-24 club domestic league,
these fields genuinely change every season/cycle. `sports/soccer/teams.py`'s `DYNAMIC_LEAGUES`
set gets NO entry in the `TEAMS` literal at all; `ensure_teams_loaded()` fetches and caches a
league's current entrants live from ESPN the first time it's touched (`norm_team`/
`norm_short_name` call it automatically). Two real refresh cadences, both genuinely "live," not
one: `run_checklist.py`/`check_setup.py` refetch lazily per invocation (always current);
`webapp.py` calls `ensure_all_dynamic_teams_loaded()` once at its own module-import time (its
`team_choices` dropdown is built once, eagerly, from a `TEAMS` snapshot — restart the webapp
to refresh these 5 leagues' rosters, matching this project's own "restart to pick up changes"
workflow, not a claim that leaving it running keeps them current). 3 real within-league
abbreviation collisions found among the 6 *static* new leagues, fixed the same way Argentina
Primera's RIV/INDR already was: Scotland's Dundee/Dundee United (`DUN`/`DUNU`), Switzerland's
FC Luzern/Lausanne-Sport (`FCL`/`LAU`), and Israel's Ironi Tiberias (ESPN's own `abbreviation`
field for that team IS the full name, not actually abbreviated — given `TIB`, matching this
league's own town/suffix-based coding convention for every other club).

**8 new props, ranging from a one-line model transform to two genuinely new data pipelines:**

- **Double Chance, Either Team to Score, Asian Handicap** — pure transformations of the SAME
  goal grid Match Result/BTTS/Correct Score already use, no new model. Double Chance sums
  `match_result_probs`' pairs (1X/X2/12); Either to Score is `1 - P(0-0)`; Asian Handicap
  (`asian_handicap_best_line`) reports OUR model's own fairest line among a fixed candidate set
  (±2 to ±2 in half-goal steps), picking whichever clears the same 55% confidence bar
  `common.poisson.best_threshold` already uses everywhere else — there is no Asian handicap
  market for soccer match result anywhere in The Odds API (verified live against their public
  betting-markets docs; soccer's only handicap variant there is corners-specific), so this is
  reported as our own fair line, not a posted one.
- **Either to Assist, Either to Score First** — reuse the exact per-player Poisson Yes/No
  pattern Anytime Goalscorer already uses, over data already pulled (assists-per-start,
  goals-per-start respectively). Either to Score First is a documented proxy — no per-player
  "scores the match's FIRST goal" rate exists anywhere in this codebase's data, so the ordinary
  anytime-goal rate stands in for it, same honesty as Goalscorer reusing `goals_tier`.
- **Corners** — the one new prop whose cost scales with games played, not a flat per-run pull.
  ESPN's per-match boxscore has real `wonCorners` per team (verified live), but no season-
  aggregate endpoint anywhere — `checklist.py`'s `Bundle.team_corner_rate` fetches each team's
  own last `CORNERS_SAMPLE_GAMES` (10) completed
  matches' boxscores and averages won/conceded, blended simply (no Bayesian shrinkage the way
  goals' model gets — the sample here is already small enough that a second layer of
  approximation isn't worth it for a first build). `core.corners_tier`'s cutoffs are calibrated
  against a real, small, live-verified sample (n=3 EPL matches, avg 10.3 total corners/match —
  13, 8, 10), consistent with commonly-cited EPL averages (~10-11/match) but genuinely small —
  revisit once more of the season has been played, same "provisional" honesty as every other
  first-build tier in this module. Below `core.CORNERS_MIN_SAMPLE_GAMES` (3) real samples from
  either team, this prop is skipped for that game entirely, never estimated from 1-2 games.
- **Goal Method (first goal only)** — the other genuinely new pipeline, and the only one built
  from free-text classification rather than a structured stat field. ESPN's boxscore has no
  header/free-kick/open-play/own-goal breakdown anywhere — but each goal event's own commentary
  `text` reliably names the method in practice (verified live against real 2026-09 matches:
  `"Own Goal by <player>, <team>"` always prefixes an own goal; `"header from"` for headers;
  a plain `"left/right footed shot from"` for everything else, including penalties — "converts
  the penalty with a right footed shot" is real verified phrasing, which is why Penalty isn't
  its own bucket: the requested 5-way split is Header / Free Kick / Shot / Own Goal / No Goal,
  and the commentary itself calls a penalty a shot). `espn_api.classify_first_goal_text` is the
  one place that keyword logic lives — an unusual phrasing ESPN hasn't used in the verified
  sample could misclassify, a real, disclosed risk of text-keyword matching, not hidden.
  Deliberately **league-scoped, not match-specific**: `Bundle.league_goal_method_counts` pools
  every one of today's playing teams' own last `GOAL_METHOD_SAMPLE_GAMES_PER_TEAM` (10) matches
  (deduped by event id) into ONE shared distribution for the whole slate — a single match's own
  history is far too small a sample for a real 5-way categorical split. Below
  `GOAL_METHOD_MIN_SAMPLE` (10) total classified matches, this prop reports nothing at all.
- **Same Game Parlay (SGP)** — the real point of this whole expansion, and the only prop that
  changes the existing parlay math rather than adding a new pick type. Every goals-derived
  match prop above (Match Result, BTTS, Correct Score, Double Chance, Either to Score, Asian
  Handicap) is a function of the SAME `(home_goals, away_goals)` draw, so they are NOT
  independent of each other — a 3-0 home win has BTTS "No" every time, for instance — yet this
  project's own existing parlay math multiplies marginal probabilities and says so out loud
  (`print_report`: "Same-game legs are also correlated ... which this simple product ignores").
  `common/simulate.py`'s new `simulate_joint_predicates` draws `(h, a)` once per Monte Carlo
  trial and checks ALL of a parlay's legs against that SAME draw, capturing the real
  correlation instead of assuming independence. Verified live: a big home favorite (2.5 vs 0.6
  expected goals) combining "Home Win" + "BTTS No" shows a REAL joint probability of ~49.9% vs.
  a naive independent product of ~45.4% — the two legs are positively correlated (a lopsided
  win is more likely to come via a low-scoring scoreline than independence assumes), and the
  naive math would have understated it. Capped at 2 legs from the SAME match, both already
  Strong Play on their own — tighter than this project's general "2-3 leg" parlay guidance
  (see "Parlay construction" below), since combining legs invites over-reach even with real
  correlation math backing it. **Scope, stated plainly**: this only captures correlation among
  legs that are themselves functions of `(h, a)` — a player prop, Corners, or Goal Method leg
  combined with one of these is still treated as independent, since this build has no joint
  model spanning goals and those other stats. Documented in `simulate_joint_predicates`'s own
  docstring, not hidden.
- **Double Chance has a real Odds API market key, but isn't wired to it.** Corners
  (`alternate_totals_corners`) and Either to Score First (`player_first_goal_scorer`) both got
  real market wiring in `odds.py` because their shapes are well-founded pattern reuse (Corners
  mirrors the Over/Under `{point, price}` shape every player total market in this codebase
  already uses, just team-scoped; Either to Score First mirrors Anytime Goalscorer's already-
  verified one-sided shape, a sibling market in the same family). Double Chance's 3 outcomes
  aren't mutually exclusive and match no pattern already parsed anywhere in this codebase — and
  no `ODDS_API_KEY` was available in this environment to see a real response and get it right.
  Deferred rather than guessed; all 3 of Corners/Either-to-Score-First/Double-Chance's actual
  response *shapes* are unverified live either way (only the market *keys* were confirmed, via
  The Odds API's public docs) — treat the odds/edge path for all 3 as unverified until checked
  against a real response.

## Soccer HUB: Total Goals Over/Under (real, not fabricated; recorded 2026-09-16 build)

**One-line model addition, no new pipeline.** Total goals in a match = `home_exp + away_exp`
— the sum of two independent Poisson variables is itself Poisson with the combined mean, an
exact consequence of this module's own already-documented independence assumption (`core.py`'s
module docstring), not a new approximation. `checklist.py`'s `evaluate_match_props` computes
this sum inline (no new `Bundle` state, no new fetch) and feeds it straight into
`common.poisson.best_threshold` — the exact same N+-threshold pattern Corners and every
per-player Poisson prop in this project already use, rather than inventing a "closest-to-fair
line" search the way `asian_handicap_best_line` needed (that prop is a spread with two-sided
lines; this one is an ordinary count stat with a natural threshold).

**Team-only, unlike Corners.** `team`/`player` are both the matchup string (no individual to
name) — same shape as BTTS/Either-to-Score, and unlike those two, `total_goals` was put in
`TEAM_ONLY_PROPS` from the start so it renders as one clean line instead of a redundant
"matchup: matchup" (Corners has the same team==player shape but was never added to
`TEAM_ONLY_PROPS` — a pre-existing cosmetic quirk in Corners, left alone here since fixing it
wasn't part of this addition).

**`core.total_goals_tier`'s cutoffs are computed, not pulled from real data** — centered on
~2.6 combined expected goals (two exactly-average teams, each contributing the neutral
`league_averages()` fallback of 1.3), same "provisional until real data accumulates" honesty
as every other first-build tier in this module.

**Odds API wiring is UNVERIFIED live**, same caveat as Corners/Either-to-Score-First got on
2026-09-15: `totals` is a real, documented market key (confirmed via The Odds API's public
betting-markets docs, and it's their single most standard game-total key — used identically
across every sport they cover) but no `ODDS_API_KEY` was available in this environment to
confirm its actual response shape. It reuses the exact same `{point, price}` Over/Under
parsing branch Corners already has in `odds.py` (generalized to take either market's prop
key) — if that shape turns out to be wrong for one of these two markets, it's wrong for both,
so the first real `--odds` pull against either should double as verification for the other.

## Simulations (Monte Carlo; recorded 2026-09-11 build)
`--simulate` (plus `--sim-trials`, default 10,000) runs a Monte Carlo batch alongside the
closed-form model and attaches a plain-English narrative to each pick — see `common/
simulate.py` and `common/narrative.py`. **Currently wired for Soccer's match-level props only**
(`match_result`/`ml`/`btts`/`correct_score`, in `sports/soccer/checklist.py`'s
`evaluate_match_props`) — MLB/NFL/CFB print a one-time `[warn]` and ignore the flag (each
sport's `finalize_args`), a real gap tracked here, not hidden.

**This is not a new predictive model.** `simulate_match_poisson(home_exp, away_exp, trials)`
draws repeated `(home_goals, away_goals)` pairs from the SAME independent-Poisson model
`sports/soccer/core.py`'s `goal_grid` already computes in closed form — a trial count
converges to the closed-form probability as trials → ∞ (see
`tests/common/test_simulate.py`'s consistency checks, which assert convergence within
statistical tolerance at a fixed seed, not exact equality). It exists for two things the
closed-form math alone doesn't give: a genuine "N of 10,000 trials" hit count to display, and
one consistent trial batch feeding match_result/btts/correct_score together instead of three
isolated closed-form calls.

**One simulation batch per game**, not one per market — computed once in
`evaluate_match_props` (if `args.simulate`) and read off by all three markets via
`_attach_simulation()`, mirroring `core.py`'s own "ONE shared model feeds match_result/btts/
correct_score" principle (see `core.py`'s module docstring).

**Recent-form backtest is NOT included** — the narrative's "M of the last K comparable matches
landed the same side" clause (`common.narrative.simulation_narrative`'s `recent_form`
parameter) is only rendered when a caller passes it; no sport currently pulls the per-market
game-log history needed to compute it, so it's omitted from the sentence rather than
fabricated as 0/0. Real follow-up work, not attempted here.

**Performance**: pure stdlib (`random` + `math`, no numpy/scipy — same constraint
`sports/soccer/core.py`'s own docstring states for the Poisson math it's built on). A Poisson
draw uses Knuth's product-of-uniforms method, fine for the small lambdas (usually well under 5)
any sport here ever produces; 10,000 trials × 2 draws/trial is on the order of tens of
milliseconds per game, only paid when `--simulate` is passed.

## Moneyline (real, not fabricated; recorded 2026-09-03 build)
A team-level game-winner pick, available as `ml` in all three sports' `--props`. It doesn't
fit the per-player pipeline every other prop uses — no roster loop, no `RELEVANT_POSITIONS`,
no `TIER_FN`/threshold-search, no injury gate (there's no player to verify). Each sport's
`checklist.py` has its own `evaluate_moneyline(b, game, out, teams_filter)`, called once per
game, that builds one entry per team.

**Methodology** — two well-established sabermetric formulas, both Bill James, not invented
for this project (see `common/team_rating.py`'s module docstring for the full citation):
- **Pythagorean expectation**: `win% = scored^k / (scored^k + allowed^k)` from each team's
  season-to-date scoring differential. `k` is `PYTHAGOREAN_EXPONENT` in each sport's
  `core.py` — MLB uses **1.83** (a commonly-cited refinement of James' original exponent-2
  version), NFL uses **2.37** (the commonly-cited Football Outsiders figure), CFB **borrows
  NFL's 2.37** since no equivalently well-established CFB-specific exponent exists — this is
  explicitly flagged as unverified-for-CFB, same honesty pattern as `ASSUMED_YARDAGE_CV`.
- **log5**: converts the two teams' independent win expectations into a head-to-head win
  probability. Symmetric (`log5(a,b) + log5(b,a) == 1`, tested).
- **No home-field-advantage adjustment.** Real and well documented in general, but without a
  verified sport-specific magnitude to cite (rather than a number pulled from memory), adding
  one would be exactly the fabrication hard rule 2 forbids. Stubbed at 0 in the same
  `scoring.score(tier, 0)` call every other stubbed factor uses — real follow-up work, not
  fabricated, not a per-run decision.
- `ml_tier(win_prob)` buckets the resulting probability into the same 5-tier vocabulary
  every prop uses (Elite ≥70%, Strong ≥60%, Above Average ≥53%, Average ≥45%, Modest below).
  The underdog side of a game will usually land in Average/Modest and get filtered by the
  verdict threshold — correct, not a bug.

**Data sources** — one new standings/record pull per sport, all live-verified:
`sports/mlb/mlb_api.get_standings(season)` (MLB Stats API), `sports/nfl/espn_api.get_standings()`
and `sports/cfb/espn_api.get_standings()` (ESPN). CFB's reuses the same two-call
`?group=80` + `?group=37` merge `teams.py` needs (see the CFB limitations section) and needed
a real bug fix during this build: its `stats` list repeats the same field names once per
split (Overall/Home/Away/vs Division/...) back to back — a naive `{name: value for ...}` dict
comprehension silently keeps the LAST split (usually all zeros) instead of the real
season-to-date Overall numbers. `parse_standings` takes the FIRST occurrence of each name
instead. Also found live: MLB's standings endpoint returns Arizona's nickname as "D-backs",
not "Diamondbacks" — added as a `sports/mlb/teams.py` alias (same bug class as hard rule 3).

**Odds**: the-odds-api.com's standard `h2h` market, same key across all three sports
(`sport/odds.py`'s `MARKETS["ml"] = "h2h"`, in a new `TEAM_MARKETS` set). Its outcomes are
shaped differently from every other market this tool parses — `outcomes[].name` is the TEAM
name itself, no `description`/`point`/yes-no label at all — so `parse_event_props` has a
genuinely separate branch for it, bucketing by `norm_team(o["name"])` into two paired entries
(one per team, each from that team's own win/lose perspective) so
`common.odds_math.consensus_yesno` devigs it exactly like a Yes/No market.

**Sample maturity is wildly different across sports right now** — MLB's standings reflect a
real ~130-game season (e.g. a team at 83-56 verified live); NFL and CFB are running on a
handful of games (NFL: 0-3; CFB: 0-1 for teams that haven't played yet this season, which
`pythagorean_win_pct` treats as a neutral 0.5 rather than crashing — verified live that this
produces large, mostly-meaningless model-vs-book edges for CFB teams with 0 games played, not
a bug, just no signal yet). Treat NFL/CFB moneyline edges as noise until more games
accumulate, same framing as their player-prop tiers. Also worth knowing: this model is
**season-level team strength only** — it does not adjust for that day's starting
pitcher/lineup, which matters enormously for MLB specifically; a large edge_pts on an MLB
moneyline pick may just mean the model doesn't know who's pitching, not that the market is
wrong.

## Head-to-head (real, not fabricated; recorded 2026-09-08 build)
"Last meetings" trend data, all four sports, inspired by a competitor site's H2H cards.
Display-only context attached to each evaluated game's header (`game_headers[i]["h2h"]`) —
**not fed into scoring/tier/verdict**, a deliberate scope decision (see below), and not shown
in the web UI's pre-run BUILD-stage matchup cards (only after a run, alongside the existing
"games evaluated" list).

**Real, sport-specific lookback caps — not "fetch until 5 is found."** How often two
specific teams actually play each other varies enormously by sport, verified live before
building anything: MLB and Soccer (same-league opponents) always have a recent 5, so a
modest lookback suffices. NFL and CFB do NOT — verified live: Seahawks vs Jets (non-division)
needed to reach back to **2012** for 5 meetings; Alabama vs Oregon (non-conference) needed
**2001**. Presenting either as a "recent trend" would be misleading, not useful. Each sport's
`get_head_to_head(team_a, team_b, ..., limit=5, lookback_years=N)` therefore caps its
lookback (`sports/mlb/mlb_api.py`: 3 years; `sports/soccer/espn_api.py`: 4 years;
`sports/nfl/espn_api.py` and `sports/cfb/espn_api.py`: 6 years) and returns **fewer than 5
(even zero) when that's what's real**, rather than reaching further back to force a count —
confirmed live for both a real division-rival pair (5 found, recent) and a real non-division
pair (correctly returns fewer, not padded with decade-old games).

**A real, undocumented MLB Stats API bug found live while building this**: the `/schedule`
endpoint's `startDate`/`endDate` range silently returns FEWER, OLDER results the WIDER the
span gets — reproduced with a cache-free direct request: a 2023-2026 span topped out at
2024-07-28, while the SAME endpoint queried one calendar year at a time returned complete,
correct results through the real current date every time. `mlb_api.get_head_to_head` queries
one season at a time for exactly this reason — never pass a multi-year `startDate`/`endDate`
range to this endpoint again without re-verifying this behavior first.

**Not fed into scoring, on purpose.** Whether H2H should influence a verdict is a real,
separate question — the same kind of "is this signal trustworthy enough to affect Strong
Play" investigation already done for soccer's `edge_factor` (see the Soccer HUB section's
2026-09-08 entry), not something to bundle into this build without doing that analysis
first. If wired in later, do the same live-reliability check before trusting it.

**Data sources**: MLB uses the official Stats API's `teamId`+`opponentId`+date-range filter
on the same `/schedule` endpoint used elsewhere (real final scores included directly, no
second endpoint). NFL/CFB/Soccer fetch one team's own `.../teams/{espn_id}/schedule?season=N`
per season (no server-side opponent filter on this endpoint, unlike MLB's) and filter
client-side for the opponent, season by season, stopping early once `limit` meetings are
found. Soccer's version is `league`-scoped like every other function in that module and uses
raw ESPN abbreviations directly (no `norm_team` call), matching `parse_schedule`'s existing
convention there — this module's alias-reconciliation problems are all cross-source
(Odds API/RotoWire vs ESPN), not ESPN-internal.

## Tennis (real, not fabricated; recorded 2026-09-18 build)
ATP + WTA (Grand Slams included via The Odds API), two match-level props: `ml` (Match
Winner) and `total_games` (Over/Under on the match's total games). Built after live research
into all 7 sources the user named (ausopen.com/rolandgarros.com/wimbledon.com/usopen.org/
atptour.com/wtatennis.com/itftennis.com) found none of them offer a usable public API path —
see below for what was actually confirmed live and what this build uses instead.

**Why none of the 7 named sources work directly**: the 4 Grand Slam sites are locked into an
exclusive IBM SlamTracker/watsonx sponsorship (no public API). atptour.com returned 403
Forbidden on every live probe (rankings page, live-scores page), even with a full browser
User-Agent — active bot protection, not pursued further. itftennis.com's own structured API
product is the World Tennis Number (WTN) system, aimed at recreational players and requiring
an emailed credential request — not a fit for professional-tour props, so ITF/lower-tier
events are OUT of scope, not merely deferred.

**What this build actually uses instead, all live-verified**:
- **The Odds API is the schedule source, not just the `--odds` edge source** — a real,
  documented divergence from every other sport. No free live tennis schedule exists anywhere
  this build found, so `sports/tennis/checklist.py`'s `Bundle` always calls
  `odds.get_active_tournaments()`/`get_events()` regardless of `--odds`, and tennis requires
  `ODDS_API_KEY` unconditionally (`sports/tennis/__init__.py`'s `finalize_args` raises a clear
  error if it's missing, even without `--odds`). `--odds` still means what it means
  everywhere else: it gates the separate, billed `get_event_props()` pull for real edge.
- **Tennis has no stable sport_key, confirmed live** — The Odds API keys it per tournament
  (`tennis_atp_us_open`, `tennis_wta_wimbledon`, ...; 45 known keys during this build's
  research, only whichever tournament(s) are actually being played carrying `active: true` at
  any moment — confirmed live: only `tennis_wta_guadalajara_open` was active the day this was
  built). `sports/tennis/odds.py`'s `get_active_tournaments()` discovers this dynamically via
  `/v4/sports` instead of a hardcoded constant. A tennis event's `home_team`/`away_team` are
  the two PLAYER names directly (confirmed live) — this module calls them `player_a`/
  `player_b` throughout, never `home`/`away` (there's no home/away in tennis).
- **`h2h`/`totals` market shapes are inferred from established precedent, not re-verified
  live this session** — a real, disclosed limitation: this account's Odds API quota was
  exhausted mid-verification. `ml` follows the exact shape MLB's own `h2h` moneyline market
  already uses live in this codebase (`outcomes[].name` = the entity's own name, no
  `description`/`point`); `total_games` follows the same Over/Under + `point` + `price` shape
  every other sport's totals-style market already uses. Re-verify both live the first time
  the quota resets, before fully trusting a real edge number against them.
- **Surface-adjusted Elo, calibrated from a real historical dataset, not invented math** —
  see `sports/tennis/elo.py`'s module docstring for the full methodology (standard logistic
  Elo, K=32, a separate rating per surface blended with the overall rating via a shrinkage
  weight, same regression-to-the-mean idea as soccer's `team_strengths`). A REAL, live finding
  this build: the original `JeffSackmann/tennis_atp`/`tennis_wta` GitHub repos are GONE
  (confirmed live via `api.github.com/users/JeffSackmann` — exactly 1 public repo remains
  today). A community archival mirror exists instead, current through 2026 and preserving the
  same CC BY-NC-SA 4.0 (NonCommercial) license: `github.com/Aneeshers/tennis-sackmann-archive`
  — this is what `elo.py` actually pulls from. Ratings are computed OFFLINE
  (`python -m sports.tennis.elo build`) from the last 7 seasons of real match results and
  cached to `.cache/tennis_elo/*.json`; the live pipeline only reads the cache. Re-run the
  build periodically as new results accumulate — nothing does this automatically.
  Sanity-checked live against real known rankings after building: top-10 ATP and WTA both
  came out correct (Sinner/Alcaraz/Zverev/Djokovic; Sabalenka/Rybakina/Swiatek/Gauff) — but
  also surfaced a real, known Elo-with-no-decay artifact (Ashleigh Barty, retired since 2022,
  still rated #8 WTA) worth knowing about even though it's harmless in practice (never queried
  for a player with no live match).
- **Surface data for BOTH tours now comes from BallDontLie (`sports/tennis/balldontlie.py`),
  added 2026-09-18** — this replaced an earlier WTA-only fix (a hidden `api.wtatennis.com`
  endpoint, discovered by grepping WTA's rendered site HTML the same way ESPN's hidden
  endpoints were found elsewhere in this project) that had no ATP equivalent at all, since
  ATP's own site blocks scraping. Researched against 6 named providers (SportsDataIO,
  Sportradar, The Odds API, BallDontLie, JeffSackmann's archive, Enetpulse) — SportsDataIO/
  Sportradar/Enetpulse are all enterprise contact-sales products (~$500-1,000+/mo per
  third-party estimates), not obtainable for a personal tool; BallDontLie is the one
  genuinely self-serve option (published pricing, real free tier). **Confirmed live with the
  user's real API key**: this key is Free tier only (`/players`/`/tournaments`/`/rankings`
  return 200 for both `atp/v1/` and `wta/v1/`; `/matches`/`atp_race`/`match_stats`/
  `player_career_stats`/`head_to_head`/`odds`/`odds/opening` all return 401 — those need a
  paid All-Star ($9.99/mo/sport) or GOAT ($39.99/mo/sport) upgrade this key doesn't have, and
  stay real, documented future work: live match tracking, real per-match serve/return stats
  for the Elo model, a real head-to-head endpoint, and a second odds feed with opening lines
  for line-movement detection). The Free tier's `/tournaments` endpoint carries a real
  `surface` field for BOTH tours — confirmed live against 2025 season data matched to
  real-world knowledge (Australian Open/Miami Open/Dubai correctly "Hard"; Rio Open/Argentina
  Open/Chile Open correctly "Clay" — only team-format events like United Cup/Davis Cup show
  `null`, a reasonable exception, not a data gap). `BALLDONTLIE_API_KEY` is optional, unlike
  `ODDS_API_KEY` — every function in `balldontlie.py` degrades to `None`/`[]` if it's unset or
  a call fails, so tennis still runs (with `surface=None`, same as before this fix) without
  it. **Real, confirmed rate limit**: Free tier is 5 requests/minute — hit a live 429 after
  ~12 rapid probe calls during this build. Every call is cached to disk with a 24h TTL; never
  loop these live.

**Scope decision: match-level props only (`ml`, `total_games`) for v1 — no per-player stat
props (aces, double faults, etc.), and this is a real, structural gap, not a lighter version
of every other sport's "single injury source" caveat.** No injury or withdrawal source of any
kind was found for either tour — no ESPN-style structured feed, no RotoWire-style news page.
Hard rule 1 means a per-player stat prop would need a verified injury/withdrawal gate before
it could ship honestly. `ml`/`total_games` are match-level (same category as every other
sport's moneyline/match_result — no individual player being recommended), so they need no
injury gate, same reasoning as everywhere else that carve-out already applies. There's also
no `teams.py` — tennis has no roster/team abstraction, just a rotating field of individual
players — and no `--teams` flag; `--players` filters by player name instead, and
`--tournament` narrows to one specific currently-active Odds API sport_key when more than one
tournament is running (both optional; default is every currently active match).

**A real edge_factor, not a stub, with a real trust gate** — same reachability fix already
proven for soccer (`sports/tennis/core.py`'s `edge_factor`, `TRUSTED_MATCH_COUNT = 20`).
Tennis's real trust signal is each player's own total Elo-rated match count from the offline
build (there's no "season" the way a league has games-played) — a large edge only unlocks
Strong Play once both players have enough real match history behind their rating to trust it,
same "don't manufacture false confidence from a thin sample" reasoning as soccer's
`TRUSTED_SAMPLE_GAMES`.

**Web UI real divergences** (`webapp.py`'s `SPORTS["tennis"]` entry, `templates/index.html`):
`team_choices` is an empty list (no roster to check against — the existing non-soccer
team-checkbox markup degrades gracefully to an empty grid, replaced with an explanatory note
instead), the header's date dropdown is disabled and shows "Currently active" for tennis
(there's no per-date schedule to pick, see above), and `--season` is accepted-and-ignored by
`sports/tennis/__init__.py`'s parser purely because the Advanced panel's Season field isn't
sport-scoped in the template and always posts a value regardless of sport — a real, minor
accommodation, not a sign tennis has a season concept.

**Tournament-tier expansion research, 2026-09-19 build — most of it a real dead end, one
real win.** The user asked to add coverage for WTA 125, ATP Challenger, ITF World Tennis
Tour, UTR Pro Series, Davis Cup, and the Billie Jean King Cup (from a report about
BetPawa/1xBet's coverage whose provenance was unclear and which turned out to contain at
least one unverifiable claim). Checked live, not assumed:
- **BetPawa itself has no public API and is actively bot-protected** (Cloudflare Turnstile +
  ThumbmarkJS device fingerprinting) — not pursued; scraping a licensed gambling operator's
  deliberately-hardened site is out of scope regardless of technical feasibility.
- **The Odds API has zero coverage** for any of the 6 requested tiers (checked every
  title/key in `/v4/sports?all=true` for "challenger"/"itf"/"utr"/"davis"/"billie"/"125" —
  no matches).
- **BallDontLie's free tier confirms WTA 125 tournament metadata is real** (`category: "WTA
  125"`), but actual match schedules need its paid All-Star tier, unconfirmed whether that
  tier even includes 125-level matches.
- **UTR Sports has a real API (Engage API) but it's gated behind a $250 non-refundable
  application fee and requires being a recognized club/academy/platform/governing body** —
  not available to an individual, confirmed via their own developer-application page.
- **ITF World Tennis Tour and Davis Cup/Billie Jean King Cup**: no evidence of coverage found
  anywhere checked (The Odds API, BallDontLie, or ESPN, see below). Davis Cup/BJK Cup are also
  a genuinely different data shape regardless (best-of-5 team ties with multiple individual +
  doubles rubbers, not the 1v1 match every tennis prop here assumes) — real follow-up work
  if a source is ever found, not a quick addition.
- **ESPN's `tennis` vertical (`site.api.espn.com`, the same hidden-API host already used for
  NFL/CFB/NHL/Soccer) is the one real find — but only for WTA 125, not ATP Challenger.** Two
  real corrections happened getting here, kept in `sports/tennis/espn_api.py`'s module
  docstring rather than silently cleaned up: an initial "ATP Challenger" sighting (an event
  called "Open Occitanie" with unrecognized player names) turned out, on cross-checking
  against BallDontLie's authoritative `category` field, to be a real ATP 250 — re-verified
  properly by diffing two full weeks of ESPN's `atp` scoreboard against BallDontLie's known
  main-tour list (exact match, zero extras both weeks) — **ESPN's ATP coverage is main-tour
  only, nothing new there.** ESPN's `wta` scoreboard genuinely does carry WTA 125 matches
  though, confirmed twice ("Tolentino 125", "Ankara 125", cross-checked against BallDontLie's
  category tag for the same events).
- **A second correction, on the model side**: Jeff Sackmann's archive does NOT separately
  track WTA 125 results — its real `tourney_level` codes (`D, F, G, I, O, P, PM, W`) don't
  include one, and the closest-sounding code (`I`, "International") turned out to be today's
  WTA 250s (Auckland/Birmingham/Nottingham/Hobart — 1 city overlap out of ~25 vs ~36 real
  125-tier names checked against BallDontLie). So a WTA-125 match only gets a real Elo pick
  when BOTH players have genuine tour-level (250+) crossover history in `elo.py`'s own
  7-season window — live-verified this is real but partial (8 of 16 real matches on a sampled
  date had both players rated) — a 125-only specialist correctly produces no pick, same
  never-fabricate behavior as CFB's roster-turnover games (see the CFB limitations section).
- **A real, separate bug found and fixed while building this**: ESPN's `dates=YYYYMMDD`
  scoreboard parameter scopes which TOURNAMENTS are returned, but each returned event still
  lists its FULL multi-day bracket — including already-COMPLETED matches from days earlier
  (confirmed live: querying "today" returned a real match dated 5 days prior,
  `status.type.state: "post"`). `sports/tennis/espn_api.py`'s `parse_scoreboard` filters to
  `state == "pre"` only — recommending a pick against an already-decided match would have
  been a real, serious correctness bug, not a cosmetic one.
- **Implementation**: `sports/tennis/checklist.py`'s `Bundle` merges ESPN's `wta` scoreboard
  in alongside The Odds API's events, deduped by the unordered normalized player-name pair so
  a main-tour match already covered by the Odds API never gets a duplicate ESPN-sourced
  entry. ESPN-only events carry `tournament_key: None`; `props_for_event` returns `{}`
  immediately for them (no Odds API tournament to price against) rather than attempting a
  lookup, so they always render as explicit model-only picks (`note` gets a "model only, no
  odds coverage for this tournament" suffix) — never a silently-missing edge line.

## Watchlist
"Dinger Tuesday" 18: Kyle Schwarber, Pete Crow-Armstrong, Pete Alonso, Ben Rice, Yordan Alvarez,
Mike Trout, Manny Machado, Junior Caminero, Hunter Goodman, Francisco Lindor, Rafael Devers,
Munetaka Murakami, Juan Soto, CJ Abrams, Cal Raleigh, Willson Contreras, Jeremy Peña, Trea Turner.
When the user says "run Dinger Tuesday" / "the 18", run `/prop-checklist` for all teams playing and
filter output to these names (plus report any of them blocked by the gate).

## Parlay construction (learned 9/1/2026: 11 of 13 legs hit, parlay still lost)
- Never put a Total Score = 1 leg into a multi-leg bet. Use `--min-score 2` for any parlay leg,
  `--min-score 4` (Strong Play only) for anything beyond 3 legs. The two legs that failed on 9/1
  were the two lowest-scored on the board; the tool ranked them last and they were still parlayed.
- Always run `--parlay-math` before recommending a multi-leg structure and show the joint
  probability. 13 legs at 60-70% each is ~0.5% joint -- a lottery ticket no matter how good the picks.
- With `--odds`, prefer legs with positive edge as singles or 2-3 leg parlays over long SGP+ chains.

## Calibration constants (don't retune ad hoc)
MLB tier cutoffs and matchup factors live in `sports/mlb/core.py` (league-average ERA 4.16 with a
±0.35 margin for pitcher vulnerability, etc.). Poisson threshold confidence (0.55) is in
`common/poisson.py` and applies to every sport's count-shaped props. Each sport's
`PYTHAGOREAN_EXPONENT` (moneyline's win% formula — MLB 1.83, NFL 2.37, CFB borrows NFL's) lives
in that sport's own `core.py`. Soccer's tier cutoffs (goals/assists/shots rates, plus
match_result/btts/correct_score probability tiers) live in `sports/soccer/core.py`, calibrated
against the goal-expectancy model's own baseline output — see the Soccer HUB section. NFL's
`opponent_vuln`/`recent_form_factor` z-score threshold (`_Z_THRESHOLD = 0.5`, half a standard
deviation) lives in `sports/nfl/core.py`, verified live against the full 2025 season's
observed defense-EPA-allowed spread (pass-defense std ~0.121, rush-defense std ~0.063) — the
threshold itself is a fixed 0.5, but the std it's measured against is computed live each run
from `sports/nfl/nflverse.py`, not hardcoded. Soccer's `SHRINKAGE_GAMES = 4` (small-sample
regression-to-the-mean for `team_strengths`) and `TRUSTED_SAMPLE_GAMES`/`TRUSTED_SAMPLE_STARTS
= 8` (the games-played floor gating whether `edge_factor` can escalate to Strong-Play-enabling
magnitude) live in `sports/soccer/core.py` — both proportionally match NFL's `MIN_G=4`/CFB's
`MIN_G=3`/MLB's `MIN_G_HITTER=40` (~25% of a season), not new arbitrary numbers — see the
Soccer HUB section's 2026-09-08 entry for the live findings that drove them.
`core.CORNERS_MIN_SAMPLE_GAMES = 3`, `checklist.CORNERS_SAMPLE_GAMES = 10`,
`checklist.GOAL_METHOD_SAMPLE_GAMES_PER_TEAM = 10`, `checklist.GOAL_METHOD_MIN_SAMPLE = 10`,
and `core.ASIAN_HANDICAP_LINES` are the 5 new tunables from the 2026-09-15 Soccer HUB
expansion — see that section for what each one gates and why. Head-to-head's
per-sport `lookback_years` (MLB 3, Soccer 4, NFL/CFB 6) live in each sport's own
`get_head_to_head` — see the Head-to-head section for the live research (2012/2001 lookback
tests) that set NFL/CFB's cap specifically. Tennis's Elo constants (`K_OVERALL`/`K_SURFACE =
32`, `SURFACE_FULL_WEIGHT_MATCHES = 20`, `SEASONS_BACK = 7`) live in `sports/tennis/elo.py`,
and `ml`/`total_games`'s tier cutoffs plus `TRUSTED_MATCH_COUNT = 20` live in
`sports/tennis/core.py` — see the Tennis section for the reasoning. Change any of these
deliberately, with a note, not per run.

## Scheduling
Claude Code routines can run this daily. Routines only see skills committed under `.claude/skills/`
in this repo (not `~/.claude/skills/`), so keep skills here. Suggested routine prompt:
"Run /prop-checklist for today with --odds --form for all teams, then summarize in the standard format."
