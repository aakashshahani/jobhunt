"""Direct public-JSON pullers for Greenhouse, Lever, and Ashby boards.

No scraping, no auth, no cost. Invalid tokens are skipped gracefully.
"""
from __future__ import annotations

import html as htmllib
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import requests
from dateutil import parser as dtparser

from ..models import Job

log = logging.getLogger("jobhunt.ats")

TIMEOUT = 25
HEADERS = {"User-Agent": "job-hunt-sourcer/0.1 (+personal use)"}


FAILED: list[str] = []  # boards that failed in the last fetch_all (shown in the report)


def _get(url: str, attempts: int = 3):
    # retry network errors / 429 / 5xx with backoff: a brief Wi-Fi drop must
    # not silently remove a whole source from the day's run
    for i in range(attempts):
        try:
            r = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
            if r.status_code == 200:
                return r.json()
            if r.status_code == 404:
                log.info("skip %s (HTTP 404)", url)
                return None
            err = f"HTTP {r.status_code}"
        except Exception as e:  # noqa: BLE001
            err = str(e)[:120]
        if i < attempts - 1:
            time.sleep(3 * (i + 1))
    log.warning("FAILED after %d tries: %s (%s)", attempts, url, err)
    FAILED.append(url)
    return None


# Lever/Ashby only expose the board token -> map to real display names (these
# also feed the H-1B lookup, so use the legal-ish name, not a nickname).
DISPLAY_NAMES = {
    "openai": "OpenAI", "perplexityai": "Perplexity AI", "anysphere": "Anysphere",
    "togethercomputer": "Together Computer", "baseten": "Baseten", "modal": "Modal Labs",
    "clay": "Clay Labs", "replit": "Replit", "vercel": "Vercel", "linear": "Linear",
    "ramp": "Ramp", "hebbia": "Hebbia", "palantir": "Palantir Technologies",
    "voleon": "The Voleon Group", "attentive": "Attentive Mobile", "ripple": "Ripple Labs",
}


def display_name(token: str) -> str:
    return DISPLAY_NAMES.get(token.lower(), token.title())


def _text(html: str) -> str:
    t = re.sub(r"(?i)<(?:li|br|p|div|h[1-6]|tr)\b[^>]*>", " • ", htmllib.unescape(html or ""))
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", htmllib.unescape(t)).strip()


def _iso(s) -> datetime | None:
    if not s:
        return None
    try:
        dt = dtparser.parse(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except Exception:  # noqa: BLE001
        return None


def fetch_greenhouse(token: str) -> list[Job]:
    data = _get(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=false")
    if not data or "jobs" not in data:
        return []
    out = []
    for j in data["jobs"]:
        out.append(Job(
            source="greenhouse",
            company=token,
            company_name=j.get("company_name") or display_name(token),
            title=j.get("title", "").strip(),
            location=(j.get("location") or {}).get("name", "") or "",
            url=j.get("absolute_url", ""),
            job_id=str(j.get("id", "")),
            posted_at=_iso(j.get("first_published") or j.get("updated_at")),
        ))
    return out


def fetch_lever(token: str) -> list[Job]:
    data = _get(f"https://api.lever.co/v0/postings/{token}?mode=json")
    if not isinstance(data, list):
        return []
    out = []
    for j in data:
        cats = j.get("categories") or {}
        created = j.get("createdAt")
        posted = (
            datetime.fromtimestamp(created / 1000, tz=UTC)
            if isinstance(created, (int, float)) else None
        )
        out.append(Job(
            source="lever",
            company=token,
            company_name=display_name(token),
            title=(j.get("text") or "").strip(),
            location=" | ".join(dict.fromkeys(filter(None, [cats.get("location", "")]
                                                         + list(cats.get("allLocations") or [])))),
            url=j.get("hostedUrl") or j.get("applyUrl", ""),
            job_id=str(j.get("id", "")),
            posted_at=posted,
            department=cats.get("team", "") or cats.get("department", ""),
            remote=(j.get("workplaceType") == "remote") or None,
            description=" ".join(filter(None, [
                j.get("descriptionPlain") or _text(j.get("description", "")),
                " ".join(_text(l.get("content", "")) for l in j.get("lists") or []),
                j.get("additionalPlain") or ""])),
        ))
    return out


def fetch_ashby(token: str) -> list[Job]:
    data = _get(f"https://api.ashbyhq.com/posting-api/job-board/{token}?includeCompensation=false")
    if not data or "jobs" not in data:
        return []
    out = []
    for j in data["jobs"]:
        if j.get("isListed") is False:
            continue
        out.append(Job(
            source="ashby",
            company=token,
            company_name=display_name(token),
            title=(j.get("title") or "").strip(),
            # secondary offices matter: e.g. Airwallex lists Hong Kong only as a secondary location
            location=" | ".join(filter(None, [j.get("location", "")] + [
                x.get("location", "") for x in j.get("secondaryLocations") or []])),
            url=j.get("jobUrl") or j.get("applyUrl", "")
                or f"https://jobs.ashbyhq.com/{token}",
            job_id=str(j.get("id", "")),
            posted_at=_iso(j.get("publishedAt")),
            department=j.get("department", "") or j.get("team", ""),
            remote=j.get("isRemote"),
            description=j.get("descriptionPlain") or _text(j.get("descriptionHtml", "")),
        ))
    return out


_FETCHERS = {"greenhouse": fetch_greenhouse, "lever": fetch_lever, "ashby": fetch_ashby}


def fetch_all(companies: dict, workers: int = 12) -> list[Job]:
    """companies: {'greenhouse': [tokens...], 'lever': [...], 'ashby': [...]}.
    Boards are fetched in parallel (I/O-bound; ~12 concurrent is polite)."""
    FAILED.clear()  # a board that failed yesterday is not failing today
    tasks = [(ats, fetch, token) for ats, fetch in _FETCHERS.items()
             for token in companies.get(ats, []) or []]

    def _one(t):
        ats, fetch, token = t
        # one malformed board ({"jobs": null}) must not abort every other board
        try:
            got = fetch(token)
        except Exception as e:  # noqa: BLE001
            log.warning("%s %s failed: %s", ats, token, e)
            FAILED.append(f"{ats}:{token} (error)")
            return []
        if got:
            log.info("%-11s %-22s %3d jobs", ats, token, len(got))
        return got

    jobs: list[Job] = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for got in ex.map(_one, tasks):  # map keeps config order -> stable output
            jobs.extend(got)
    return jobs
