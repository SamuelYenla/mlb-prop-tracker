---
name: prop-checklist
description: Run the unified MLB game-day prop checklist for a date and set of teams -- Hits, Hits+Runs+RBI, RBI, Home Run, Laser, Moonshot, and pitcher Strikeouts -- with a hard injury gate, live schedule/stats/weather, optional posted-line edge (The Odds API) and Statcast (Baseball Savant). Use whenever the user asks for prop picks, a checklist, "run the play", "Dinger Tuesday", "who should I look at tonight", or names a game/team and a stat category. This is the primary entry point; the hr-tracker / k-tracker / hits-tracker skills build the Excel workbooks on top of the same data layer.
---

# /prop-checklist

Run `python run_checklist.py` from the repo root. Never assemble picks by hand -- the injury
gate and abbreviation normalization only protect you if the script does the work.

## Invocation patterns
- "run the play tonight" / "Dinger Tuesday" -> `python run_checklist.py --props hits hrr hr --odds --form`
  (add `--statcast` and `laser moonshot` if the user wants those categories; add `k` for pitchers)
- "run it for Rangers, Dodgers, Phillies" -> `--teams TEX LAD PHI`
- specific date -> `--date YYYY-MM-DD` (defaults to today)
- Use `--teams` codes: ARI ATH ATL BAL BOS CHC CHW CIN CLE COL DET HOU KCR LAA LAD MIA MIL MIN NYM NYY PHI PIT SDP SEA SFG STL TBR TEX TOR WSN
  (aliases like WSH/SD/TB/KC/CWS/SF/AZ are accepted and normalized -- this exact drift caused bugs before)

## Reading the output
- Only Consider / Strong Play rows print. Format is the user's standing preference:
  `Team: Player N+ Category   [verdict | model % | book line @ fair % | edge +X pts]`
- **Blocked** list at the bottom = injury gate hits. Report these to the user every time; knowing who
  is OUT is as valuable as the picks. If the gate blocks someone the user expected, that's the tool
  working, not a bug.
- `edge` = model P(over) minus vig-free book P(over), in percentage points. Positive = the model likes
  the over more than the market does. Treat < +3 pts as noise.
- `LOW SAMPLE` on a Laser/Moonshot = fewer than 8 HR on the season behind the share; say so.
- Home Run rows use the matchup verdict, not a 55% bar (HR base rates are lower). Explain that if asked.

## Parlay guardrails
- `--min-score 2` for any leg going into a parlay; `--min-score 4` beyond 3 legs.
- `--parlay-math` prints the joint model probability of the printed legs and fair odds. Show it.
  If the user is building a 10+ leg chain, say plainly that the joint probability is a lottery ticket.

## Hard rules (do not override)
1. Never present a player the script didn't output. Never re-add a blocked player.
2. Never produce Laser/Moonshot without `--statcast` -- the script won't, and neither should you.
3. If the run prints "[injury-gate] ... unavailable" for BOTH sources it raises and stops. Do not
   "work around" it by reasoning from season stats. Tell the user the gate had no data.
4. State plainly what wasn't pulled (no `--odds` = no edge; no `--form` = no recent-form factor).
5. Lineups aren't official until ~2-3h before first pitch. Recommend a final check for anything close.

## When it fails on first live run
The fetch layer was written against documented API shapes and fixture-tested, not live-tested.
If a parser raises, capture the raw response (`.cache/` has it) and fix the `parse_*` function --
the pure parse functions in `data/` are the only things that should need touching.
