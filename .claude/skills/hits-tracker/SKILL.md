---
name: hits-tracker
description: Build or refresh the MLB Hits / Hits+Runs+RBI Prop Tracker Excel workbook (All Hitters with separate Hits and H+R+RBI tiers, a multi-prop Game-Day Checklist, Methodology). Use when the user asks for the hits workbook, the "H+R+RBI sheet", or to rebuild the hits/combined-stat tracker. For picks, prefer /prop-checklist with hits/hrr/rbi in --props.
---

# /hits-tracker

1. Hitters CSV (`Player,Team,Bats,G,AB,H,R,RBI,AVG`) from `mlb_api.get_hitting_stats(season)` + `get_person` for Bats.
2. Optional checklist CSV (`Player,PropType,Opponent,InLineup,Platoon,PitcherVuln,Park,Weather,RecentForm`);
   PropType is exactly `Hits` or `H+R+RBI`; the same player may appear once per prop type.
3. `python build/build_hits_tracker.py --data output/hitters.csv --out output/MLB_Hits_HRR_Tracker.xlsx [--checklist ...]`
4. `python build/recalc.py output/MLB_Hits_HRR_Tracker.xlsx` -- confirm zero errors.

Tiers: Hits by H/G (Elite>=1.10 ... Modest<0.78); H+R+RBI by (H+R+RBI)/G (Elite>=2.35 ... Modest<1.70).
Player names in the checklist must match the data exactly -- run them through `common.names.norm_name`
on both sides if in doubt; accents and "Jr." have caused silent lookup failures before.
