"""Personalized referral-email drafting (Claude). Writes draft text per contact;
in a chat session these can be pushed to Gmail as drafts via the Gmail tool.

Needs ANTHROPIC_API_KEY.
"""
from __future__ import annotations

import logging
from pathlib import Path

from . import llm
from .models import Job

log = logging.getLogger("jobhunt.outreach")

_PROMPT = """Write a short, genuine referral-request email from Aakash Shahani to a \
person at a company he's applying to. NOT mail-merge boilerplate.

CANDIDATE (sender):
{profile}

RECIPIENT: {contact_name} - {contact_title} at {company}
ROLE he's applying to: {title} ({url})

Rules:
- 90-140 words, warm and specific, no corporate filler ("I am excited to apply").
- Reference the company/role concretely and ONE relevant thing Aakash built.
- Ask politely if they'd be open to referring him or a quick chat.
- Mention work authorization only if it fits naturally; otherwise omit.
- Output exactly:
Subject: <subject>
<body>
"""


def draft(job: Job, contact: dict, profile_path: str | Path, out_dir: str | Path) -> dict | None:
    if not llm.available():
        log.warning("ANTHROPIC_API_KEY not set -> outreach skipped")
        return None
    profile = Path(profile_path).read_text(encoding="utf-8")
    text = llm.complete(
        _PROMPT.format(profile=profile[:2500], contact_name=contact.get("name") or "there",
                       contact_title=contact.get("title") or "the team",
                       company=job.company_name, title=job.title, url=job.url),
        model=llm.GEN_MODEL, max_tokens=500,
    ).strip()
    subject = ""
    body = text
    if text.lower().startswith("subject:"):
        first, _, rest = text.partition("\n")
        subject = first.split(":", 1)[1].strip()
        body = rest.strip()

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    safe = (contact.get("name") or "contact").replace(" ", "_")
    fp = out_dir / f"outreach_{safe}.txt"
    fp.write_text(
        f"To: {contact.get('name','')} <{contact.get('email','')}>\n"
        f"LinkedIn: {contact.get('linkedin','')}\n"
        f"Subject: {subject}\n\n{body}\n", encoding="utf-8")
    return {"to": contact.get("email", ""), "name": contact.get("name", ""),
            "subject": subject, "body": body, "file": str(fp)}
