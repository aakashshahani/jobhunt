#!/usr/bin/env python
"""Render config/hk_programmes.yaml -> output/hk_programmes.md, sorted by
deadline, with days-left countdowns and eligibility verdicts.

Usage: .venv/Scripts/python.exe scripts/hk_programmes.py
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
ICON = {"yes": "✅ eligible", "no": "❌ not eligible", "check": "❔ check"}


def _deadline(p) -> date | None:
    d = p.get("deadline")
    if isinstance(d, date):
        return d
    try:
        return date.fromisoformat(str(d))
    except ValueError:
        return None


def main() -> str:
    data = yaml.safe_load((ROOT / "config" / "hk_programmes.yaml").read_text(encoding="utf-8"))
    progs = data["programmes"]
    today = date.today()
    elig = [p for p in progs if str(p.get("eligible")) != "no"]
    no = [p for p in progs if str(p.get("eligible")) == "no"]

    def key(p):
        d = _deadline(p)
        return (d is None, d or date.max, p.get("priority", 5))

    # your own eligibility note lives in the (gitignored) yaml, not in the code
    note = (data.get("profile_note") or "").strip()
    L = ["# Hong Kong 2027 Graduate Programmes", f"_Updated {today:%d %b %Y}_", ""]
    L += [*note.splitlines(), ""] if note else []
    L += ["## Apply to these", "", "| Deadline | Days left | Employer | Programme | Status | Notes |",
          "|---|---:|---|---|---|---|"]
    for p in sorted(elig, key=key):
        d = _deadline(p)
        left = (d - today).days if d else None
        if left is not None and left < 0:
            continue
        urgent = " 🔴" if left is not None and left <= 7 else ""
        L.append(f"| {d or p.get('deadline')} | {'' if left is None else left}{urgent} | "
                 f"**{p['employer']}** | [{p['programme']}]({p['url']}) | {ICON[str(p['eligible']).lower()]}"
                 f"{'' if p.get('verified') else ' (unverified)'} | {p.get('note', p.get('rules', ''))} |")
    L += ["", "## Not eligible (and why) — don't spend time here", "",
          "| Employer | Programme | Why |", "|---|---|---|"]
    for p in sorted(no, key=lambda p: p["employer"]):
        L.append(f"| {p['employer']} | [{p['programme']}]({p['url']}) | {p.get('note') or p.get('rules')} |")
    L += ["", "## Details", ""]
    for p in sorted(elig, key=key):
        L += [f"### {p['employer']} — {p['programme']}",
              f"- **Deadline:** {p.get('deadline')}  |  **Start:** {p.get('start', '—')}",
              f"- **Rules:** {p.get('rules', '—')}"]
        if p.get("process"):
            L.append(f"- **Process:** {p['process']}")
        if p.get("note"):
            L.append(f"- **Note:** {p['note']}")
        L += [f"- **Link:** {p['url']}", ""]
    out = ROOT / "output" / "hk_programmes.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(L), encoding="utf-8")
    return str(out)


if __name__ == "__main__":
    print(main())
