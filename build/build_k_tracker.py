#!/usr/bin/env python3
"""
Build (or rebuild) the MLB Pitcher Strikeout Prop Tracker workbook.

Usage:
    python build_k_tracker.py --data pitchers.csv --teams team_k_rates.csv --out K_Tracker.xlsx
    python build_k_tracker.py --data pitchers.csv --teams team_k_rates.csv --checklist checklist.csv --out K_Tracker.xlsx --game-note "..."

--data (required): CSV with header:
    Rank,Player,Throws,Team,ERA,G,GS,IP,H,BB,SO
    IP is baseball notation (X.1 = X and 1/3 innings, X.2 = X and 2/3), NOT decimal.
    One row per STARTING pitcher (GS > 0, or the pitcher's presumed initial GS=0 debut-start case --
    see the Will Dion precedent in references/research-playbook.md for how to handle a reliever's first start).

--teams (required): CSV with header:
    Team,PA,SO
    League-wide team-level batting PA and SO (i.e. how often that TEAM's hitters strike out -- this is the
    opponent-vulnerability signal, auto-computed into +1/0/-1 in the workbook, no manual research needed
    per game the way the HR tracker's factors require).

--checklist (optional): CSV with header:
    Player,Opponent,InLineup,Park,BullpenHook,RecentForm
    - Opponent is the 3-letter team code the pitcher is FACING (used to auto-look-up that team's K
      vulnerability -- do not compute this by hand, let the workbook formula do it).
    - InLineup is "Y" or "N" -- Y means confirmed as tonight's/that day's starter.
    - Park/BullpenHook/RecentForm are each -1, 0, 1, or blank (manual, same convention as the HR tracker).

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
    "Elite": "C6EFCE", "Strong": "E2EFDA", "Above Average": "FFF2CC",
    "Average": "FCE4D6", "Modest": "F2F2F2",
}
TIERS_REF = [("Elite", 2), ("Strong", 1), ("Above Average", 0), ("Average", -1), ("Modest", -2)]


def ip_to_real_innings_formula(ip_cell):
    """Baseball IP notation (X.1 = X+1/3, X.2 = X+2/3) -> real innings, as an Excel formula fragment."""
    return f"(TRUNC({ip_cell})+MOD({ip_cell},1)*10/3)"


def style_header_row(ws, row, headers, start_col=1):
    for i, h in enumerate(headers, start=start_col):
        c = ws.cell(row=row, column=i, value=h)
        c.font = HEADER_FONT
        c.fill = HEADER_FILL
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def build_all_starters(wb, df):
    ws1 = wb.active
    ws1.title = "All Starters"

    headers1 = ["Rank", "Player", "Throws", "Team", "ERA", "G", "GS", "IP", "H", "BB", "SO",
                "Real IP", "K per 9", "K per Start", "WHIP", "K Tier"]
    col_idx1 = {h: i + 1 for i, h in enumerate(headers1)}

    def col1(h):
        return get_column_letter(col_idx1[h])

    style_header_row(ws1, 1, headers1)
    ws1.row_dimensions[1].height = 30

    raw_cols = ["Rank", "Player", "Throws", "Team", "ERA", "G", "GS", "IP", "H", "BB", "SO"]
    last_row1 = len(df) + 1

    for i, row in df.iterrows():
        r = i + 2
        for h in raw_cols:
            val = row[h]
            if val is None or (isinstance(val, float) and math.isnan(val)):
                val = None
            ws1.cell(row=r, column=col_idx1[h], value=val).font = BASE_FONT

        ip_ref = f"{col1('IP')}{r}"
        real_ip_f = f"={ip_to_real_innings_formula(ip_ref)}"
        ws1.cell(row=r, column=col_idx1["Real IP"], value=real_ip_f).font = BASE_FONT
        rip = f"{col1('Real IP')}{r}"
        ws1.cell(row=r, column=col_idx1["K per 9"],
                 value=f"=IFERROR({col1('SO')}{r}*9/{rip},0)").font = BASE_FONT
        ws1.cell(row=r, column=col_idx1["K per Start"],
                 value=f"=IFERROR({col1('SO')}{r}/{col1('GS')}{r},{col1('K per 9')}{r}/9*5)").font = BASE_FONT
        ws1.cell(row=r, column=col_idx1["WHIP"],
                 value=f"=IFERROR(({col1('H')}{r}+{col1('BB')}{r})/{rip},0)").font = BASE_FONT
        v = col1("K per Start")
        tier_f = (f'=IF({v}{r}>=7.5,"Elite",IF({v}{r}>=6.5,"Strong",'
                  f'IF({v}{r}>=5.5,"Above Average",IF({v}{r}>=4.5,"Average","Modest"))))')
        ws1.cell(row=r, column=col_idx1["K Tier"], value=tier_f).font = BASE_FONT

    for h in ["Rank", "G", "GS", "H", "BB", "SO"]:
        for r in range(2, last_row1 + 1):
            ws1.cell(row=r, column=col_idx1[h]).number_format = "0"
    for h in ["ERA", "K per 9", "K per Start", "WHIP", "Real IP"]:
        for r in range(2, last_row1 + 1):
            ws1.cell(row=r, column=col_idx1[h]).number_format = "0.00"

    widths1 = {"Rank": 6, "Player": 20, "Throws": 8, "Team": 7, "ERA": 7, "G": 6, "GS": 6, "IP": 7,
               "H": 6, "BB": 6, "SO": 6, "Real IP": 8, "K per 9": 9, "K per Start": 11, "WHIP": 8, "K Tier": 14}
    for h, w in widths1.items():
        ws1.column_dimensions[col1(h)].width = w

    ws1.freeze_panes = "E2"
    ws1.auto_filter.ref = f"A1:{col1('K Tier')}{last_row1}"

    tcol = col1("K Tier")
    rng = f"{tcol}2:{tcol}{last_row1}"
    for tname, hexcolor in TIER_COLORS.items():
        ws1.conditional_formatting.add(
            rng, FormulaRule(formula=[f'${tcol}2="{tname}"'], fill=PatternFill("solid", fgColor=hexcolor)))
    kcol = col1("K per Start")
    ws1.conditional_formatting.add(
        f"{kcol}2:{kcol}{last_row1}",
        ColorScaleRule(start_type="min", start_color="FFFFFF", end_type="max", end_color="63BE7B"))

    return ws1, col_idx1, last_row1


def build_top_threats(wb, df, col_idx1, top_n):
    ws2 = wb.create_sheet("Top K Threats")
    headers2 = ["Threat Rank", "Player", "Team", "Throws", "GS", "K per 9", "K per Start", "K Tier"]
    col_idx2 = {h: i + 1 for i, h in enumerate(headers2)}

    def col2(h):
        return get_column_letter(col_idx2[h])

    style_header_row(ws2, 1, headers2)
    ws2.row_dimensions[1].height = 30

    def ip_outs(ip_str):
        s = str(ip_str)
        whole, _, frac = s.partition('.')
        return int(whole) * 3 + (int(frac) if frac else 0)

    df_calc = df.copy()
    df_calc["real_ip"] = df_calc["IP"].apply(ip_outs) / 3
    df_calc["K_per_GS_calc"] = df_calc.apply(
        lambda r: r["SO"] / r["GS"] if r["GS"] > 0 else (r["SO"] * 9 / r["real_ip"]) / 9 * 5, axis=1)
    top = df_calc.sort_values("K_per_GS_calc", ascending=False).head(top_n).reset_index(drop=True)

    def col1(h):
        return get_column_letter(col_idx1[h])

    src_map = {"Team": col1("Team"), "Throws": col1("Throws"), "GS": col1("GS"),
               "K per 9": col1("K per 9"), "K per Start": col1("K per Start"), "K Tier": col1("K Tier")}

    for i, row in top.iterrows():
        r = i + 2
        ws2.cell(row=r, column=col_idx2["Threat Rank"], value=i + 1).font = BASE_FONT
        ws2.cell(row=r, column=col_idx2["Player"], value=row["Player"]).font = BASE_FONT
        for h, srccol in src_map.items():
            f = f"=IFERROR(INDEX('All Starters'!${srccol}:${srccol},MATCH($B{r},'All Starters'!$B:$B,0)),\"\")"
            ws2.cell(row=r, column=col_idx2[h], value=f).font = BASE_FONT

    last_row2 = len(top) + 1
    for r in range(2, last_row2 + 1):
        ws2.cell(row=r, column=col_idx2["GS"]).number_format = "0"
    for h in ["K per 9", "K per Start"]:
        for r in range(2, last_row2 + 1):
            ws2.cell(row=r, column=col_idx2[h]).number_format = "0.00"

    widths2 = {"Threat Rank": 11, "Player": 20, "Team": 7, "Throws": 8, "GS": 6,
               "K per 9": 9, "K per Start": 11, "K Tier": 14}
    for h, w in widths2.items():
        ws2.column_dimensions[col2(h)].width = w

    ws2.freeze_panes = "C2"
    ws2.auto_filter.ref = f"A1:{col2('K Tier')}{last_row2}"

    tcol2 = col2("K Tier")
    rng2 = f"{tcol2}2:{tcol2}{last_row2}"
    for tname, hexcolor in TIER_COLORS.items():
        ws2.conditional_formatting.add(
            rng2, FormulaRule(formula=[f'${tcol2}2="{tname}"'], fill=PatternFill("solid", fgColor=hexcolor)))
    kcol2 = col2("K per Start")
    ws2.conditional_formatting.add(
        f"{kcol2}2:{kcol2}{last_row2}",
        ColorScaleRule(start_type="min", start_color="FFFFFF", end_type="max", end_color="63BE7B"))

    note = ws2.cell(row=last_row2 + 2, column=1,
                     value="Snapshot sorted by K per Start at time of creation. "
                           "See 'All Starters' for the full list and live filtering.")
    note.font = NOTE_FONT
    return ws2


def build_checklist(wb, checklist_df, teams_df, game_note, today_str):
    ws3 = wb.create_sheet("Game-Day K Checklist")

    ws3["A1"] = "Game-Day Pitcher Strikeout Checklist"
    ws3["A1"].font = TITLE_FONT
    ws3.merge_cells("A1:M1")
    default_note = ("Look up a starter's season K Tier automatically, then score today's context. "
                     "Opponent K-vulnerability is auto-computed from team strikeout rate -- no manual "
                     "lookup needed. Total Score drives the Verdict.")
    ws3["A2"] = game_note or default_note
    ws3["A2"].font = SUB_FONT
    ws3.merge_cells("A2:M2")

    headers3 = ["Date", "Player", "Opponent (3-letter code)", "Season Tier", "Base Score",
                "Confirmed Starter? (Y/N)", "Opp K-Vuln (auto)", "Ballpark Factor", "Bullpen Hook Risk",
                "Recent Form", "Total Score", "Verdict"]
    col_idx3 = {h: i + 1 for i, h in enumerate(headers3)}

    def col3(h):
        return get_column_letter(col_idx3[h])

    HEADER_ROW3 = 4
    style_header_row(ws3, HEADER_ROW3, headers3)
    ws3.row_dimensions[HEADER_ROW3].height = 34

    # Tier -> Base Score reference table
    ws3.cell(row=HEADER_ROW3, column=15, value="Tier").font = HEADER_FONT
    ws3.cell(row=HEADER_ROW3, column=15).fill = HEADER_FILL
    ws3.cell(row=HEADER_ROW3, column=16, value="Base Score").font = HEADER_FONT
    ws3.cell(row=HEADER_ROW3, column=16).fill = HEADER_FILL
    for i, (t, s) in enumerate(TIERS_REF, start=HEADER_ROW3 + 1):
        ws3.cell(row=i, column=15, value=t).font = BASE_FONT
        ws3.cell(row=i, column=16, value=s).font = BASE_FONT
        ws3.cell(row=i, column=16).number_format = "+0;-0;0"
    tier_ref_last = HEADER_ROW3 + len(TIERS_REF)

    # Team K% reference table (Team -> K% -> +1/0/-1), placed further right
    team_ref_start = tier_ref_last + 3
    ws3.cell(row=team_ref_start, column=15, value="Team").font = HEADER_FONT
    ws3.cell(row=team_ref_start, column=15).fill = HEADER_FILL
    ws3.cell(row=team_ref_start, column=16, value="K%").font = HEADER_FONT
    ws3.cell(row=team_ref_start, column=16).fill = HEADER_FILL
    ws3.cell(row=team_ref_start, column=17, value="Vuln Score").font = HEADER_FONT
    ws3.cell(row=team_ref_start, column=17).fill = HEADER_FILL
    teams_sorted = teams_df.sort_values("K_pct", ascending=False).reset_index(drop=True)
    for i, row in teams_sorted.iterrows():
        r = team_ref_start + 1 + i
        ws3.cell(row=r, column=15, value=row["Team"]).font = BASE_FONT
        ws3.cell(row=r, column=16, value=round(row["K_pct"], 2)).font = BASE_FONT
        ws3.cell(row=r, column=16).number_format = "0.00"
        vuln_f = f'=IF(P{r}>=23,1,IF(P{r}>=20,0,-1))'
        ws3.cell(row=r, column=17, value=vuln_f).font = BASE_FONT
        ws3.cell(row=r, column=17).number_format = "+0;-0;0"
    team_ref_last = team_ref_start + len(teams_sorted)

    note_row = team_ref_last + 2
    ws3.cell(row=note_row, column=15,
             value="Factor scores: -1 = unfavorable, 0 = neutral, +1 = favorable.").font = NOTE_FONT
    ws3.merge_cells(start_row=note_row, start_column=15, end_row=note_row, end_column=19)
    ws3.cell(row=note_row + 1, column=15,
             value="'Confirmed Starter?' = N overrides everything -> Verdict shows 'Not Confirmed - Skip'.").font = NOTE_FONT
    ws3.merge_cells(start_row=note_row + 1, start_column=15, end_row=note_row + 1, end_column=19)

    FIRST_DATA_ROW3 = HEADER_ROW3 + 1
    n_checklist_rows = len(checklist_df) if checklist_df is not None else 0
    LAST_DATA_ROW3 = FIRST_DATA_ROW3 + max(14, n_checklist_rows + 3)

    if checklist_df is not None and len(checklist_df):
        for i, row in checklist_df.iterrows():
            r = FIRST_DATA_ROW3 + i
            ws3.cell(row=r, column=col_idx3["Date"], value=today_str).font = BASE_FONT
            ws3.cell(row=r, column=col_idx3["Player"], value=row["Player"]).font = BASE_FONT
            ws3.cell(row=r, column=col_idx3["Opponent (3-letter code)"], value=row["Opponent"]).font = BASE_FONT
            ws3.cell(row=r, column=col_idx3["Confirmed Starter? (Y/N)"], value=row["InLineup"]).font = BASE_FONT
            for csv_col, header in [("Park", "Ballpark Factor"), ("BullpenHook", "Bullpen Hook Risk"),
                                     ("RecentForm", "Recent Form")]:
                val = row.get(csv_col)
                val = None if (val is None or (isinstance(val, float) and math.isnan(val))) else int(val)
                ws3.cell(row=r, column=col_idx3[header], value=val).font = BASE_FONT

    for r in range(FIRST_DATA_ROW3, LAST_DATA_ROW3 + 1):
        d_f = (f'=IF($B{r}="","",IFERROR(INDEX(\'All Starters\'!$P:$P,MATCH($B{r},\'All Starters\'!$B:$B,0)),'
               f'"Check spelling"))')
        ws3.cell(row=r, column=col_idx3["Season Tier"], value=d_f).font = BASE_FONT
        e_f = (f'=IF($B{r}="","",IFERROR(INDEX($P${HEADER_ROW3 + 1}:$P${tier_ref_last},'
               f'MATCH($D{r},$O${HEADER_ROW3 + 1}:$O${tier_ref_last},0)),0))')
        ws3.cell(row=r, column=col_idx3["Base Score"], value=e_f).font = BASE_FONT
        g_f = (f'=IF($C{r}="","",IFERROR(INDEX($Q${team_ref_start + 1}:$Q${team_ref_last},'
               f'MATCH($C{r},$O${team_ref_start + 1}:$O${team_ref_last},0)),"Unknown team code"))')
        ws3.cell(row=r, column=col_idx3["Opp K-Vuln (auto)"], value=g_f).font = BASE_FONT
        l_f = (f'=IF($B{r}="","",IF($F{r}="N","N/A",'
               f'IF(ISNUMBER($E{r}),$E{r},0)+IF(ISNUMBER($G{r}),$G{r},0)+IF(ISNUMBER($H{r}),$H{r},0)'
               f'+IF(ISNUMBER($I{r}),$I{r},0)+IF(ISNUMBER($J{r}),$J{r},0)))')
        ws3.cell(row=r, column=col_idx3["Total Score"], value=l_f).font = BASE_FONT
        total_col = col3("Total Score")
        m_f = (f'=IF($B{r}="","",IF($D{r}="Check spelling","Check player name",'
               f'IF($F{r}="N","Not Confirmed - Skip",'
               f'IF(ISNUMBER(${total_col}{r}),IF(${total_col}{r}>=4,"Strong Play",'
               f'IF(${total_col}{r}>=1,"Consider","Pass")),""))))')
        ws3.cell(row=r, column=col_idx3["Verdict"], value=m_f).font = BASE_FONT
        ws3.cell(row=r, column=col_idx3["Base Score"]).number_format = "+0;-0;0"
        ws3.cell(row=r, column=col_idx3["Opp K-Vuln (auto)"]).number_format = "+0;-0;0"
        ws3.cell(row=r, column=col_idx3["Total Score"]).number_format = "+0;-0;0"

    dv_lineup = DataValidation(type="list", formula1='"Y,N"', allow_blank=True)
    ws3.add_data_validation(dv_lineup)
    dv_lineup.add(f"{col3('Confirmed Starter? (Y/N)')}{FIRST_DATA_ROW3}:{col3('Confirmed Starter? (Y/N)')}{LAST_DATA_ROW3}")

    dv_factor = DataValidation(type="list", formula1='"-1,0,1"', allow_blank=True)
    ws3.add_data_validation(dv_factor)
    for h in ["Ballpark Factor", "Bullpen Hook Risk", "Recent Form"]:
        dv_factor.add(f"{col3(h)}{FIRST_DATA_ROW3}:{col3(h)}{LAST_DATA_ROW3}")
        for r in range(FIRST_DATA_ROW3, LAST_DATA_ROW3 + 1):
            ws3.cell(row=r, column=col_idx3[h]).number_format = "+0;-0;0"

    vcol = col3("Verdict")
    vrng = f"{vcol}{FIRST_DATA_ROW3}:{vcol}{LAST_DATA_ROW3}"
    for verdict, color in [("Strong Play", "C6EFCE"), ("Consider", "FFF2CC"), ("Pass", "FCE4D6"),
                            ("Not Confirmed - Skip", "F2F2F2")]:
        ws3.conditional_formatting.add(
            vrng, FormulaRule(formula=[f'${vcol}{FIRST_DATA_ROW3}="{verdict}"'],
                              fill=PatternFill("solid", fgColor=color)))

    widths3 = {"Date": 11, "Player": 19, "Opponent (3-letter code)": 15, "Season Tier": 13, "Base Score": 10,
               "Confirmed Starter? (Y/N)": 16, "Opp K-Vuln (auto)": 14, "Ballpark Factor": 12,
               "Bullpen Hook Risk": 14, "Recent Form": 11, "Total Score": 10, "Verdict": 18}
    for h, w in widths3.items():
        ws3.column_dimensions[col3(h)].width = w
    ws3.column_dimensions["O"].width = 14
    ws3.column_dimensions["P"].width = 9
    ws3.column_dimensions["Q"].width = 10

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
    ws4.cell(row=r, column=1, value="Methodology & Notes -- Pitcher Strikeout Tracker").font = TITLE_FONT
    r += 2

    r = write_block(r, "Data source & snapshot", [
        "Built from Baseball-Reference's season-long standard pitching leaderboard (starters, GS>0) and "
        "team standard batting leaderboard (for opponent strikeout rate). Point-in-time snapshot -- refresh "
        "periodically as the season progresses.",
    ])
    r = write_block(r, "Column definitions", [
        "K per 9 -- strikeouts per 9 innings, the standard rate stat.",
        "K per Start -- strikeouts divided by games started (SO/GS). This is the PRIMARY tier metric here, "
        "not K/9 alone, because a prop line is written against a single start, and total Ks in a start depend "
        "on BOTH rate (K/9) and workload (innings per outing) -- a high-K/9 pitcher who only goes 5 innings "
        "caps out lower than a slightly-lower-K/9 pitcher who goes 7.",
        "K Tier -- built from K per Start: Elite >=7.5, Strong 6.5-7.5, Above Average 5.5-6.5, Average 4.5-5.5, "
        "Modest <4.5.",
        "Opp K-Vuln (auto) -- the OPPOSING team's batting strikeout rate (their hitters' SO/PA), converted to "
        "+1/0/-1 automatically from an embedded team reference table on the Checklist tab. You do not need to "
        "look this up manually each game -- just enter the 3-letter opponent code and the formula resolves it. "
        "+1 = opponent whiffs a lot (>=23% of PA), 0 = league-average-ish (20-23%), -1 = contact-oriented "
        "lineup (<20%).",
    ])
    r = write_block(r, "What this does NOT include", [
        "Umpire strike-zone tendency (some umpires call a meaningfully tighter or looser zone -- a real, "
        "documented factor for K props that isn't in this data).",
        "Weather -- has far less effect on strikeouts than on home runs, deliberately not modeled the same way.",
        "Confirmed lineup-specific opponent construction (a team's SEASON K rate may not match tonight's "
        "specific 9 hitters if a contact-heavy regular is out, etc.) -- check the actual confirmed lineup.",
        "Bullpen Hook Risk and Recent Form are manual factors -- a manager's tendency to pull starters early "
        "regardless of performance caps a strikeout ceiling no matter how dominant the stuff is that night.",
    ])
    r = write_block(r, "Keeping this current", [
        "Data refresh: paste updated numbers into columns E:K of 'All Starters' (ERA, G, GS, IP, H, BB, SO) -- "
        "formulas in L:P recalculate automatically. IP must stay in baseball notation (X.1/X.2), not decimal.",
        "Team K rates change slowly over a season -- refresh the embedded team reference table every few weeks, "
        "not every game.",
    ])
    r = write_block(r, "A note on using this", [
        "This is a decision-support tool built from public season statistics, not a guarantee. Strikeout "
        "totals in any single start have real variance even for the best pitchers against the most "
        "strikeout-prone lineups. Treat the Verdict as a structured starting point, not a final answer.",
    ])


def main():
    ap = argparse.ArgumentParser(description="Build the MLB Pitcher Strikeout Prop Tracker workbook.")
    ap.add_argument("--data", required=True, help="CSV of starting pitcher stats.")
    ap.add_argument("--teams", required=True, help="CSV of team batting PA/SO for opponent K-vulnerability.")
    ap.add_argument("--checklist", default=None, help="Optional CSV of researched matchups for the Checklist tab.")
    ap.add_argument("--out", required=True, help="Output .xlsx path.")
    ap.add_argument("--top-n", type=int, default=40, help="Rows in the Top K Threats tab (default 40).")
    ap.add_argument("--game-note", default=None, help="One-line note shown atop the Checklist tab.")
    ap.add_argument("--today", default=None, help="Date string (YYYY-MM-DD) stamped on checklist rows.")
    args = ap.parse_args()

    df = pd.read_csv(args.data)
    teams_df = pd.read_csv(args.teams)
    teams_df["K_pct"] = teams_df["SO"] / teams_df["PA"] * 100
    checklist_df = pd.read_csv(args.checklist) if args.checklist else None
    today_str = args.today or pd.Timestamp.today().strftime("%Y-%m-%d")

    wb = Workbook()
    ws1, col_idx1, _ = build_all_starters(wb, df)
    ws2 = build_top_threats(wb, df, col_idx1, args.top_n)
    ws3 = build_checklist(wb, checklist_df, teams_df, args.game_note, today_str)
    build_methodology(wb)

    wb._sheets = [ws2, ws1, ws3, wb["Methodology & Notes"]]
    wb.active = 0

    wb.save(args.out)
    print(f"Saved {args.out} -- {len(df)} pitchers, {len(teams_df)} teams, "
          f"{len(checklist_df) if checklist_df is not None else 0} checklist rows.")
    print("Next: python build/recalc.py " + args.out + " 60")


if __name__ == "__main__":
    main()
