#!/usr/bin/env python3
"""
Recalculate an .xlsx's formulas with LibreOffice (headless) and report formula errors.
Optional: if LibreOffice isn't installed, prints a notice and exits 0 -- the workbook is
still valid; Excel/Google Sheets will compute formulas on open. Install LibreOffice to
get pre-shipped cached values and the error scan.

    python build/recalc.py output/MLB_HR_Prop_Tracker.xlsx
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ERR = {"#DIV/0!", "#N/A", "#NAME?", "#NULL!", "#NUM!", "#REF!", "#VALUE!"}


def main(path: str):
    p = Path(path).resolve()
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        print(json.dumps({"status": "skipped", "reason": "LibreOffice not found; formulas will compute on open"}))
        return 0
    with tempfile.TemporaryDirectory() as td:
        subprocess.run([soffice, "--headless", "--convert-to", "xlsx", "--outdir", td, str(p)],
                       check=True, capture_output=True, timeout=180)
        out = Path(td) / p.name
        if out.exists():
            shutil.copy(out, p)
    from openpyxl import load_workbook
    wb = load_workbook(p, data_only=True)
    errors, total = [], 0
    wbf = load_workbook(p, data_only=False)
    for ws in wbf.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    total += 1
                    v = wb[ws.title][c.coordinate].value
                    if isinstance(v, str) and v in ERR:
                        errors.append(f"{ws.title}!{c.coordinate}={v}")
    print(json.dumps({"status": "success" if not errors else "errors_found",
                      "total_formulas": total, "total_errors": len(errors), "errors": errors[:20]}, indent=1))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
