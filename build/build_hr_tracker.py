#!/usr/bin/env python3
"""
Build (or rebuild) the MLB HR Prop Tracker workbook.

Usage:
    python build_tracker.py --data hitters.csv --out MLB_HR_Prop_Tracker.xlsx
    python build_tracker.py --data hitters.csv --checklist checklist.csv --out tracker.xlsx --game-note "CIN @ CHC, 7:20pm ET, Wrigley Field"

--data (required): CSV with header:
    Rank,Player,Pos,Team,G,AB,R,H,2B,3B,HR,RBI,BB,SO,SB,CS,AVG,OBP,SLG,OPS
    One row per hitter, sorted or unsorted -- Rank is just carried through as a column.
    AVG/OBP/SLG/OPS should be plain decimals (0.244), not strings with a leading dot.

--checklist (optional): CSV with header:
    Player,Opponent,InLineup,Platoon,PitcherVuln,Park,Weather,RecentForm
    - Player must match a "Player" value in --data exactly (case-sensitive) so the
      Season Tier lookup formula resolves.
    - InLineup is "Y" or "N". If "N", leave Platoon/PitcherVuln/Park/Weather/RecentForm blank.
    - Platoon/PitcherVuln/Park/Weather/RecentForm are each -1, 0, 1, or blank.
      -1 = unfavorable, 0 = neutral, 1 = favorable. RecentForm is the one factor most
      often left blank unless a specific game-log/hot-streak claim was actually verified.
    If --checklist is omitted, the Game-Day Checklist tab ships with just the
    reference table and 15 blank template rows.

--top-n (optional, default 50): how many rows populate the "Top HR Threats" tab,
    ranked by Est. Game HR % descending.

--game-note (optional): one sentence shown at the top of the Game-Day Checklist tab,
    e.g. naming tonight's game, starters, and any big weather/lineup story.

After running this script, ALWAYS recalculate before presenting the file:
    python build/recalc.py <out.xlsx> 60
Check the JSON for "total_errors": 0 before shipping.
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

TIER_COLORS = {
    "Elite": "C6EFCE",
    "Strong": "E2EFDA",
    "Above Average": "FFF2CC",
    "Average": "FCE4D6",
    "Modest": "F2F2F2",
}
TIERS_REF = [("Elite", 2), ("Strong", 1), ("Above Average", 0), ("Average", -1), ("Modest", -2)]


def tier_for(ab_per_hr):
    if ab_per_hr <= 15:
        return "Elite"
    elif ab_per_hr <= 19:
        return "Strong"
    elif ab_per_hr <= 24:
        return "Above Average"
    elif ab_per_hr <= 30:
        return "Average"
    return "Modest"


def style_header_row(ws, row, headers, start_col=1):
    for i, h in enumerate(headers, start=start_col):
        c = ws.cell(row=row, column=i, value=h)
        c.font = HEADER_FONT
        c.fill = HEADER_FILL
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def build_all_hitters(wb, df):
    ws1 = wb.active
    ws1.title = "All Hitters"

    headers1 = ["Rank", "Player", "Pos", "Team", "G", "AB", "R", "H", "2B", "3B", "HR", "RBI", "BB", "SO",
                "SB", "CS", "AVG", "OBP", "SLG", "OPS", "ISO", "AB per HR", "HR per 600AB",
                "Est. Game HR %", "Power Tier"]
    col_idx1 = {h: i + 1 for i, h in enumerate(headers1)}

    def col1(h):
        return get_column_letter(col_idx1[h])

    style_header_row(ws1, 1, headers1)
    ws1.row_dimensions[1].height = 30

    raw_cols = headers1[:20]
    last_row1 = len(df) + 1
    has_bats = "Bats" in df.columns

    for i, row in df.iterrows():
        r = i + 2
        for h in raw_cols:
            val = row[h]
            if val is None or (isinstance(val, float) and math.isnan(val)) or val == "":
                val = None
            ws1.cell(row=r, column=col_idx1[h], value=val).font = BASE_FONT
        ws1.cell(row=r, column=col_idx1["ISO"], value=f"={col1('SLG')}{r}-{col1('AVG')}{r}").font = BASE_FONT
        ws1.cell(row=r, column=col_idx1["AB per HR"],
                 value=f"=IFERROR({col1('AB')}{r}/{col1('HR')}{r},\"\")").font = BASE_FONT
        ws1.cell(row=r, column=col_idx1["HR per 600AB"],
                 value=f"=IFERROR({col1('HR')}{r}/{col1('AB')}{r}*600,0)").font = BASE_FONT
        ws1.cell(row=r, column=col_idx1["Est. Game HR %"],
                 value=f"=IFERROR(1-EXP(-{col1('HR')}{r}/{col1('G')}{r}),0)").font = BASE_FONT
        v = col1("AB per HR")
        tier_f = (f'=IF({v}{r}="","Modest",IF({v}{r}<=15,"Elite",IF({v}{r}<=19,"Strong",'
                  f'IF({v}{r}<=24,"Above Average",IF({v}{r}<=30,"Average","Modest")))))')
        ws1.cell(row=r, column=col_idx1["Power Tier"], value=tier_f).font = BASE_FONT

    for h in ["Rank", "G", "AB", "R", "H", "2B", "3B", "HR", "RBI", "BB", "SO", "SB", "CS"]:
        for r in range(2, last_row1 + 1):
            ws1.cell(row=r, column=col_idx1[h]).number_format = "0"
    for h in ["AVG", "OBP", "SLG", "OPS", "ISO"]:
        for r in range(2, last_row1 + 1):
            ws1.cell(row=r, column=col_idx1[h]).number_format = "#.000"
    for h in ["AB per HR", "HR per 600AB"]:
        for r in range(2, last_row1 + 1):
            ws1.cell(row=r, column=col_idx1[h]).number_format = "0.0"
    for r in range(2, last_row1 + 1):
        ws1.cell(row=r, column=col_idx1["Est. Game HR %"]).number_format = "0.0%"

    widths1 = {"Rank": 6, "Player": 20, "Pos": 6, "Team": 7, "G": 6, "AB": 6, "R": 6, "H": 6, "2B": 6, "3B": 6,
               "HR": 6, "RBI": 6, "BB": 6, "SO": 6, "SB": 6, "CS": 6, "AVG": 7, "OBP": 7, "SLG": 7, "OPS": 8,
               "ISO": 7, "AB per HR": 10, "HR per 600AB": 12, "Est. Game HR %": 12, "Power Tier": 14}
    for h, w in widths1.items():
        ws1.column_dimensions[col1(h)].width = w

    ws1.freeze_panes = "E2"
    last_col_letter = get_column_letter(len(headers1) + 1) if has_bats else col1('Power Tier')
    ws1.auto_filter.ref = f"A1:{last_col_letter}{last_row1}"

    tcol = col1("Power Tier")
    rng = f"{tcol}2:{tcol}{last_row1}"
    for tname, hexcolor in TIER_COLORS.items():
        ws1.conditional_formatting.add(
            rng, FormulaRule(formula=[f'${tcol}2="{tname}"'], fill=PatternFill("solid", fgColor=hexcolor)))
    pcol = col1("Est. Game HR %")
    ws1.conditional_formatting.add(
        f"{pcol}2:{pcol}{last_row1}",
        ColorScaleRule(start_type="min", start_color="FFFFFF", end_type="max", end_color="63BE7B"))

    if has_bats:
        bats_col_num = len(headers1) + 1
        c = ws1.cell(row=1, column=bats_col_num, value="Bats")
        c.font = HEADER_FONT
        c.fill = HEADER_FILL
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        for i, row in df.iterrows():
            r = i + 2
            val = row["Bats"]
            if isinstance(val, float) and math.isnan(val):
                val = None
            ws1.cell(row=r, column=bats_col_num, value=val).font = BASE_FONT
        ws1.column_dimensions[get_column_letter(bats_col_num)].width = 7

    return ws1, col_idx1, last_row1


def build_top_threats(wb, df, col_idx1, top_n):
    ws2 = wb.create_sheet("Top HR Threats")
    headers2 = ["Threat Rank", "Player", "Team", "Pos", "HR", "AB per HR", "HR per 600AB",
                "Est. Game HR %", "Power Tier"]
    col_idx2 = {h: i + 1 for i, h in enumerate(headers2)}

    def col2(h):
        return get_column_letter(col_idx2[h])

    style_header_row(ws2, 1, headers2)
    ws2.row_dimensions[1].height = 30

    df_calc = df.copy()
    df_calc["AB_per_HR_calc"] = df_calc["AB"] / df_calc["HR"]
    df_calc["Est_prob_calc"] = df_calc.apply(lambda r: 1 - math.exp(-r["HR"] / r["G"]), axis=1)
    top = df_calc.sort_values("Est_prob_calc", ascending=False).head(top_n).reset_index(drop=True)

    def col1(h):
        return get_column_letter(col_idx1[h])

    src_map = {"Team": col1("Team"), "Pos": col1("Pos"), "HR": col1("HR"), "AB per HR": col1("AB per HR"),
               "HR per 600AB": col1("HR per 600AB"), "Est. Game HR %": col1("Est. Game HR %"),
               "Power Tier": col1("Power Tier")}

    for i, row in top.iterrows():
        r = i + 2
        ws2.cell(row=r, column=col_idx2["Threat Rank"], value=i + 1).font = BASE_FONT
        ws2.cell(row=r, column=col_idx2["Player"], value=row["Player"]).font = BASE_FONT
        for h, srccol in src_map.items():
            f = f"=IFERROR(INDEX('All Hitters'!${srccol}:${srccol},MATCH($B{r},'All Hitters'!$B:$B,0)),\"\")"
            ws2.cell(row=r, column=col_idx2[h], value=f).font = BASE_FONT

    last_row2 = len(top) + 1
    for r in range(2, last_row2 + 1):
        ws2.cell(row=r, column=col_idx2["HR"]).number_format = "0"
    for h in ["AB per HR", "HR per 600AB"]:
        for r in range(2, last_row2 + 1):
            ws2.cell(row=r, column=col_idx2[h]).number_format = "0.0"
    for r in range(2, last_row2 + 1):
        ws2.cell(row=r, column=col_idx2["Est. Game HR %"]).number_format = "0.0%"

    widths2 = {"Threat Rank": 11, "Player": 20, "Team": 7, "Pos": 6, "HR": 6, "AB per HR": 10,
               "HR per 600AB": 12, "Est. Game HR %": 12, "Power Tier": 14}
    for h, w in widths2.items():
        ws2.column_dimensions[col2(h)].width = w

    ws2.freeze_panes = "C2"
    ws2.auto_filter.ref = f"A1:{col2('Power Tier')}{last_row2}"

    tcol2 = col2("Power Tier")
    rng2 = f"{tcol2}2:{tcol2}{last_row2}"
    for tname, hexcolor in TIER_COLORS.items():
        ws2.conditional_formatting.add(
            rng2, FormulaRule(formula=[f'${tcol2}2="{tname}"'], fill=PatternFill("solid", fgColor=hexcolor)))
    pcol2 = col2("Est. Game HR %")
    ws2.conditional_formatting.add(
        f"{pcol2}2:{pcol2}{last_row2}",
        ColorScaleRule(start_type="min", start_color="FFFFFF", end_type="max", end_color="63BE7B"))

    note = ws2.cell(row=last_row2 + 2, column=1,
                     value="Snapshot sorted by Est. Game HR % at time of creation. "
                           "See 'All Hitters' for the full list and live filtering.")
    note.font = NOTE_FONT
    return ws2


def build_checklist(wb, checklist_df, game_note, today_str):
    ws3 = wb.create_sheet("Game-Day Checklist")

    ws3["A1"] = "Game-Day HR Prop Checklist"
    ws3["A1"].font = TITLE_FONT
    ws3.merge_cells("A1:M1")
    default_note = ("Look up a player's season Power Tier automatically, then score today's matchup context. "
                     "Total Score drives the Verdict. Fill in columns B, C, F-K for each player you're considering.")
    ws3["A2"] = game_note or default_note
    ws3["A2"].font = SUB_FONT
    ws3.merge_cells("A2:M2")

    headers3 = ["Date", "Player", "Opponent / Probable Pitcher", "Season Tier", "Base Score", "In Lineup? (Y/N)",
                "Platoon Edge", "Pitcher Vulnerability", "Ballpark Factor", "Weather", "Recent Form (L7-15G)",
                "Total Score", "Verdict"]
    col_idx3 = {h: i + 1 for i, h in enumerate(headers3)}

    def col3(h):
        return get_column_letter(col_idx3[h])

    HEADER_ROW3 = 4
    style_header_row(ws3, HEADER_ROW3, headers3)
    ws3.row_dimensions[HEADER_ROW3].height = 32

    ws3.cell(row=HEADER_ROW3, column=15, value="Tier").font = HEADER_FONT
    ws3.cell(row=HEADER_ROW3, column=15).fill = HEADER_FILL
    ws3.cell(row=HEADER_ROW3, column=16, value="Base Score").font = HEADER_FONT
    ws3.cell(row=HEADER_ROW3, column=16).fill = HEADER_FILL
    for i, (t, s) in enumerate(TIERS_REF, start=HEADER_ROW3 + 1):
        ws3.cell(row=i, column=15, value=t).font = BASE_FONT
        ws3.cell(row=i, column=16, value=s).font = BASE_FONT
        ws3.cell(row=i, column=16).number_format = "+0;-0;0"

    note_row = HEADER_ROW3 + len(TIERS_REF) + 2
    ws3.cell(row=note_row, column=15,
             value="Factor scores: -1 = unfavorable, 0 = neutral, +1 = favorable.").font = NOTE_FONT
    ws3.merge_cells(start_row=note_row, start_column=15, end_row=note_row, end_column=19)
    ws3.cell(row=note_row + 1, column=15,
             value="'In Lineup?' = N overrides everything -> Verdict shows 'Not in Lineup - Skip'.").font = NOTE_FONT
    ws3.merge_cells(start_row=note_row + 1, start_column=15, end_row=note_row + 1, end_column=19)

    FIRST_DATA_ROW3 = HEADER_ROW3 + 1
    n_checklist_rows = len(checklist_df) if checklist_df is not None else 0
    LAST_DATA_ROW3 = FIRST_DATA_ROW3 + max(14, n_checklist_rows + 3)  # at least 15 rows, or provided rows + 3 spare

    if checklist_df is not None and len(checklist_df):
        checklist_df = checklist_df.head(n_checklist_rows)
        for i, row in checklist_df.iterrows():
            r = FIRST_DATA_ROW3 + i
            ws3.cell(row=r, column=col_idx3["Date"], value=today_str).font = BASE_FONT
            ws3.cell(row=r, column=col_idx3["Player"], value=row["Player"]).font = BASE_FONT
            ws3.cell(row=r, column=col_idx3["Opponent / Probable Pitcher"], value=row["Opponent"]).font = BASE_FONT
            ws3.cell(row=r, column=col_idx3["In Lineup? (Y/N)"], value=row["InLineup"]).font = BASE_FONT
            for csv_col, header in [("Platoon", "Platoon Edge"), ("PitcherVuln", "Pitcher Vulnerability"),
                                     ("Park", "Ballpark Factor"), ("Weather", "Weather"),
                                     ("RecentForm", "Recent Form (L7-15G)")]:
                val = row.get(csv_col)
                val = None if (val is None or (isinstance(val, float) and math.isnan(val))) else int(val)
                ws3.cell(row=r, column=col_idx3[header], value=val).font = BASE_FONT

    for r in range(FIRST_DATA_ROW3, LAST_DATA_ROW3 + 1):
        d_f = (f'=IF($B{r}="","",IFERROR(INDEX(\'All Hitters\'!$Y:$Y,MATCH($B{r},\'All Hitters\'!$B:$B,0)),'
               f'"Check spelling"))')
        ws3.cell(row=r, column=col_idx3["Season Tier"], value=d_f).font = BASE_FONT
        e_f = (f'=IF($B{r}="","",IFERROR(INDEX($P${HEADER_ROW3 + 1}:$P${HEADER_ROW3 + len(TIERS_REF)},'
               f'MATCH($D{r},$O${HEADER_ROW3 + 1}:$O${HEADER_ROW3 + len(TIERS_REF)},0)),0))')
        ws3.cell(row=r, column=col_idx3["Base Score"], value=e_f).font = BASE_FONT
        l_f = (f'=IF($B{r}="","",IF($F{r}="N","N/A",'
               f'IF(ISNUMBER($E{r}),$E{r},0)+IF(ISNUMBER($G{r}),$G{r},0)+IF(ISNUMBER($H{r}),$H{r},0)'
               f'+IF(ISNUMBER($I{r}),$I{r},0)+IF(ISNUMBER($J{r}),$J{r},0)+IF(ISNUMBER($K{r}),$K{r},0)))')
        ws3.cell(row=r, column=col_idx3["Total Score"], value=l_f).font = BASE_FONT
        m_f = (f'=IF($B{r}="","",IF($D{r}="Check spelling","Check player name",'
               f'IF($F{r}="N","Not in Lineup - Skip",'
               f'IF(ISNUMBER($L{r}),IF($L{r}>=4,"Strong Play",IF($L{r}>=1,"Consider","Pass")),""))))')
        ws3.cell(row=r, column=col_idx3["Verdict"], value=m_f).font = BASE_FONT
        ws3.cell(row=r, column=col_idx3["Base Score"]).number_format = "+0;-0;0"
        ws3.cell(row=r, column=col_idx3["Total Score"]).number_format = "+0;-0;0"

    dv_lineup = DataValidation(type="list", formula1='"Y,N"', allow_blank=True)
    ws3.add_data_validation(dv_lineup)
    dv_lineup.add(f"{col3('In Lineup? (Y/N)')}{FIRST_DATA_ROW3}:{col3('In Lineup? (Y/N)')}{LAST_DATA_ROW3}")

    dv_factor = DataValidation(type="list", formula1='"-1,0,1"', allow_blank=True)
    ws3.add_data_validation(dv_factor)
    for h in ["Platoon Edge", "Pitcher Vulnerability", "Ballpark Factor", "Weather", "Recent Form (L7-15G)"]:
        dv_factor.add(f"{col3(h)}{FIRST_DATA_ROW3}:{col3(h)}{LAST_DATA_ROW3}")
        for r in range(FIRST_DATA_ROW3, LAST_DATA_ROW3 + 1):
            ws3.cell(row=r, column=col_idx3[h]).number_format = "+0;-0;0"

    vcol = col3("Verdict")
    vrng = f"{vcol}{FIRST_DATA_ROW3}:{vcol}{LAST_DATA_ROW3}"
    for verdict, color in [("Strong Play", "C6EFCE"), ("Consider", "FFF2CC"), ("Pass", "FCE4D6"),
                            ("Not in Lineup - Skip", "F2F2F2")]:
        ws3.conditional_formatting.add(
            vrng, FormulaRule(formula=[f'${vcol}{FIRST_DATA_ROW3}="{verdict}"'],
                              fill=PatternFill("solid", fgColor=color)))

    widths3 = {"Date": 11, "Player": 19, "Opponent / Probable Pitcher": 34, "Season Tier": 13, "Base Score": 10,
               "In Lineup? (Y/N)": 14, "Platoon Edge": 11, "Pitcher Vulnerability": 15, "Ballpark Factor": 12,
               "Weather": 9, "Recent Form (L7-15G)": 17, "Total Score": 10, "Verdict": 18}
    for h, w in widths3.items():
        ws3.column_dimensions[col3(h)].width = w
    ws3.column_dimensions["O"].width = 14
    ws3.column_dimensions["P"].width = 11

    ws3.freeze_panes = f"B{FIRST_DATA_ROW3}"
    return ws3


def build_methodology(wb):
    ws4 = wb.create_sheet("Methodology & Notes")
    ws4.column_dimensions["A"].width = 34
    ws4.column_dimensions["B"].width = 92

    def write_block(row, title, body_lines):
        c = ws4.cell(row=row, column=1, value=title)
        c.font = Font(name="Arial", bold=True, size=11, color="1F4E78")
        row += 1
        for line in body_lines:
            cell = ws4.cell(row=row, column=1, value=line)
            cell.font = BASE_FONT
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            ws4.merge_cells(start_row=row, start_column=1, end_row=row, end_column=2)
            if len(line) > 60:
                ws4.row_dimensions[row].height = 15 * max(1, math.ceil(len(line) / 115)) + 4
            row += 1
        return row + 1

    r = 1
    ws4.cell(row=r, column=1, value="Methodology & Notes").font = TITLE_FONT
    r += 2

    r = write_block(r, "Data source & snapshot", [
        "Built from MLB regular-season, year-to-date hitting stats provided by the user (leaderboard screenshots "
        "or refreshed figures). This is a point-in-time snapshot -- re-paste updated stats periodically.",
    ])
    r = write_block(r, "Column definitions", [
        "AB per HR -- at-bats per home run. Lower = more frequent power.",
        "HR per 600 AB -- home run pace extrapolated to 600 at-bats, for comparing players with different playing time.",
        "ISO (Isolated Power) -- SLG minus AVG. Raw power independent of batting average.",
        "Est. Game HR % -- modeled probability of at least one HR in a given game, assuming home runs land as "
        "independent Poisson events at the player's season-average rate: 1 - e^(-HR/G). A SEASON BASELINE, not a "
        "calibrated probability for a specific upcoming game -- it ignores the pitcher, park, and weather.",
        "Power Tier -- built from AB per HR: Elite <=15, Strong 15-19, Above Average 19-24, Average 24-30, Modest >30.",
    ])
    r = write_block(r, "What this data does NOT include", [
        "Quality-of-contact (barrel %, exit velocity, hard-hit %), opposing pitcher matchup detail, ballpark HR "
        "factors, weather, confirmed lineup/health status, and recent hot/cold streaks. Use the Game-Day Checklist "
        "tab to layer these in for a specific game.",
    ])
    r = write_block(r, "Keeping this current", [
        "Data refresh: paste updated numbers into columns E:T of 'All Hitters' -- formulas in U:Y recalculate "
        "automatically. Copy formulas down for new rows.",
        "Game-Day Checklist: re-run for a new game/date -- it's a point-in-time snapshot, not a live feed.",
    ])
    r = write_block(r, "A note on using this", [
        "This organizes public season statistics into a repeatable decision framework -- not a guarantee of "
        "outcomes. Home run occurrence has real game-to-game variance even for the best hitters.",
    ])


def main():
    ap = argparse.ArgumentParser(description="Build the MLB HR Prop Tracker workbook.")
    ap.add_argument("--data", required=True, help="CSV of hitter stats (see script docstring for columns).")
    ap.add_argument("--checklist", default=None, help="Optional CSV of researched matchups for the Checklist tab.")
    ap.add_argument("--out", required=True, help="Output .xlsx path.")
    ap.add_argument("--top-n", type=int, default=50, help="Rows in the Top HR Threats tab (default 50).")
    ap.add_argument("--game-note", default=None, help="One-line note shown atop the Game-Day Checklist tab.")
    ap.add_argument("--today", default=None, help="Date string (YYYY-MM-DD) stamped on checklist rows.")
    args = ap.parse_args()

    df = pd.read_csv(args.data)
    checklist_df = pd.read_csv(args.checklist) if args.checklist else None
    today_str = args.today or pd.Timestamp.today().strftime("%Y-%m-%d")

    wb = Workbook()
    ws1, col_idx1, _ = build_all_hitters(wb, df)
    ws2 = build_top_threats(wb, df, col_idx1, args.top_n)
    ws3 = build_checklist(wb, checklist_df, args.game_note, today_str)
    build_methodology(wb)

    wb._sheets = [ws2, ws1, ws3, wb["Methodology & Notes"]]
    wb.active = 0

    wb.save(args.out)
    print(f"Saved {args.out} -- {len(df)} hitters, "
          f"{len(checklist_df) if checklist_df is not None else 0} checklist rows.")
    print("Next: python build/recalc.py " + args.out + " 60")


if __name__ == "__main__":
    main()
