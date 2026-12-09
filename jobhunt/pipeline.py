"""End-to-end: source -> dedupe -> filter -> sponsorship -> store -> export."""
from __future__ import annotations

import logging
import os
import re
from pathlib import Path

import yaml

from . import ats, bigtech, careersites, failures, filters, jdscan, jobsdb, jobspy_source, report, score, sheets
from . import sponsorship as spons
from .apify_source import ApifySource
from .models import Job
from .store import _COLS, Store

log = logging.getLogger("jobhunt.pipeline")


def _load_yaml(p: Path) -> dict:
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


def _dedupe(jobs: list[Job]) -> list[Job]:
    seen, out = set(), []
    for j in jobs:
        if j.key() in seen:
            continue
        seen.add(j.key())
        out.append(j)
    return out


# prefer direct-apply sources (ATS boards + company APIs) over aggregators
# (LinkedIn/Indeed) when the same job appears twice. Direct = pref >= 3.
_SRC_PREF = {"greenhouse": 3, "lever": 3, "ashby": 3, "amazon": 3, "careersite": 3, "jobsdb": 2,
             "jobspy:seek": 2,  # JobsDB through SEEK: ships the job description, so beats LinkedIn
             "apify:linkedin": 1, "apify:indeed": 1,
             "jobspy:linkedin": 1, "jobspy:indeed": 1, "jobspy:google": 1}


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def _dedupe_cross_source(jobs: list[Job]) -> list[Job]:
    """Collapse non-direct postings (JobsDB, LinkedIn, Indeed...) of the same company, title and
    city: a copy of a direct-board posting is dropped, and among the boards only the best copy is
    kept. Direct postings (Greenhouse/Lever/Ashby...) are all kept, even same title and city.
    """
    # the key includes the city: a Singapore posting must not swallow the Hong Kong copy, and
    # "San Jose, CA" is not "San Francisco, CA". Every HK district counts as one city.
    def key(j: Job) -> tuple:
        city = "hk" if j.location and filters.is_hk(j, {}) else _norm((j.location or "").split(",")[0])
        return (_norm(j.company_name), _norm(j.title), city)
    direct = {key(j) for j in jobs if _SRC_PREF.get(j.source, 0) >= 3}
    out, seen = [], set(direct)
    # non-direct sources, best first (JobsDB > LinkedIn/Indeed): the same job
    # cross-posted on several boards is kept once
    for j in sorted(jobs, key=lambda x: -_SRC_PREF.get(x.source, 0)):
        k = key(j)
        if _SRC_PREF.get(j.source, 0) < 3:
            if k in seen:
                continue  # duplicate of a direct posting or of another board's copy
            seen.add(k)
        out.append(j)
    return out


