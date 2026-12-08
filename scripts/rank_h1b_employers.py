import collections
import csv
import sys
import time

from openpyxl import load_workbook

t = time.time()
tech = collections.Counter(); allocc = collections.Counter(); names = {}; seen = set(); dup = 0
for q in ("Q1", "Q2", "Q3", "Q4"):
    ws = load_workbook(f"lca_fy2025_{q}.xlsx", read_only=True).active
    rows = ws.iter_rows(values_only=True); hdr = [str(h) for h in next(rows)]; ix = {h: i for i, h in enumerate(hdr)}
    n = 0
    for r in rows:
        case = r[ix["CASE_NUMBER"]]
        if not case:
            continue
        if case in seen:  # a case can appear in two quarterly files
            dup += 1; continue
        seen.add(case); n += 1
        if r[ix["CASE_STATUS"]] not in ("Certified", "Certified - Withdrawn") or r[ix["VISA_CLASS"]] != "H-1B":
            continue
        name = (r[ix["EMPLOYER_NAME"]] or "").strip()
        key = name.upper().replace(",", "").replace(".", "")
        names.setdefault(key, name)
        allocc[key] += 1
        if str(r[ix["SOC_CODE"]] or "").startswith("15-"):
            tech[key] += 1
    print(q, n, "cases", round(time.time() - t), "s", file=sys.stderr)
print("dups skipped", dup, "| certified H-1B employers", len(allocc), "| total certified", sum(allocc.values()),
      "| tech", sum(tech.values()), file=sys.stderr)
with open("all_h1b_tech.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["rank", "employer", "tech_lcas_fy2025", "all_lcas_fy2025"])
    for i, (k, c) in enumerate(tech.most_common(), 1):
        w.writerow([i, names[k], c, allocc[k]])
with open("all_h1b_alloccs.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["rank", "employer", "tech_lcas_fy2025", "all_lcas_fy2025"])
    for i, (k, c) in enumerate(allocc.most_common(), 1):
        w.writerow([i, names[k], tech[k], c])
