"""Contact discovery for referral outreach — recruiters + engineers at a company,
ALUMNI RANKED FIRST (shared-school messages get far higher reply rates).

Pluggable providers, each activated by its own API key (all optional):
  - Apollo   (APOLLO_API_KEY)   : people search by company + titles
  - Hunter   (HUNTER_API_KEY)   : email discovery by company domain
  - Apify    (APIFY_TOKEN)      : LinkedIn people actor (set actor id in config)

Returns [] when no provider is configured, so the pipeline degrades gracefully.
"""
from __future__ import annotations

import json
import logging
import os

import requests

log = logging.getLogger("jobhunt.contacts")

TITLES = ["recruiter", "technical recruiter", "university recruiter", "talent",
          "software engineer", "engineering manager"]
# title relevance for ranking (higher = better referral path)
_RANK = {"software engineer": 3, "engineer": 3, "engineering manager": 2,
         "university recruiter": 2, "recruiter": 1, "talent": 1}
TIMEOUT = 25
DEFAULT_SCHOOL = os.environ.get("JOBHUNT_SCHOOL", "University of South Florida")


def _title_rank(title: str) -> int:
    t = (title or "").lower()
    return max((v for k, v in _RANK.items() if k in t), default=0)


def _apollo(company: str, limit: int, school: str) -> list[dict]:
    key = os.environ.get("APOLLO_API_KEY", "").strip()
    if not key:
        return []
    try:
        r = requests.post(
            "https://api.apollo.io/api/v1/mixed_people/search",
            headers={"Content-Type": "application/json", "X-Api-Key": key},
            json={"q_organization_name": company, "person_titles": TITLES,
                  "page": 1, "per_page": limit * 2},
            timeout=TIMEOUT,
        )
        people = r.json().get("people", []) if r.status_code == 200 else []
        out = []
        for p in people:
            blob = json.dumps(p).lower()
            out.append({
                "name": p.get("name", ""), "title": p.get("title", ""),
                "email": p.get("email", "") or "",
                "linkedin": p.get("linkedin_url", ""),
                "alumni": school.lower() in blob, "source": "apollo",
            })
        return out
    except Exception as e:  # noqa: BLE001
        log.warning("apollo failed for %s: %s", company, e)
        return []


def _hunter(domain: str, limit: int) -> list[dict]:
    key = os.environ.get("HUNTER_API_KEY", "").strip()
    if not key or not domain:
        return []
    try:
        r = requests.get("https://api.hunter.io/v2/domain-search",
                         params={"domain": domain, "api_key": key, "limit": limit,
                                 "department": "engineering,hr"},
                         timeout=TIMEOUT)
        emails = r.json().get("data", {}).get("emails", []) if r.status_code == 200 else []
        return [{
            "name": f"{e.get('first_name','')} {e.get('last_name','')}".strip(),
            "title": e.get("position", ""), "email": e.get("value", ""),
            "linkedin": e.get("linkedin", ""), "alumni": False, "source": "hunter",
        } for e in emails]
    except Exception as e:  # noqa: BLE001
        log.warning("hunter failed for %s: %s", domain, e)
        return []


def find_contacts(company: str, domain: str | None = None, limit: int = 5,
                  school: str = DEFAULT_SCHOOL) -> list[dict]:
    contacts = _apollo(company, limit, school) + _hunter(domain or "", limit)
    # de-dupe by (name, email)
    seen, uniq = set(), []
    for c in contacts:
        k = (c["name"].lower(), c["email"].lower())
        if k in seen:
            continue
        seen.add(k)
        uniq.append(c)
    # rank: alumni first, then engineer/recruiter relevance, then has-email
    uniq.sort(key=lambda c: (c.get("alumni", False), _title_rank(c["title"]),
                             bool(c["email"])), reverse=True)
    if not uniq:
        log.info("no contacts (no provider key or no results) for %s", company)
    return uniq[:limit]