def run(root: str | Path = ".", drop_non_sponsors: bool = False) -> dict:
    root = Path(root)
    companies = _load_yaml(root / "config" / "companies.yaml")
    fcfg = _load_yaml(root / "config" / "filters.yaml")

    # 1. SOURCE ------------------------------------------------------------
    failures.reset()
    jobsdb.BLOCKED.clear()  # set by jobsdb.fetch; stale if JobsDB is off this run
    jobs = ats.fetch_all(companies)
    log.info("ATS boards: %d raw jobs", len(jobs))

    # 1a. Big-tech direct APIs (Amazon etc. — not on Greenhouse/Lever/Ashby) --
    bt = bigtech.fetch_all(companies)
    if bt:
        log.info("Big-tech direct (Amazon/...): %d jobs", len(bt))
        jobs.extend(bt)

    token = os.environ.get("APIFY_TOKEN", "").strip()
    ap_cfg = companies.get("apify", {}) or {}
    if token:
        src = ApifySource(token)
        li = ap_cfg.get("linkedin", {})
        if li.get("enabled"):
            got = src.fetch_linkedin(li)
            log.info("Apify LinkedIn: %d jobs", len(got))
            jobs.extend(got)
    else:
        log.warning("APIFY_TOKEN not set -> Apify sources (career sites, LinkedIn) skipped")

    # 1a'. Company career sites for the top H-1B sponsors (fantastic.jobs) ---
    cs_cfg = companies.get("careersites", {}) or {}
    if token and cs_cfg.get("enabled"):
        got = careersites.fetch(cs_cfg, root, token)
        log.info("Career sites (top H-1B sponsors): %d jobs", len(got))
        jobs.extend(got)

    # 1a''. JobsDB Hong Kong (free public API) -----------------------------
    jd_cfg = companies.get("jobsdb", {}) or {}
    if jd_cfg.get("enabled"):
        got = jobsdb.fetch(jd_cfg, fcfg.get("max_age_days", 2))
        log.info("JobsDB HK: %d jobs", len(got))
        jobs.extend(got)

    # 1b. JobSpy (free Indeed + Google) ------------------------------------
    js_cfg = companies.get("jobspy", {}) or {}
    jobspy_source.reset_linkedin_state()
    if js_cfg.get("enabled"):
        got = jobspy_source.fetch(js_cfg)
        log.info("JobSpy (Indeed/Google): %d jobs", len(got))
        jobs.extend(got)

    # 2. DEDUPE + FILTER ---------------------------------------------------
    jobs = _dedupe(jobs)
    # filter first, then collapse cross-posts, so a copy that fails the location or
    # level filter can never knock out the copy that passes
    kept, drops, dropped_details = filters.apply_filters(jobs, fcfg)
    before_x = len(kept)
    kept = _dedupe_cross_source(kept)
    log.info("after filters: %d kept (cross-source collapsed %d) | drops: %s",
             len(kept), before_x - len(kept), drops)

    # 3. SPONSORSHIP -------------------------------------------------------
    # (US only: H-1B history. Regions where the candidate needs no visa set check_h1b: false.)
    sp = spons.Sponsorship(root / "data" / "h1b_employers.txt" if fcfg.get("check_h1b", True) else None,
                           root / "config" / "known_sponsors.txt" if fcfg.get("check_h1b", True) else None)
    dropped_ns = 0
    if fcfg.get("check_h1b", True):
        kept, dropped_ns, spons_dropped = spons.enrich(kept, sp, drop_unknown=drop_non_sponsors)
        log.info("after sponsorship: %d kept (dropped %d unknowns; strict=%s)",
                 len(kept), dropped_ns, drop_non_sponsors)
        dropped_details += spons_dropped

    # 3b. JD RED-FLAG SCAN (no-sponsorship / citizen-only / clearance / YOE) --
    kept, jd_dropped, jd_details, jd_unscanned = jdscan.enrich(kept, fcfg.get("scan_jd", True), cfg=fcfg)
    log.info("after JD scan: %d kept (dropped %d red-flags, %d not fetched so not scanned)",
             len(kept), jd_dropped, jd_unscanned)
    dropped_details += jd_details

    # 4. SCORE -------------------------------------------------------------
    # free pre-ranking for every kept job; the paid scorer only runs with an API key
    resume_text = score.default_resume_text(fcfg.get("region", "us"))
    for j in kept:
        j.prescore = score.prescore(j, resume_text)
    score.score_jobs(kept, root / "config" / "profile.md")

    # 5. STORE + PURGE + EXPORT --------------------------------------------
    store = Store(root / "data" / "jobs.db")
    new = store.upsert(kept)
    # purge stale/invalid untouched rows before exporting, so the CSV and sheet match the db
    purged = store.purge(fcfg)
    if purged:
        log.info("purged %d stale/invalid 'new' rows", purged)
    out_csv = root / "data" / "queue.csv"
    try:
        total = store.export_csv(out_csv)
        log.info("stored: %d new | %d total in db | exported %d rows -> %s",
                 new, total, total, out_csv)
    except PermissionError:
        # Excel holds the file open; the db and the briefing are what matter
        log.warning("%s is open in another program; export skipped", out_csv)

    # 6. SHEET SYNC (optional) --------------------------------------------
    if sheets.available():
        try:
            sheets.sync(_COLS, store.all_rows())
        except Exception as e:  # noqa: BLE001
            log.warning("sheet sync failed: %s", e)

    # 7. MORNING BRIEFING ---------------------------------------------------

    summary = {
        "raw": len(jobs), "kept": len(kept), "new": new,
        "drops": drops, "dropped_non_sponsors": dropped_ns,
        "dropped_jd_redflags": jd_dropped, "jd_unscanned": jd_unscanned,
        "sponsorship_loaded": sp.loaded, "region": fcfg.get("region", "us"),
        "failed_sources": list(ats.FAILED) + failures.items()
                          + (["jobsdb (bot challenge)"] if jobsdb.BLOCKED else []),
        "strict": drop_non_sponsors,
        "csv": str(out_csv),
    }
    if fcfg.get("region") == "hk" and (root / "config" / "hk_programmes.yaml").exists():
        import runpy
        try:  # refresh graduate-programme deadline countdowns
            runpy.run_path(str(root / "scripts" / "hk_programmes.py"))["main"]()
        except Exception as e:  # noqa: BLE001
            log.warning("hk_programmes render failed: %s", e)
    report_path = report.generate(root, summary)
    summary["filtered_report"] = report.generate_filtered(root, dropped_details, drops)
    log.info("wrote briefing -> %s | audit -> %s", report_path, summary["filtered_report"])
    summary["report"] = report_path
    return summary
