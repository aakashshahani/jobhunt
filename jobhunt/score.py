"""LLM fit-scoring: rate each job 0-100 vs the candidate profile and pick the
resume variant (SWE / ML / DATA). Batches jobs to keep cost down. Uses the cheap
scoring model. No-op if ANTHROPIC_API_KEY is missing.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from . import llm
from .models import Job

log = logging.getLogger("jobhunt.score")

BATCH = 25

_PROMPT = """You are screening jobs for this candidate. Score each job's FIT 0-100 \
for them (100 = perfect early-career match they should prioritize).

CANDIDATE PROFILE:
{profile}

Return ONLY a JSON array, one object per job, same order:
[{{"i": <index>, "score": <0-100>, "variant": "SWE"|"ML"|"DATA", "reason": "<=12 words"}}]

Scoring: reward SWE/ML/Data new-grad/entry roles with tech overlap; penalize senior \
(3+ yrs), clearance/citizen-only, and non-target roles. Pick the variant whose \
resume best fits.

JOBS:
{jobs}"""


def _parse(text: str):
    m = re.search(r"\[.*\]", text, re.DOTALL)
    if not m:
        return []
    try:
        return json.loads(m.group(0))
    except Exception:  # noqa: BLE001
        return []


def score_jobs(jobs: list[Job], profile_path: str | Path) -> int:
    if not llm.available():
        log.warning("ANTHROPIC_API_KEY not set -> scoring skipped")
        return 0
    if not jobs:
        return 0
    profile = Path(profile_path).read_text(encoding="utf-8")
    scored = 0
    for start in range(0, len(jobs), BATCH):
        batch = jobs[start:start + BATCH]
        listing = "\n".join(
            f'{k}. {j.title} @ {j.company_name} ({j.location or "n/a"})'
            for k, j in enumerate(batch)
        )
        try:
            out = llm.complete(
                _PROMPT.format(profile=profile, jobs=listing),
                model=llm.SCORING_MODEL, max_tokens=1500,
            )
            for row in _parse(out):
                i = row.get("i")
                if isinstance(i, int) and 0 <= i < len(batch):
                    batch[i].fit_score = int(row.get("score", 0))
                    batch[i].resume_variant = str(row.get("variant", ""))
                    batch[i].notes = str(row.get("reason", ""))[:120]
                    scored += 1
        except Exception as e:  # noqa: BLE001
            log.warning("scoring batch @%d failed: %s", start, e)
    log.info("scored %d/%d jobs", scored, len(jobs))
    return scored
