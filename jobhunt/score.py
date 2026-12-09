"""Free pre-ranking: a rough 0-100 fit score with no language model, so the queue
arrives in a sensible order. Claude's record_fit (through the MCP server) overrides it.
"""
from __future__ import annotations

import re
from pathlib import Path

from .models import Job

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
