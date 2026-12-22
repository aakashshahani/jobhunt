"""Fetch a job description the source did not ship with the listing.

Amazon, JobSpy (Indeed, SEEK), Lever and Ashby give the JD at source and it is stored
in the db; Greenhouse, LinkedIn and JobsDB need one request per job. A failed fetch
returns a one-line "<title> at <company>. <location>." stub: callers treat anything
shorter than jdscan.MIN_JD_CHARS as not fetched.
"""
from __future__ import annotations

import html as htmllib
import logging
import re

import requests

from .models import Job

log = logging.getLogger("jobhunt.jdfetch")


def _strip_html(html: str) -> str:
    # Greenhouse content is entity-escaped ("&lt;p&gt;") -> unescape BEFORE
    # stripping tags, or tag names leak into the text as words.
    text = htmllib.unescape(html or "")
    # block tags -> bullet so sentences/list items stay separable after stripping
    text = re.sub(r"(?i)<(?:li|br|p|div|h[1-6]|tr)\b[^<>]*>", " • ", text)
    # [^<>], not [^>]: 200,000 "<" in a row took 23 seconds
    text = re.sub(r"<[^<>]+>", " ", text)
    text = htmllib.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def fetch_jd_text(job: Job) -> str:
    # Amazon / JobSpy / Lever / Ashby give the JD at source (and it's persisted
    # in the db) -> no refetch; only Greenhouse needs a per-job call.
    if len(job.description or "") > 200:
        return job.description
    if job.source == "jobspy:linkedin":
        from .jobspy_source import linkedin_description
        return linkedin_description(job.job_id) or f"{job.title} at {job.company_name}. {job.location}."
    if job.source == "jobsdb":
        from .jobsdb import fetch_jd
        return fetch_jd(job.job_id) or f"{job.title} at {job.company_name}. {job.location}."
    try:
        if job.source == "greenhouse":
            r = requests.get(
                f"https://boards-api.greenhouse.io/v1/boards/{job.company}/jobs/{job.job_id}",
                timeout=25)
            return _strip_html(r.json().get("content", ""))
        if job.source == "lever":
            r = requests.get(
                f"https://api.lever.co/v0/postings/{job.company}/{job.job_id}?mode=json",
                timeout=25)
            d = r.json()
            return _strip_html(d.get("descriptionPlain") or d.get("description", ""))
        if job.source == "ashby":
            r = requests.get(
                f"https://api.ashbyhq.com/posting-api/job-board/{job.company}?includeCompensation=false",
                timeout=25)
            for j in r.json().get("jobs", []):
                if str(j.get("id")) == job.job_id:
                    return _strip_html(j.get("descriptionPlain") or j.get("descriptionHtml", ""))
    except Exception as e:  # noqa: BLE001
        log.warning("JD fetch failed for %s: %s", job.key(), e)
    return f"{job.title} at {job.company_name}. {job.location}."
