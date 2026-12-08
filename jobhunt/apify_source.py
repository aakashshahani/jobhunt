"""Apify-backed sources (LinkedIn / Indeed / Google Jobs).

Activated only when APIFY_TOKEN is set. Actor output schemas vary between
marketplace actors, so field mapping is defensive (tries several key names).
Set the actor id you chose in config/companies.yaml.
"""
from __future__ import annotations

import logging
from datetime import UTC

from dateutil import parser as dtparser

from .models import Job

log = logging.getLogger("jobhunt.apify")

_TITLE_KEYS = ("title", "jobTitle", "position", "name")
_COMPANY_KEYS = ("companyName", "company", "company_name", "employer", "organization")
_LOC_KEYS = ("location", "jobLocation", "place", "formattedLocation")
_URL_KEYS = ("jobUrl", "url", "link", "applyUrl", "jobPostingUrl")
_DATE_KEYS = ("postedAt", "publishedAt", "postingDate", "datePosted", "postedDate",
              "listedAt", "date")
_ID_KEYS = ("id", "jobId", "jobPostingId", "trackingId")


def _first(d: dict, keys):
    for k in keys:
        v = d.get(k)
        if v:
            return v
    return ""


def _parse_date(v):
    if not v:
        return None
    try:
        dt = dtparser.parse(str(v))
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except Exception:  # noqa: BLE001
        return None


class ApifySource:
    def __init__(self, token: str):
        from apify_client import ApifyClient  # lazy import
        self.client = ApifyClient(token)

    def _run(self, actor: str, run_input: dict) -> list[dict]:
        log.info("apify run actor=%s input=%s", actor,
                 {k: (f"[{len(v)} items]" if isinstance(v, list) and len(v) > 8 else v)
                  for k, v in run_input.items()})
        run = self.client.actor(actor).call(run_input=run_input)
        items = list(self.client.dataset(run["defaultDatasetId"]).iterate_items())
        log.info("apify actor=%s returned %d items", actor, len(items))
        return items

    def fetch_linkedin(self, cfg: dict) -> list[Job]:
        actor = cfg.get("actor", "bebity/linkedin-jobs-scraper")
        rows = cfg.get("rows_per_query", 100)
        loc = cfg.get("location", "United States")
        jobs: list[Job] = []
        for q in cfg.get("queries", []):
            run_input = {
                "title": q, "location": loc, "rows": rows,
                # common alt keys various actors accept:
                "keyword": q, "searchQuery": q, "maxItems": rows,
            }
            try:
                items = self._run(actor, run_input)
            except Exception as e:  # noqa: BLE001
                log.warning("apify linkedin query %r failed: %s", q, e)
                continue
            for it in items:
                jobs.append(Job(
                    source="apify:linkedin",
                    company=_first(it, _COMPANY_KEYS) or "unknown",
                    company_name=_first(it, _COMPANY_KEYS) or "Unknown",
                    title=str(_first(it, _TITLE_KEYS)).strip(),
                    location=str(_first(it, _LOC_KEYS)),
                    url=str(_first(it, _URL_KEYS)),
                    job_id=str(_first(it, _ID_KEYS) or _first(it, _URL_KEYS)),
                    posted_at=_parse_date(_first(it, _DATE_KEYS)),
                ))
        return jobs
