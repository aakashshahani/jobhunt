"""Direct pullers for big-tech career sites that DON'T use Greenhouse/Lever/Ashby.

Amazon.jobs has a clean public JSON API (sorted by recent, returns descriptions),
so it plugs in like the ATS pullers. Meta/Apple/Microsoft/Google are harder
(GraphQL / locked APIs) and are left to JobSpy for now.
"""
from __future__ import annotations

import logging
from datetime import UTC

import requests
from dateutil import parser as dtparser

from . import failures
from .models import Job

log = logging.getLogger("jobhunt.bigtech")

TIMEOUT = 25
HEADERS = {"User-Agent": "Mozilla/5.0 job-hunt-sourcer/0.1"}


def _posted(s):
    if not s:
        return None
    try:
        dt = dtparser.parse(str(s))
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except Exception:  # noqa: BLE001
        return None


def fetch_amazon(cfg: dict) -> list[Job]:
    loc = cfg.get("location", "USA")
    limit = cfg.get("result_limit", 100)
    pages = cfg.get("pages", 2)
    out: list[Job] = []
    for q in cfg.get("queries", ["software engineer"]):
        for p in range(pages):
            url = ("https://www.amazon.jobs/en/search.json"
                   f"?base_query={requests.utils.quote(q)}"
                   f"&loc_query={requests.utils.quote(loc)}"
                   f"&sort=recent&result_limit={limit}&offset={p * limit}")
            try:
                data = requests.get(url, headers=HEADERS, timeout=TIMEOUT).json()
            except Exception as e:  # noqa: BLE001
                log.warning("amazon %r p%d failed: %s", q, p, e)
                failures.add(f"amazon/{q} p{p}")
                break
            jobs = data.get("jobs", [])
            if not jobs:
                break
            for j in jobs:
                if j.get("is_intern") or j.get("is_manager"):
                    continue
                desc = " ".join(str(j.get(k, "")) for k in
                                ("description_short", "basic_qualifications", "description"))
                out.append(Job(
                    source="amazon",
                    company="amazon", company_name="Amazon",
                    title=(j.get("title") or "").strip(),
                    location=j.get("normalized_location") or j.get("city", "") or "USA",
                    url="https://www.amazon.jobs" + (j.get("job_path") or ""),
                    job_id=str(j.get("id", "")),
                    posted_at=_posted(j.get("posted_date")),
                    department=j.get("job_category", "") or "",
                    description=desc,
                ))
        log.info("amazon %-32r -> running total %d", q, len(out))
    return out


FETCHERS = {"amazon": fetch_amazon}


def fetch_all(companies: dict) -> list[Job]:
    jobs: list[Job] = []
    for name, fetch in FETCHERS.items():
        cfg = companies.get(name, {}) or {}
        if cfg.get("enabled"):
            got = fetch(cfg)
            log.info("%s: %d jobs", name, len(got))
            jobs.extend(got)
    return jobs
