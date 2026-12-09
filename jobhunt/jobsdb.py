"""JobsDB Hong Kong (hk.jobsdb.com, SEEK platform) — free public JSON search API.

Two kinds of pulls, both newest-first and paginated until postings get older
than the freshness window:
  * whole classifications (default: Information & Communication Technology),
  * keyword searches across ALL classifications (catches bank / trading /
    consulting tech roles filed under e.g. "Banking & Financial Services").
Full JD text comes from the site's GraphQL `jobDetails` query (no login), and
is fetched later only for jobs that survive the title/level filters.
"""
from __future__ import annotations

import html as htmllib
import logging
import re
import time
from datetime import UTC, datetime, timedelta

import requests
from dateutil import parser as dtparser

from . import failures
from .models import Job

log = logging.getLogger("jobhunt.jobsdb")

SEARCH = "https://hk.jobsdb.com/api/jobsearch/v5/search"
GRAPHQL = "https://hk.jobsdb.com/graphql"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/126 Safari/537.36"}
ICT = "6281"  # Information & Communication Technology

_JD_QUERY = (
    "query jobDetails($jobId: ID!, $jobDetailsViewedCorrelationId: String!, "
    "$sessionId: String!) { jobDetails(id: $jobId, tracking: "
    "{channel: \"WEB\", jobDetailsViewedCorrelationId: $jobDetailsViewedCorrelationId, "
    "sessionId: $sessionId}) { job { content(platform: WEB) } } }")


def _iso(s):
    try:
        dt = dtparser.parse(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except Exception:  # noqa: BLE001
        return None


def _to_job(it: dict) -> Job:
    cls = (it.get("classifications") or [{}])[0]
    sub = (cls.get("subclassification") or {}).get("description", "")
    company = (it.get("advertiser") or {}).get("description") or "Unknown"
    loc = "; ".join(l.get("label", "") for l in it.get("locations") or []) or "Hong Kong SAR"
    return Job(
        source="jobsdb",
        company=company.lower(),
        company_name=company,
        title=(it.get("title") or "").strip(),
        location=loc,
        url=f"https://hk.jobsdb.com/job/{it.get('id')}",
        job_id=str(it.get("id")),
        posted_at=_iso(it.get("listingDate")),
        department=sub,
        description="",  # full JD fetched later (jdfetch.fetch_jd_text) for survivors only
        remote=None,
    )


class Blocked(Exception):
    """The site answered with a bot challenge. Retrying would only add load, so stop."""


# set once a run hits the challenge; the remaining searches are skipped
BLOCKED: list[str] = []


def _challenged(r: requests.Response) -> bool:
    return r.status_code in (403, 503) and (
        r.headers.get("Cf-Mitigated") == "challenge" or "challenges.cloudflare.com" in r.text[:6000])


def _search(params: dict, cutoff: datetime, max_pages: int) -> list[dict]:
    out: list[dict] = []
    for page in range(1, max_pages + 1):
        q = {"siteKey": "HK-Main", "sourcesystem": "houston", "locale": "en-HK",
             "sortmode": "ListedDate", "pageSize": 100, "page": page, **params}
        data = None
        for attempt in range(3):
            try:
                r = requests.get(SEARCH, params=q, headers=HEADERS, timeout=30)
                if _challenged(r):
                    raise Blocked(f"HTTP {r.status_code} with a Cloudflare challenge")
                r.raise_for_status()
                data = r.json().get("data") or []
                break
            except Blocked:
                raise
            except Exception as e:  # noqa: BLE001
                if attempt == 2:
                    log.warning("jobsdb search %s page %d FAILED: %s", params, page, e)
                    failures.add(f"jobsdb/{params.get('keywords', params)} p{page}")
                time.sleep(3 * (attempt + 1))
        if data is None:
            break
        if not data:
            break
        out.extend(data)
        oldest = min((_iso(d.get("listingDate")) for d in data if d.get("listingDate")),
                     default=None)
        if oldest and oldest < cutoff:
            break  # newest-first: everything after this page is older
        time.sleep(0.5)
    return out


def fetch(cfg: dict, max_age_days: float = 2) -> list[Job]:
    cutoff = datetime.now(UTC) - timedelta(days=max_age_days + 1)
    max_pages = int(cfg.get("max_pages", 10))
    raw: dict[str, dict] = {}
    searches = [({"classification": str(c)}, max_pages) for c in cfg.get("classifications", [ICT])]
    searches += [({"keywords": kw}, max(2, max_pages // 3)) for kw in cfg.get("keywords", [])]
    BLOCKED.clear()
    for params, pages in searches:
        try:
            for it in _search(params, cutoff, pages):
                raw[str(it.get("id"))] = it
        except Blocked as e:
            # JobsDB put its whole site behind a browser challenge (Dec 2026). Getting past
            # that would mean defeating its bot protection, so the source stands down.
            BLOCKED.append(str(e))
            log.warning("jobsdb: %s; skipping the remaining %d searches this run",
                        e, len(searches) - searches.index((params, pages)) - 1)
            break
    jobs = [_to_job(it) for it in raw.values()]
    log.info("jobsdb: %d unique postings (%d classifications, %d keywords)",
             len(jobs), len(cfg.get("classifications", [ICT])), len(cfg.get("keywords", [])))
    return jobs


def fetch_jd(job_id: str) -> str:
    body = {"operationName": "jobDetails",
            "variables": {"jobId": str(job_id), "jobDetailsViewedCorrelationId": "jobhunt",
                          "sessionId": "jobhunt"},
            "query": _JD_QUERY}
    h = {**HEADERS, "Content-Type": "application/json",
         "seek-request-brand": "jobsdb", "seek-request-country": "HK"}
    try:
        r = requests.post(GRAPHQL, json=body, headers=h, timeout=30)
        if r.status_code != 200 or "errors" in r.text[:20]:
            log.warning("jobsdb JD fetch %s -> HTTP %s %s", job_id, r.status_code, r.text[:160])
        content = (((r.json().get("data") or {}).get("jobDetails") or {}).get("job") or {}).get("content", "")
    except Exception as e:  # noqa: BLE001
        log.info("jobsdb JD fetch failed for %s: %s", job_id, e)
        return ""
    text = re.sub(r"(?i)<(?:li|br|p|div|h[1-6]|tr)\b[^>]*>", " • ", htmllib.unescape(content or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", htmllib.unescape(text)).strip()
