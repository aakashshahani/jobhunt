"""Per-job resume tailoring.

Fetches the full JD, feeds it + your master prompt to Claude to fill the frozen
LaTeX skeleton, then compiles a one-page PDF with MiKTeX. Output lands in
output/<Company>/Aakash_Shahani_<Company>_Resume.pdf.

Needs ANTHROPIC_API_KEY. MiKTeX pdflatex is auto-detected.
"""
from __future__ import annotations

import html as htmllib
import logging
import os
import re
import subprocess
from pathlib import Path

import requests

from . import llm
from .models import Job

log = logging.getLogger("jobhunt.tailor")

DEFAULT_MASTER = Path(os.environ.get(
    "JOBHUNT_MASTER_PROMPT",
    str(Path.home() / "OneDrive" / "Desktop" / "Aakash_Master_Resume_Prompt.txt"),
))

_WRAP = """{master}

============================================================
AUTOMATION OVERRIDE
The JOB DESCRIPTION below is already filled in. Execute the system above
(analyze, select content, fill the FROZEN skeleton, apply the reviewer pass)
but DO NOT print the intermediate steps. Output ONLY the final, complete,
compilable LaTeX document in a single ```latex code block and nothing else.

JOB DESCRIPTION (company: {company}; role: {title}):
{jd}
"""


def _strip_html(html: str) -> str:
    # Greenhouse content is entity-escaped ("&lt;p&gt;") -> unescape BEFORE
    # stripping tags, or tag names leak into the text as words.
    text = htmllib.unescape(html or "")
    # block tags -> bullet so sentences/list items stay separable after stripping
    text = re.sub(r"(?i)<(?:li|br|p|div|h[1-6]|tr)\b[^>]*>", " • ", text)
    text = re.sub(r"<[^>]+>", " ", text)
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


def _pdflatex() -> str:
    cand = Path(os.environ.get("LOCALAPPDATA", "")) / \
        "Programs/MiKTeX/miktex/bin/x64/pdflatex.exe"
    return str(cand) if cand.exists() else "pdflatex"


def _slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", name) or "Company"


def tailor(job: Job, out_root: str | Path, master_prompt: Path = DEFAULT_MASTER) -> dict | None:
    if not llm.available():
        log.warning("ANTHROPIC_API_KEY not set -> tailoring skipped")
        return None
    if not master_prompt.exists():
        log.error("master prompt not found: %s", master_prompt)
        return None

    jd = fetch_jd_text(job)
    prompt = _WRAP.format(master=master_prompt.read_text(encoding="utf-8"),
                          company=job.company_name, title=job.title, jd=jd[:12000])
    raw = llm.complete(prompt, model=llm.GEN_MODEL, max_tokens=6000)
    m = re.search(r"```latex\s*(.*?)```", raw, re.DOTALL) or re.search(r"(\\documentclass.*?\\end\{document\})", raw, re.DOTALL)
    if not m:
        log.error("no LaTeX returned for %s", job.key())
        return None
    tex = m.group(1).strip()

    slug = _slug(job.company_name)
    d = Path(out_root) / f"{slug}_{job.job_id}"
    d.mkdir(parents=True, exist_ok=True)
    tex_path = d / f"Aakash_Shahani_{slug}_Resume.tex"
    tex_path.write_text(tex, encoding="utf-8")

    exe = _pdflatex()
    for _ in range(2):
        subprocess.run([exe, "-interaction=nonstopmode", tex_path.name],
                       cwd=d, capture_output=True)
    log_txt = (d / tex_path.with_suffix(".log").name).read_text(errors="ignore") \
        if (d / tex_path.with_suffix(".log").name).exists() else ""
    pages = 1
    mp = re.search(r"Output written on .*?\((\d+) pages?", log_txt)
    if mp:
        pages = int(mp.group(1))
    pdf = tex_path.with_suffix(".pdf")
    ok = pdf.exists()
    log.info("tailored %s -> %s (%s, %d page(s))", job.key(), pdf.name,
             "ok" if ok else "FAILED", pages)
    return {"tex": str(tex_path), "pdf": str(pdf) if ok else None, "pages": pages, "jd_chars": len(jd)}
