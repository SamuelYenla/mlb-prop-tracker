#!/usr/bin/env python3
"""
Build the MLB Hits / Hits+Runs+RBI Prop Tracker workbook.
Reuses the same hitter CSV as build_tracker.py (mlb-hr-tracker) -- same Player/Team/
Bats/G/AB/R/H/RBI columns -- but with its own tier logic for these two prop types.

Usage:
    python build_hits_rbi_tracker.py --data hitters.csv --out Hits_Tracker.xlsx
    python build_hits_rbi_tracker.py --data hitters.csv --checklist checklist.csv --out Hits_Tracker.xlsx

--checklist (optional) CSV header:
    Player,PropType,Opponent,InLineup,Platoon,PitcherVuln,Park,Weather,RecentForm
    PropType is "Hits" or "H+R+RBI" -- same player can appear twice, once per prop type.
"""

import argparse
import math

import pandas as pd
from openpyxl import Workbook
from openpyxl.formatting.rule import ColorScaleRule, FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

HEADER_FONT = Font(name="Arial", bold=True, color="FFFFFF", size=10)
HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
BASE_FONT = Font(name="Arial", size=10)
TITLE_FONT = Font(name="Arial", bold=True, size=14)
SUB_FONT = Font(name="Arial", italic=True, size=10)
NOTE_FONT = Font(name="Arial", italic=True, size=9)
TIER_COLORS = {"Elite": "C6EFCE", "Strong": "E2EFDA", "Above Average": "FFF2CC",
                "Average": "FCE4D6", "Modest": "F2F2F2"}
TIERS_REF = [("Elite", 2), ("Strong", 1), ("Above Average", 0), ("Average", -1), ("Modest", -2)]


def style_header_row(ws, row, headers, start_col=1):
    for i, h in enumerate(headers, start=start_col):
        c = ws.cell(row=row, column=i, value=h)
        c.font = HEADER_FONT
        c.fill = HEADER_FILL
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def build_all_hitters(wb, df):
    ws1 = wb.active
    ws1.title = "All Hitters"
    headers1 = ["Player", "Team", "Bats", "G", "AB", "H", "R", "RBI", "AVG",
                "H per G", "Hits Tier", "H+R+RBI per G", "HRR Tier"]
    col_idx1 = {h: i + 1 for i, h in enumerate(headers1)}

    def col1(h):
        return get_column_letter(col_idx1[h])

    style_header_row(ws1, 1, headers1)
    ws1.row_dimensions[1].height = 28

    raw_cols = ["Player", "Team", "Bats", "G", "AB", "H", "R", "RBI", "AVG"]
    last_row1 = len(df) + 1
    for i, row in df.iterrows():
        r = i + 2
        for h in raw_cols:
            val = row[h]
            if val is None or (isinstance(val, float) and math.isnan(val)):
                val = None
            ws1.cell(row=r, column=col_idx1[h], value=val).font = BASE_FONT
        ws1.cell(row=r, column=col_idx1["H per G"],
                 value=f"=IFERROR({col1('H')}{r}/{col1('G')}{r},0)").font = BASE_FONT
        hpg = f"{col1('H per G')}{r}"
        hits_tier_f = (f'=IF({hpg}>=1.10,"Elite",IF({hpg}>=0.98,"Strong",'
                       f'IF({hpg}>=0.88,"Above Average",IF({hpg}>=0.78,"Average","Modest"))))')
        ws1.cell(row=r, column=col_idx1["Hits Tier"], value=hits_tier_f).font = BASE_FONT
        ws1.cell(row=r, column=col_idx1["H+R+RBI per G"],
                 value=f"=IFERROR(({col1('H')}{r}+{col1('R')}{r}+{col1('RBI')}{r})/{col1('G')}{r},0)").font = BASE_FONT
        hrrpg = f"{col1('H+R+RBI per G')}{r}"
        hrr_tier_f = (f'=IF({hrrpg}>=2.35,"Elite",IF({hrrpg}>=2.10,"Strong",'
                      f'IF({hrrpg}>=1.90,"Above Average",IF({hrrpg}>=1.70,"Average","Modest"))))')
        ws1.cell(row=r, column=col_idx1["HRR Tier"], value=hrr_tier_f).font = BASE_FONT

    for h in ["G", "AB", "H", "R", "RBI"]:
        for r in range(2, last_row1 + 1):
            ws1.cell(row=r, column=col_idx1[h]).number_format = "0"
    for h in ["AVG"]:
        for r in range(2, last_row1 + 1):
            ws1.cell(row=r, column=col_idx1[h]).number_format = "#.000"
    for h in ["H per G", "H+R+RBI per G"]:
        for r in range(2, last_row1 + 1):
            ws1.cell(row=r, column=col_idx1[h]).number_format = "0.00"

    widths1 = {"Player": 20, "Team": 7, "Bats": 6, "G": 6, "AB": 6, "H": 6, "R": 6, "RBI": 6,
               "AVG": 7, "H per G": 9, "Hits Tier": 14, "H+R+RBI per G": 14, "HRR Tier": 14}
    for h, w in widths1.items():
        ws1.column_dimensions[col1(h)].width = w
    ws1.freeze_panes = "D2"
    ws1.auto_filter.ref = f"A1:{col1('HRR Tier')}{last_row1}"

    for tiercol in ["Hits Tier", "HRR Tier"]:
        tcol = col1(tiercol)
        rng = f"{tcol}2:{tcol}{last_row1}"
        for tname, hexcolor in TIER_COLORS.items():
            ws1.conditional_formatting.add(
                rng, FormulaRule(formula=[f'${tcol}2="{tname}"'], fill=PatternFill("solid", fgColor=hexcolor)))
    return ws1, col_idx1, last_row1


