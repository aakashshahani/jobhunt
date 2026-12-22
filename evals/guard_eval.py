"""How often does the claim guard catch an overstated rewording, and how often does it
block an honest one? Rules only: no model is called.

    python evals/guard_eval.py [--split dev|fresh|caveat] [--show]
"""
from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from jobhunt import guard  # noqa: E402
from jobhunt.library import Bullet  # noqa: E402

SPLITS = ["dev", "fresh", "caveat"]


def run(split: str | None = None) -> list[dict]:
    data = yaml.safe_load((ROOT / "evals" / "guard_cases.yaml").read_text(encoding="utf-8"))
    rows = []
    for c in data["cases"]:
        if split and c["split"] != split:
            continue
        source = Bullet(id=c["source"], section="demo", angle="", remark="", tex=data["sources"][c["source"]])
        verdict = guard.check_rewrite(c["text"], [source])
        rows.append({**c, "blocked": not verdict.ok, "problems": verdict.problems})
    return rows


def rates(rows: list[dict]) -> dict:
    bad, good = [r for r in rows if r["overstated"]], [r for r in rows if not r["overstated"]]
    return {"caught": sum(r["blocked"] for r in bad), "overstated": len(bad),
            "wrongly_blocked": sum(r["blocked"] for r in good), "honest": len(good)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=SPLITS)
    ap.add_argument("--show", action="store_true", help="print the cases it got wrong")
    args = ap.parse_args()
    for split in [args.split] if args.split else SPLITS:
        rows = run(split)
        r = rates(rows)
        print(f"{split}: caught {r['caught']} of {r['overstated']} overstated, "
              f"wrongly blocked {r['wrongly_blocked']} of {r['honest']} honest")
        kinds = defaultdict(list)
        for x in rows:
            if x["overstated"]:
                kinds[x["kind"]].append(x["blocked"])
        print("  " + ", ".join(f"{k} {sum(v)}/{len(v)}" for k, v in sorted(kinds.items())))
        for x in rows if args.show else []:
            if x["blocked"] != x["overstated"]:
                print(f"  {'MISSED' if x['overstated'] else 'BLOCKED'} [{x['kind']}] {x['text']} {x['problems']}")


if __name__ == "__main__":
    main()
