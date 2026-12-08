#!/usr/bin/env python
"""Entry point: python run.py  (reads config/, writes data/queue.csv)."""
from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path

# load .env if present (no hard dependency on python-dotenv)
_envf = Path(__file__).parent / ".env"
if _envf.exists():
    for line in _envf.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

from jobhunt import pipeline  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(Path(__file__).parent))
    ap.add_argument("--strict-sponsors", action="store_true",
                    help="drop companies with NO sponsorship record "
                         "(default: keep + flag unknowns, since newer sponsors "
                         "may be absent from older data)")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)-7s %(name)s: %(message)s",
    )
    summary = pipeline.run(args.root, drop_non_sponsors=args.strict_sponsors)

    print("\n=== SOURCING SUMMARY ===")
    print(f"raw jobs sourced   : {summary['raw']}")
    print(f"passed filters     : {summary['kept'] + summary['dropped_non_sponsors']}")
    print(f"  drops            : {summary['drops']}")
    print(f"region             : {summary.get('region', 'us').upper()}")
    if summary.get("region", "us") == "us":
        print(f"sponsorship loaded : {summary['sponsorship_loaded']}"
              f"  (dropped {summary['dropped_non_sponsors']} non-sponsors)")
    print(f"new this run       : {summary['new']}")
    print(f"queue CSV          : {summary['csv']}")
    print(f"morning briefing   : {summary.get('report','-')}")
    if summary.get("region", "us") == "us" and not summary["sponsorship_loaded"]:
        print("\nNOTE: no H-1B data loaded yet -> sponsorship filter OFF. "
              "Run scripts/fetch_sponsorship.py to enable it.")


if __name__ == "__main__":
    main()