def build_checklist(wb, checklist_df, game_note, today_str):
    ws2 = wb.create_sheet("Game-Day Checklist")
    ws2["A1"] = "Game-Day Hits / H+R+RBI Checklist"
    ws2["A1"].font = TITLE_FONT
    ws2.merge_cells("A1:N1")
    default_note = ("Set Prop Type to 'Hits' or 'H+R+RBI' per row -- Season Tier pulls from the matching "
                     "tier column on 'All Hitters' automatically.")
    ws2["A2"] = game_note or default_note
    ws2["A2"].font = SUB_FONT
    ws2.merge_cells("A2:N2")

    headers2 = ["Date", "Player", "Prop Type", "Opponent / Probable Pitcher", "Season Tier", "Base Score",
                "In Lineup? (Y/N)", "Platoon Edge", "Pitcher Vulnerability", "Ballpark Factor", "Weather",
                "Recent Form", "Total Score", "Verdict"]
    col_idx2 = {h: i + 1 for i, h in enumerate(headers2)}

    def col2(h):
        return get_column_letter(col_idx2[h])

    HEADER_ROW = 4
    style_header_row(ws2, HEADER_ROW, headers2)
    ws2.row_dimensions[HEADER_ROW].height = 34

    ws2.cell(row=HEADER_ROW, column=16, value="Tier").font = HEADER_FONT
    ws2.cell(row=HEADER_ROW, column=16).fill = HEADER_FILL
    ws2.cell(row=HEADER_ROW, column=17, value="Base Score").font = HEADER_FONT
    ws2.cell(row=HEADER_ROW, column=17).fill = HEADER_FILL
    for i, (t, s) in enumerate(TIERS_REF, start=HEADER_ROW + 1):
        ws2.cell(row=i, column=16, value=t).font = BASE_FONT
        ws2.cell(row=i, column=17, value=s).font = BASE_FONT
        ws2.cell(row=i, column=17).number_format = "+0;-0;0"
    tier_ref_last = HEADER_ROW + len(TIERS_REF)

    note_row = tier_ref_last + 2
    ws2.cell(row=note_row, column=16, value="Prop Type must be exactly 'Hits' or 'H+R+RBI'.").font = NOTE_FONT
    ws2.merge_cells(start_row=note_row, start_column=16, end_row=note_row, end_column=20)
    ws2.cell(row=note_row + 1, column=16,
             value="Factor scores: -1 unfavorable, 0 neutral, +1 favorable. In Lineup=N forces Skip.").font = NOTE_FONT
    ws2.merge_cells(start_row=note_row + 1, start_column=16, end_row=note_row + 1, end_column=20)

    FIRST_DATA_ROW = HEADER_ROW + 1
    n_rows = len(checklist_df) if checklist_df is not None else 0
    LAST_DATA_ROW = FIRST_DATA_ROW + max(19, n_rows + 3)

    if checklist_df is not None and len(checklist_df):
        for i, row in checklist_df.iterrows():
            r = FIRST_DATA_ROW + i
            ws2.cell(row=r, column=col_idx2["Date"], value=today_str).font = BASE_FONT
            ws2.cell(row=r, column=col_idx2["Player"], value=row["Player"]).font = BASE_FONT
            ws2.cell(row=r, column=col_idx2["Prop Type"], value=row["PropType"]).font = BASE_FONT
            ws2.cell(row=r, column=col_idx2["Opponent / Probable Pitcher"], value=row["Opponent"]).font = BASE_FONT
            ws2.cell(row=r, column=col_idx2["In Lineup? (Y/N)"], value=row["InLineup"]).font = BASE_FONT
            for csv_col, header in [("Platoon", "Platoon Edge"), ("PitcherVuln", "Pitcher Vulnerability"),
                                     ("Park", "Ballpark Factor"), ("Weather", "Weather"),
                                     ("RecentForm", "Recent Form")]:
                val = row.get(csv_col)
                val = None if (val is None or (isinstance(val, float) and math.isnan(val))) else int(val)
                ws2.cell(row=r, column=col_idx2[header], value=val).font = BASE_FONT

    for r in range(FIRST_DATA_ROW, LAST_DATA_ROW + 1):
        # Season Tier: pick Hits Tier or HRR Tier column on All Hitters based on Prop Type
        d_f = (f'=IF($B{r}="","",IF($C{r}="Hits",'
               f'IFERROR(INDEX(\'All Hitters\'!$K:$K,MATCH($B{r},\'All Hitters\'!$A:$A,0)),"Check spelling"),'
               f'IF($C{r}="H+R+RBI",'
               f'IFERROR(INDEX(\'All Hitters\'!$M:$M,MATCH($B{r},\'All Hitters\'!$A:$A,0)),"Check spelling"),'
               f'"Set Prop Type")))')
        ws2.cell(row=r, column=col_idx2["Season Tier"], value=d_f).font = BASE_FONT
        e_f = (f'=IF($B{r}="","",IFERROR(INDEX($Q${HEADER_ROW + 1}:$Q${tier_ref_last},'
               f'MATCH($E{r},$P${HEADER_ROW + 1}:$P${tier_ref_last},0)),0))')
        ws2.cell(row=r, column=col_idx2["Base Score"], value=e_f).font = BASE_FONT
        total_col_letters = {c: col2(h) for c, h in [("F", "Platoon Edge"), ("G", "Pitcher Vulnerability"),
                                                        ("H", "Ballpark Factor"), ("I", "Weather"),
                                                        ("J", "Recent Form")]}
        base_col = col2("Base Score")
        lineup_col = col2("In Lineup? (Y/N)")
        platoon_col = col2("Platoon Edge")
        pitchervuln_col = col2("Pitcher Vulnerability")
        park_col = col2("Ballpark Factor")
        weather_col = col2("Weather")
        recentform_col = col2("Recent Form")
        l_f = (f'=IF($B{r}="","",IF(${lineup_col}{r}="N","N/A",'
               f'IF(ISNUMBER(${base_col}{r}),${base_col}{r},0)'
               f'+IF(ISNUMBER(${platoon_col}{r}),${platoon_col}{r},0)'
               f'+IF(ISNUMBER(${pitchervuln_col}{r}),${pitchervuln_col}{r},0)'
               f'+IF(ISNUMBER(${park_col}{r}),${park_col}{r},0)'
               f'+IF(ISNUMBER(${weather_col}{r}),${weather_col}{r},0)'
               f'+IF(ISNUMBER(${recentform_col}{r}),${recentform_col}{r},0)))')
        ws2.cell(row=r, column=col_idx2["Total Score"], value=l_f).font = BASE_FONT
        total_col = col2("Total Score")
        m_f = (f'=IF($B{r}="","",IF(OR($D{r}="Check spelling",$D{r}="Set Prop Type"),"Check Player/Prop Type",'
               f'IF(${lineup_col}{r}="N","Not in Lineup - Skip",'
               f'IF(ISNUMBER(${total_col}{r}),IF(${total_col}{r}>=4,"Strong Play",'
               f'IF(${total_col}{r}>=1,"Consider","Pass")),""))))')
        ws2.cell(row=r, column=col_idx2["Verdict"], value=m_f).font = BASE_FONT
        ws2.cell(row=r, column=col_idx2["Base Score"]).number_format = "+0;-0;0"
        ws2.cell(row=r, column=col_idx2["Total Score"]).number_format = "+0;-0;0"

    dv_prop = DataValidation(type="list", formula1='"Hits,H+R+RBI"', allow_blank=True)
    ws2.add_data_validation(dv_prop)
    dv_prop.add(f"{col2('Prop Type')}{FIRST_DATA_ROW}:{col2('Prop Type')}{LAST_DATA_ROW}")

    dv_lineup = DataValidation(type="list", formula1='"Y,N"', allow_blank=True)
    ws2.add_data_validation(dv_lineup)
    dv_lineup.add(f"{col2('In Lineup? (Y/N)')}{FIRST_DATA_ROW}:{col2('In Lineup? (Y/N)')}{LAST_DATA_ROW}")

    dv_factor = DataValidation(type="list", formula1='"-1,0,1"', allow_blank=True)
    ws2.add_data_validation(dv_factor)
    for h in ["Platoon Edge", "Pitcher Vulnerability", "Ballpark Factor", "Weather", "Recent Form"]:
        dv_factor.add(f"{col2(h)}{FIRST_DATA_ROW}:{col2(h)}{LAST_DATA_ROW}")
        for r in range(FIRST_DATA_ROW, LAST_DATA_ROW + 1):
            ws2.cell(row=r, column=col_idx2[h]).number_format = "+0;-0;0"

    vcol = col2("Verdict")
    vrng = f"{vcol}{FIRST_DATA_ROW}:{vcol}{LAST_DATA_ROW}"
    for verdict, color in [("Strong Play", "C6EFCE"), ("Consider", "FFF2CC"), ("Pass", "FCE4D6"),
                            ("Not in Lineup - Skip", "F2F2F2")]:
        ws2.conditional_formatting.add(
            vrng, FormulaRule(formula=[f'${vcol}{FIRST_DATA_ROW}="{verdict}"'],
                              fill=PatternFill("solid", fgColor=color)))

    widths2 = {"Date": 11, "Player": 18, "Prop Type": 11, "Opponent / Probable Pitcher": 30, "Season Tier": 13,
               "Base Score": 10, "In Lineup? (Y/N)": 14, "Platoon Edge": 11, "Pitcher Vulnerability": 15,
               "Ballpark Factor": 12, "Weather": 9, "Recent Form": 11, "Total Score": 10, "Verdict": 18}
    for h, w in widths2.items():
        ws2.column_dimensions[col2(h)].width = w
    ws2.column_dimensions["P"].width = 14
    ws2.column_dimensions["Q"].width = 11

    ws2.freeze_panes = f"B{FIRST_DATA_ROW}"
    return ws2


