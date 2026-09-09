---
name: k-tracker
description: Build or refresh the MLB Pitcher Strikeout Prop Tracker Excel workbook (All Starters, Top K Threats, Game-Day K Checklist with auto-computed opponent strikeout vulnerability, Methodology). Use when the user asks to refresh/rebuild their "K tracker" or "strikeout prop sheet", or for a pitcher-Ks workbook. For picks, prefer /prop-checklist with `k` in --props.
---

# /k-tracker

1. Starters CSV (`Rank,Player,Throws,Team,ERA,G,GS,IP,H,BB,SO`) from `mlb_api.get_pitching_stats(season)`
   filtered to GS>0; `Throws` from `mlb_api.get_person(id)["throws"]`. IP stays in baseball notation (X.1/X.2).
2. Team K% CSV (`Team,PA,SO`) by aggregating `mlb_api.get_hitting_stats(season)` per team.
3. `python build/build_k_tracker.py --data output/pitchers.csv --teams output/team_k.csv --out output/MLB_K_Prop_Tracker.xlsx [--checklist output/k_checklist.csv]`
4. `python build/recalc.py output/MLB_K_Prop_Tracker.xlsx` -- confirm zero errors.

Opponent K-vulnerability resolves automatically in the workbook from the embedded team table (>=23% K = +1,
20-23 = 0, <20 = -1). A reliever making his first start has GS=0; the builder falls back to K/9 scaled to
5 innings -- flag it as an unknown quantity in the notes.
