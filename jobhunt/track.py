"""Track application progress + report response stats.

    python -m jobhunt.track --stats
    python -m jobhunt.track --mark <job_key> applied|referral_sent|responded|interview|rejected

Status funnel: new -> prepared -> applied/referral_sent -> responded -> interview.
Use it to see which resume variant actually converts.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from .store import Store

STATUSES = ["new", "prepared", "applied", "referral_sent", "responded",
            "interview", "rejected"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    ap.add_argument("--stats", action="store_true")
    ap.add_argument("--mark", nargs=2, metavar=("JOB_KEY", "STATUS"))
    args = ap.parse_args()
    store = Store(Path(args.root) / "data" / "jobs.db")

    if args.mark:
        key, status = args.mark
        if status not in STATUSES:
            raise SystemExit(f"status must be one of {STATUSES}")
        store.set_status(key, status)
        print(f"marked {key} -> {status}")

    if args.stats or not args.mark:
        s = store.stats()
        print("\n=== PIPELINE STATS ===")
        print(f"total jobs tracked : {s['total']}")
        print("by status          :")
        for st in STATUSES:
            if s["by_status"].get(st):
                print(f"    {st:<14}: {s['by_status'][st]}")
        print(f"reached/applied    : {s['applied_or_reached']}")
        print(f"responses          : {s['responses']}  ({s['response_rate_pct']}% response rate)")
        if s["by_variant"]:
            print(f"resume variants    : {s['by_variant']}")


if __name__ == "__main__":
    main()