def build_methodology(wb):
    ws3 = wb.create_sheet("Methodology & Notes")
    ws3.column_dimensions["A"].width = 34
    ws3.column_dimensions["B"].width = 92

    def write_block(row, title, body_lines):
        c = ws3.cell(row=row, column=1, value=title)
        c.font = Font(name="Arial", bold=True, size=11, color="1F4E78")
        row += 1
        for line in body_lines:
            cell = ws3.cell(row=row, column=1, value=line)
            cell.font = BASE_FONT
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            ws3.merge_cells(start_row=row, start_column=1, end_row=row, end_column=2)
            if len(line) > 60:
                ws3.row_dimensions[row].height = 15 * max(1, math.ceil(len(line) / 115)) + 4
            row += 1
        return row + 1

    r = 1
    ws3.cell(row=r, column=1, value="Methodology & Notes -- Hits / H+R+RBI Tracker").font = TITLE_FONT
    r += 2
    r = write_block(r, "Data source", [
        "Reuses the same hitter database as the HR tracker (mlb-hr-tracker) -- Player, Team, Bats, G, AB, H, "
        "R, RBI, AVG. A point-in-time snapshot -- refresh periodically.",
    ])
    r = write_block(r, "Column definitions", [
        "H per G -- hits per game. Primary tier metric for the Hits prop (captures both contact rate and "
        "playing time/opportunity, same reasoning as HR/G in the HR tracker).",
        "Hits Tier -- Elite >=1.10, Strong 0.98-1.10, Above Average 0.88-0.98, Average 0.78-0.88, Modest <0.78.",
        "H+R+RBI per G -- combined hits+runs+RBI per game. Unlike HR, this is naturally an EXPECTED VALUE "
        "comparable directly to an Over/Under line (e.g. 'Over 1.5 H+R+RBI'), not a binary at-least-one event -- "
        "don't apply a Poisson at-least-one model here, the raw per-game average IS the number to compare "
        "against a betting line.",
        "HRR Tier -- Elite >=2.35, Strong 2.10-2.35, Above Average 1.90-2.10, Average 1.70-1.90, Modest <1.70.",
    ])
    r = write_block(r, "Checklist design", [
        "One combined checklist handles both prop types via a Prop Type column (Hits or H+R+RBI) -- Season "
        "Tier auto-resolves to the matching tier column. The same player can appear twice, once per prop "
        "type, since a good Hits play and a good H+R+RBI play aren't always the same read for the same game.",
        "Pitcher Vulnerability for these props should reflect contact/damage allowed (ERA, WHIP, opponent "
        "average), not HR-specific vulnerability the way the HR tracker's checklist does -- a pitcher can "
        "suppress home runs while still allowing lots of singles.",
    ])
    r = write_block(r, "A note on using this", [
        "Decision-support from public season statistics, not a guarantee -- treat the Verdict as a starting "
        "point for judgment, not a final answer.",
    ])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--checklist", default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--game-note", default=None)
    ap.add_argument("--today", default=None)
    args = ap.parse_args()

    df = pd.read_csv(args.data)
    checklist_df = pd.read_csv(args.checklist) if args.checklist else None
    today_str = args.today or pd.Timestamp.today().strftime("%Y-%m-%d")

    wb = Workbook()
    ws1, col_idx1, _ = build_all_hitters(wb, df)
    ws2 = build_checklist(wb, checklist_df, args.game_note, today_str)
    build_methodology(wb)
    wb._sheets = [ws2, ws1, wb["Methodology & Notes"]]
    wb.active = 0

    wb.save(args.out)
    print(f"Saved {args.out} -- {len(df)} hitters, "
          f"{len(checklist_df) if checklist_df is not None else 0} checklist rows.")
    print("Next: python build/recalc.py " + args.out + " 60")


if __name__ == "__main__":
    main()
