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


# ---------------------------------------------------------------- free pre-ranking
# A rough fit score with no language model, so the queue arrives in a sensible order
# before anyone (Claude included) has looked at it. Claude's record_fit overrides it.
_FAMILY = [  # first match wins: (title pattern, points)
    (r"\bforward deployed\b|\bai\b|\ba\.i\.|artificial intelligence|machine learning|\bml\b|\bllms?\b"
     r"|\bgenai\b|generative|\bagents?\b|\bagentic\b|\bnlp\b|deep learning|applied scien|research engineer", 45),
    (r"\bsolutions? (?:architect|engineer)\b|\bconsulting engineer\b|\bintegration engineer\b", 35),
    (r"\bsoftware\b|\bdeveloper\b|\bback[- ]?end\b|\bfull[- ]?stack\b|\bpython\b|\bplatform\b"
     r"|\bdata engineer\b|\bdevops\b|\bcloud\b", 30),
    (r"\bquant|\btrading\b|\bdata scien|\banalytics engineer\b", 25),
    (r"\bprogrammer\b|\bdata analyst\b|\bsystems? analyst\b|\btechnology\b|\bgraduate\b", 15),
    (r"\bsupport\b|\bqa\b|\btest\b|\bsales engineer\b|\btechnician\b", 0),
]
_OFF_FIELD = re.compile(r"\bcivil\b|\bstructural\b|\bgeotechnical\b|\bmechanical\b|\belectrical\b|\bchemical\b"
                        r"|\bchem lab\b|building services|\bsurveyor\b|\bm&e\b|\bbiomedical\b|\blaboratory\b",
                        re.IGNORECASE)


def prescore(job: Job, resume_text: str = "", entry: bool | None = None) -> int:
    """0-100: title family, keyword overlap with the resume, entry-level signal, and a
    penalty for stacks he doesn't use (Java/.NET with no Python) or other engineering fields."""
    from . import keywordgap
    title = job.title or ""
    pts = next((p for pat, p in _FAMILY if re.search(pat, title, re.IGNORECASE)), 10)
    if _OFF_FIELD.search(title):
        pts = 0
    jd = job.description or ""
    if resume_text and len(jd) > 200:
        gap = keywordgap.analyze(jd, resume_text)
        # a JD that names no technology says nothing about fit: no bonus
        if gap["jd_keyword_count"]:
            pts += round(0.3 * gap["coverage_pct"])
    if entry if entry is not None else job.entry_signal:
        pts += 15
    low = f"{title} {jd}".lower()
    # "java" as a word, so "javascript" does not count
    if re.search(r"\bjava\b|\.net\b|\bc#", low) and not re.search(r"\bpython\b", low):
        pts -= 20
    return max(0, min(100, pts))


def default_resume_text(region: str = "hk") -> str:
    """Plain text of the base resume the pre-ranker compares job descriptions against."""
    import os

    from .library import tex_to_text
    env = os.environ.get(f"JOBHUNT_RESUME_{region.upper()}")
    home = Path.home() / "OneDrive" / "Desktop"
    default = home / ("HK_Resumes/Aakash_Shahani_Resume_HK.tex" if region == "hk" else "US_Resume/Aakash_Shahani_Resume.tex")
    p = Path(env) if env else default
    return tex_to_text(p.read_text(encoding="utf-8")) if p.exists() else ""
