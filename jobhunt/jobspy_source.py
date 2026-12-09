"""FREE job sourcing via JobSpy (Indeed / Google / ZipRecruiter / LinkedIn).

No API key, no Apify. Indeed + Google are reliable; LinkedIn via any free
scraper is flaky (rate-limited) so it's off by default. Activates when
`python-jobspy` is installed and config enables it.

Has a built-in `hours_old` filter, so it only pulls fresh postings.
"""
from __future__ import annotations

import logging
import random
import threading
import time
from datetime import UTC

from dateutil import parser as dtparser

from . import failures
from .models import Job

log = logging.getLogger("jobhunt.jobspy")


def available() -> bool:
    try:
        import jobspy  # noqa: F401
        return True
    except ImportError:
        return False


def _posted(v):
    if v is None:
        return None
    s = str(v).strip()
    if not s or s.lower() in ("nat", "nan", "none"):
        return None
    try:
        dt = dtparser.parse(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except Exception:  # noqa: BLE001
        return None


def _val(row, key, default=""):
    try:
        v = row.get(key)
    except Exception:  # noqa: BLE001
        v = None
    if v is None:
        return default
    s = str(v)
    return default if s.lower() in ("nan", "nat", "none") else s


def fetch(cfg: dict) -> list[Job]:
    if not available():
        log.warning("python-jobspy not installed -> JobSpy source skipped "
                    "(pip install python-jobspy)")
        return []
    from jobspy import scrape_jobs

    sites = cfg.get("sites", ["indeed", "google"])
    location = cfg.get("location", "United States")
    hours_old = cfg.get("hours_old", 48)
    wanted = cfg.get("results_per_query", 50)
    country = cfg.get("country_indeed", "USA")
    # Descriptions: Indeed returns them with the search, and SEEK (JobsDB) fetches a whole
    # page of them in one request, so both stay on. LinkedIn needs one page load per job and
    # rate-limits hard (429 after a handful), so its search is listings only; descriptions
    # are fetched later, one at a time, for the jobs that survive the filters
    # (linkedin_description below), or on demand when Claude opens a job.
    out: list[Job] = []
    # per-site so one blocked site (e.g. LinkedIn rate-limit) doesn't kill the rest
    for q in cfg.get("queries", []):
        for site in sites:
            try:
                df = scrape_jobs(site_name=[site], search_term=q, location=location,
                                 results_wanted=wanted, hours_old=hours_old,
                                 country_indeed=country, fetch_description=site != "linkedin",
                                 verbose=0)
            except Exception as e:  # noqa: BLE001
                log.warning("jobspy %s / %r failed: %s", site, q, e)
                failures.add(f"jobspy:{site}/{q}")
                continue
            n = 0
            for _, r in df.iterrows():
                company = _val(r, "company", "unknown")
                out.append(Job(
                    source=f"jobspy:{site}",
                    company=company, company_name=company,
                    title=_val(r, "title").strip(),
                    location=_val(r, "location"),
                    url=_val(r, "job_url_direct") or _val(r, "job_url"),
                    job_id=_val(r, "id") or _val(r, "job_url"),
                    department=_val(r, "job_level"),
                    posted_at=_posted(r.get("date_posted") if hasattr(r, "get") else None),
                    description=_val(r, "description"),
                ))
                n += 1
            log.info("jobspy %-6s %-35r -> %d rows", site, q, n)
    return out


# ---------------------------------------------------------------- LinkedIn details
# One page load per job, spaced out, from one thread at a time. The first 429 means
# LinkedIn wants us to stop: the rest of the run skips LinkedIn descriptions rather than
# retrying or rotating anything. Jobs without a description still get title and level
# filtering, and get_job fetches the text later if Claude opens the job.
_LI_LOCK = threading.Lock()
_LI_STATE = {"last": 0.0, "blocked": False, "fetched": 0}
LI_MIN_GAP = 4.0


def linkedin_description(job_id: str) -> str:
    jid = str(job_id).removeprefix("li-")
    with _LI_LOCK:
        if _LI_STATE["blocked"] or not available():
            return ""
        wait = LI_MIN_GAP + random.uniform(0, 2) - (time.monotonic() - _LI_STATE["last"])
        if wait > 0:
            time.sleep(wait)
        try:
            from jobspy.linkedin import LinkedIn
            from jobspy.linkedin.constant import headers
            from jobspy.model import ScraperInput, Site
            from jobspy.util import RequestsRotating, create_session
        except ImportError:  # JobSpy older than 1.5: no detail fetcher to reuse
            _LI_STATE["blocked"] = True
            return ""
        si = ScraperInput(site_name=[Site.LINKEDIN], fetch_description=True)
        li = LinkedIn()
        li.scraper_input = si
        li.session = create_session(RequestsRotating(si.proxies, clear_cookies=True), si, headers)
        details = li._fetch_details(jid)
        _LI_STATE["last"] = time.monotonic()
        if any("429" in w for w in li.warnings):
            _LI_STATE["blocked"] = True
            log.warning("linkedin: rate limited after %d descriptions; skipping the rest this run",
                        _LI_STATE["fetched"])
            return ""
        _LI_STATE["fetched"] += 1
        return str(details.get("description") or "")


def reset_linkedin_state() -> None:
    _LI_STATE.update(last=0.0, blocked=False, fetched=0)
