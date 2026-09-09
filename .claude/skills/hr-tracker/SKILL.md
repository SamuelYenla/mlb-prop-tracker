---
name: hr-tracker
description: Build or refresh the MLB Home Run Prop Tracker Excel workbook (All Hitters, Top HR Threats, Game-Day Checklist, Methodology) from the shared data layer. Use when the user asks to refresh/rebuild/update their "HR tracker" or "HR prop sheet", or wants the home-run workbook regenerated. For picks and verdicts, prefer /prop-checklist; this skill produces the spreadsheet artifact.
---

# /hr-tracker

1. Pull current hitting stats into a CSV the builder expects:
   `python -c "from sports.mlb import mlb_api; import pandas as pd; pd.DataFrame(mlb_api.get_hitting_stats(2026)).query('G>=40').to_csv('output/hitters.csv',index=False)"`
   (Baseball-Reference `read_html` is an acceptable fallback; keep column names identical.)
2. Optional checklist rows -> `output/checklist.csv` (schema in the script docstring).
3. `python build/build_hr_tracker.py --data output/hitters.csv --out output/MLB_HR_Prop_Tracker.xlsx [--checklist output/checklist.csv --game-note "..."]`
4. `python build/recalc.py output/MLB_HR_Prop_Tracker.xlsx` -- confirm `total_errors: 0` (skips if no LibreOffice).
5. Present the file.

Metrics are fixed (AB/HR tiers Elite<=15 ... Modest>30; Est. Game HR% = 1-EXP(-HR/G)). Don't retune per run.
Every player on the checklist must have passed the injury gate (`common.injury_gate.InjuryGate`, fed by
`sports.mlb.injuries.build_gate`) first -- the
checklist CSV should never contain a blocked name.
