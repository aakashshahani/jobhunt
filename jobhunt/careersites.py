"""Company career sites via fantastic.jobs' Apify actor
(`fantastic-jobs/career-site-job-listing-api`): 54 ATS incl. Workday, iCIMS,
SuccessFactors, Eightfold, plus Google / Meta / Apple / Amazon's own sites.

Scoped to config/target_companies.yaml (top H-1B tech sponsors) so we only pay
for jobs at companies that actually sponsor. Companies already covered by a
free source (`free:`) are skipped. Cost: billed per job returned, so the
title / level / location filters below are applied server-side.
"""
from __future__ import annotations

import logging
from pathlib import Path

import yaml

from . import failures
from .apify_source import ApifySource, _parse_date
from .models import Job

log = logging.getLogger("jobhunt.careersites")

ACTOR = "fantastic-jobs/career-site-job-listing-api"

# server-side title net (prefix match with :*) — broad; our own role filter
# does precision afterwards. Every extra match costs money, so keep it tight.
DEFAULT_TITLES = [
    "Software:*", "Developer", "SDE", "SWE", "Programmer", "Full Stack", "Backend", "Back End",
    "Frontend", "Front End", "Machine Learning", "ML Engineer", "AI Engineer", "Applied Scientist",
    "Data Engineer", "Data Scientist", "Research Engineer", "Research Scientist",
    "Member of Technical Staff", "Forward Deployed", "Platform Engineer", "Infrastructure Engineer",
    "Analytics Engineer", "Data Science",
    # consulting / IT-services new-grad tech titles
    "Technology Analyst", "Technology Consultant", "Technology Consulting", "Solution Analyst",
    "Solutions Analyst", "Programmer Analyst",
]
DEFAULT_TITLE_EXCLUDE = [
    "Senior", "Sr", "Staff", "Principal", "Lead", "Manager", "Director", "Head", "Intern:*",
    "Architect", "Vice President", "VP", "Distinguished", "Fellow",
]


def load_targets(root: Path, include_staffing: str | bool = "large") -> tuple[list[str], list[str]]:
    """Return (domains, names) to query: paid-source targets only.
    include_staffing: "none" | "large" (established consulting/IT services) | "all"."""
    if include_staffing is True:
        include_staffing = "all"
    elif include_staffing is False:
        include_staffing = "none"
    allowed = {"none": set(), "large": {"large"}, "all": {"large", "small"}}[include_staffing]
    p = root / "config" / "target_companies.yaml"
    if not p.exists():
        log.warning("no %s -> run scripts/build_targets.py", p)
        return [], []
    targets = (yaml.safe_load(p.read_text(encoding="utf-8")) or {}).get("targets", [])
    domains, names = [], []
    for t in targets:
        if t.get("free") or (t.get("staffing") and t["staffing"] not in allowed):
            continue
        if t.get("domain"):
            domains.append(t["domain"])
            domains.extend(t.get("alt_domains") or [])
        else:
            names.append(t["name"])
    return sorted(set(domains)), names


def _to_job(it: dict) -> Job:
    locs = it.get("locations_derived") or []
    loc = "; ".join(l if isinstance(l, str) else str(l) for l in locs) or ""
    remote = it.get("ai_work_arrangement")
    notes = []
    if it.get("ai_visa_sponsorship") is True:
        notes.append("JD mentions visa sponsorship")
    if it.get("ai_experience_level"):
        notes.append(f"exp {it['ai_experience_level']} yrs")
    return Job(
        source="careersite",
        company=it.get("domain_derived") or it.get("source_domain") or (it.get("organization") or "").lower(),
        company_name=it.get("organization") or it.get("org_linkedin_name") or "Unknown",
        title=(it.get("title") or "").strip(),
        location=loc,
        url=it.get("url") or "",
        job_id=str(it.get("id") or it.get("url") or ""),
        posted_at=_parse_date(it.get("date_posted") or it.get("date_created")),
        remote=True if remote in ("Remote Solely", "Remote OK") else None,
        description=it.get("description_text") or "",
        notes="; ".join(notes),
    )


def fetch(cfg: dict, root: Path, token: str) -> list[Job]:
    domains, names = load_targets(root, cfg.get("include_staffing", "large"))
    if not domains and not names:
        return []
    base = {
        "timeRange": cfg.get("time_range", "24h"),
        "limit": int(cfg.get("max_jobs_per_run", 500)),
        "titleSearch": cfg.get("title_search", DEFAULT_TITLES),
        "titleExclusionSearch": cfg.get("title_exclude", DEFAULT_TITLE_EXCLUDE),
        "locationSearch": cfg.get("locations", ["United States"]),
        "aiEmploymentTypeFilter": cfg.get("employment_types", ["FULL_TIME"]),
        "descriptionType": "text",
        "removeAgency": True,
    }
    if cfg.get("experience_levels"):
        base["aiExperienceLevelFilter"] = cfg["experience_levels"]
    src = ApifySource(token)
    runs = []
    if domains:
        runs.append(("domains", {**base, "domainFilter": domains}))
    if names:  # name-only targets (small firms) — prefix match on organization
        runs.append(("names", {**base, "organizationSearch": [f"{n}:*" for n in names]}))
    jobs: list[Job] = []
    for label, run_input in runs:
        try:
            items = src._run(cfg.get("actor", ACTOR), run_input)
        except Exception as e:  # noqa: BLE001
            log.warning("career-site run (%s) failed: %s", label, e)
            failures.add(f"careersites/{label}")
            continue
        if len(items) >= base["limit"]:
            log.warning("career-site run (%s) hit limit=%d -> raise max_jobs_per_run or "
                        "tighten filters; some jobs were not returned", label, base["limit"])
        jobs.extend(_to_job(it) for it in items)
    log.info("career sites: %d jobs from %d domains + %d names", len(jobs), len(domains), len(names))
    return jobs
