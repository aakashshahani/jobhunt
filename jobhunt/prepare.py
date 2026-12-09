"""Prepare the top-N queued jobs for application:
  tailor a resume  ->  find contacts  ->  draft referral emails  ->  mark 'resume_ready'.

Usage:
    python -m jobhunt.prepare --top 10 --min-score 60
Outputs land in output/<Company>_<jobid>/ (resume PDF + outreach_*.txt).
"""
from __future__ import annotations

import argparse
import json
import logging
import re
from pathlib import Path

from . import contacts, keywordgap, llm, outreach, report, tailor
from .store import Store

log = logging.getLogger("jobhunt.prepare")


def run(root: str | Path = ".", top: int = 10, min_score: int = 0):
    root = Path(root)
    store = Store(root / "data" / "jobs.db")
    profile = root / "config" / "profile.md"
    out_root = root / "output"
    jobs = store.fetch(status="new", limit=top, min_score=min_score)
    log.info("preparing %d job(s)", len(jobs))
    if not llm.available():
        log.warning("ANTHROPIC_API_KEY not set -> resumes/outreach will be skipped; "
                    "still doing contact discovery + status updates")

    profile_text = profile.read_text(encoding="utf-8")
    manifest = []
    for j in jobs:
        entry = {"job": j.key(), "title": j.title, "company": j.company_name,
                 "url": j.url, "fit_score": j.fit_score, "variant": j.resume_variant}
        res = tailor.tailor(j, out_root) if llm.available() else None
        entry["resume"] = res

        # #3 keyword-gap: JD vs the tailored resume (or profile if no resume yet)
        jd_text = tailor.fetch_jd_text(j)
        resume_text = profile_text
        if res and res.get("tex") and Path(res["tex"]).exists():
            resume_text = re.sub(r"\\[a-zA-Z]+|[{}]", " ", Path(res["tex"]).read_text(encoding="utf-8"))
        gap = keywordgap.analyze(jd_text, resume_text)
        entry["keyword_gap"] = gap

        # contacts (alumni-ranked) + outreach drafts
        cs = contacts.find_contacts(j.company_name)
        entry["contacts"] = cs
        entry["has_alumni"] = any(c.get("alumni") for c in cs)
        job_dir = out_root / f"{tailor._slug(j.company_name)}_{j.job_id}"
        drafts = []
        for c in cs[:2]:
            d = outreach.draft(j, c, profile, job_dir) if llm.available() else None
            if d:
                drafts.append(d)
        entry["outreach"] = drafts

        store.set_status(j.key(), "resume_ready")
        manifest.append(entry)
        log.info("prepared %s (%s) | resume=%s | ATS match=%d%% (%d/%d kw; missing: %s) | "
                 "contacts=%d (alumni=%s)",
                 j.company_name, j.title, "ok" if res and res.get("pdf") else "-",
                 gap["coverage_pct"], len(gap["matched"]), gap["jd_keyword_count"],
                 ", ".join(gap["missing"][:5]) or "none", len(cs), entry["has_alumni"])

    # #5 referral-first: rank jobs with an alumni contact, then any contact, then fit
    manifest.sort(key=lambda e: (e.get("has_alumni", False), bool(e["contacts"]),
                                 e.get("fit_score") or 0), reverse=True)

    out_root.mkdir(parents=True, exist_ok=True)
    (out_root / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    rep = report.generate(root)
    print(f"\nPrepared {len(manifest)} job(s), ranked referral-first. "
          f"See output/manifest.json and your briefing -> {rep}")
    return manifest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--min-score", type=int, default=0)
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)-7s %(name)s: %(message)s")
    # load .env
    envf = Path(args.root) / ".env"
    if envf.exists():
        import os
        for line in envf.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())
    run(args.root, args.top, args.min_score)


if __name__ == "__main__":
    main()
