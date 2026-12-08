"""FREE job sourcing via JobSpy (Indeed / Google / ZipRecruiter / LinkedIn).

No API key, no Apify. Indeed + Google are reliable; LinkedIn via any free
scraper is flaky (rate-limited) so it's off by default. Activates when
`python-jobspy` is installed and config enables it.

Has a built-in `hours_old` filter, so it only pulls fresh postings.
"""
from __future__ import annotations

import logging
from datetime import UTC

from dateutil import parser as dtparser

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
    # fetch full descriptions so the JD red-flag scan works on JobSpy jobs too.
    # (Indeed gives them free; LinkedIn needs an extra fetch per job -> slower.)
    li_desc = cfg.get("linkedin_fetch_description", True)
    out: list[Job] = []
    # per-site so one blocked site (e.g. LinkedIn rate-limit) doesn't kill the rest
    for q in cfg.get("queries", []):
        for site in sites:
            try:
                df = scrape_jobs(site_name=[site], search_term=q, location=location,
                                 results_wanted=wanted, hours_old=hours_old,
                                 country_indeed=country, linkedin_fetch_description=li_desc)
            except Exception as e:  # noqa: BLE001
                log.warning("jobspy %s / %r failed: %s", site, q, e)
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
                    posted_at=_posted(r.get("date_posted") if hasattr(r, "get") else None),
                    description=_val(r, "description"),
                ))
                n += 1
            log.info("jobspy %-6s %-35r -> %d rows", site, q, n)
    return out
