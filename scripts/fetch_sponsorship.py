#!/usr/bin/env python
"""Build data/h1b_employers.txt (one employer name per line) from an official
H-1B dataset, so the pipeline's sponsorship filter can turn on.

Two supported sources (both free):

1) USCIS H-1B Employer Data Hub  (recommended, employer-level)
   https://www.uscis.gov/tools/reports-and-studies/h-1b-employer-data-hub
   -> "Employer Data Hub Files" -> download a fiscal-year CSV.

2) DOL OFLC LCA Disclosure Data  (larger, application-level)
   https://www.dol.gov/agencies/eta/foreign-labor/performance
   -> LCA Programs (H-1B) disclosure file (.xlsx).

Usage:
    python scripts/fetch_sponsorship.py path/to/download.csv
    python scripts/fetch_sponsorship.py path/to/download.csv --column "Employer (Petitioner) Name"

Auto-detects the employer-name column if --column is omitted.
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

CANDIDATE_COLUMNS = [
    "Employer (Petitioner) Name", "Employer Name", "EMPLOYER_NAME",
    "Petitioner", "Company", "employer_name",
]
OUT = Path(__file__).resolve().parents[1] / "data" / "h1b_employers.txt"


def pick_column(header: list[str]) -> str | None:
    for c in CANDIDATE_COLUMNS:
        if c in header:
            return c
    for h in header:  # fuzzy: any header containing "employer"
        if "employer" in h.lower():
            return h
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv_path", help="downloaded USCIS/DOL CSV")
    ap.add_argument("--column", help="employer-name column (auto-detected if omitted)")
    args = ap.parse_args()

    src = Path(args.csv_path)
    if not src.exists():
        sys.exit(f"file not found: {src}")

    names: set[str] = set()
    with open(src, newline="", encoding="utf-8", errors="ignore") as f:
        reader = csv.DictReader(f)
        col = args.column or pick_column(reader.fieldnames or [])
        if not col:
            sys.exit(f"could not find employer column in: {reader.fieldnames}")
        print(f"using column: {col!r}")
        for row in reader:
            v = (row.get(col) or "").strip()
            if v:
                names.add(v)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(sorted(names)), encoding="utf-8")
    print(f"wrote {len(names):,} employer names -> {OUT}")


if __name__ == "__main__":
    main()
