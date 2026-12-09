"""Human-readable 'morning briefing' — one Markdown file you skim with coffee:
what got kept, from which site, the job id, sponsorship, ATS match, who to reach
out to, and what got filtered out (and why).

Written to output/report.md by the pipeline (sourcing view) and refreshed by
`prepare` (adds ATS match + contacts + resume status).
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from .jdscan import MIN_JD_CHARS
from .models import ACTIVE
from .store import Store

_SITE = {"jobsdb": "JobsDB", "jobspy:seek": "JobsDB", "jobspy:linkedin": "LinkedIn", "jobspy:indeed": "Indeed",
         "greenhouse": "Greenhouse", "lever": "Lever", "ashby": "Ashby",
         "apify:linkedin": "LinkedIn", "apify:indeed": "Indeed"}


def _spons(v) -> str:
    return {"True": "✅ sponsors", "False": "❌ no record", "None": "❔ unknown",
            "": "❔ unknown", None: "❔ unknown"}.get(str(v), "❔ unknown")


def _age(posted: str) -> str:
    if not posted:
        return "?"
    try:
        dt = datetime.fromisoformat(posted)
        hrs = (datetime.now(UTC) - dt).total_seconds() / 3600
        return f"{int(hrs)}h ago" if hrs < 48 else f"{int(hrs/24)}d ago"
    except Exception:  # noqa: BLE001
        return posted[:10]


def generate(root: str | Path, run_summary: dict | None = None) -> str:
    root = Path(root)
    store = Store(root / "data" / "jobs.db")
    jobs = store.fetch(status=None, limit=None)              # newest/highest-fit first
    jobs = [j for j in jobs if j.status in ACTIVE]

    # keep the run summary across prepare's report refresh
    lr = root / "output" / "last_run.json"
    if run_summary is None and lr.exists():
        try:
            run_summary = json.loads(lr.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            run_summary = None
    elif run_summary is not None:
        lr.parent.mkdir(parents=True, exist_ok=True)
        lr.write_text(json.dumps(run_summary), encoding="utf-8")

    mani = {}
    mp = root / "output" / "manifest.json"
    if mp.exists():
        try:
            mani = {e["job"]: e for e in json.loads(mp.read_text(encoding="utf-8"))}
        except Exception:  # noqa: BLE001
            mani = {}

    now = datetime.now().strftime("%A %d %b %Y, %H:%M")
    L = ["# Job-Hunt Morning Briefing", f"_{now}_", ""]

    if run_summary:
        d = run_summary.get("drops", {})
        hk = run_summary.get("region") == "hk"
        L += [
            "## Run summary",
            f"- **Sourced:** {run_summary.get('raw','?')} raw postings",
            f"- **Kept for you:** {run_summary.get('kept','?')}"
            f"  (**{run_summary.get('new','?')} new** since last run)",
            f"- **Filtered out:** stale {d.get('stale',0)}, {'non-HK' if hk else 'non-US'} "
            f"{d.get('non_us',0)}, wrong level {d.get('level',0)}, wrong role {d.get('role',0)}, "
            + ("" if hk else f"non-sponsors {run_summary.get('dropped_non_sponsors',0)}, ")
            + f"JD red-flags {run_summary.get('dropped_jd_redflags',0)}"
            + (" (Chinese required / too many years)" if hk else ""),
        ]
        if run_summary.get("jd_unscanned"):
            L.append(f"- **{run_summary['jd_unscanned']} job description(s) could not be fetched**, so "
                     "they were not scanned for red flags: marked below, read them yourself")
        if run_summary.get("failed_sources"):
            L.append(f"- ⚠️ **{len(run_summary['failed_sources'])} source(s) failed** (network?) — "
                     "re-run later: " + ", ".join(u if not u.startswith("http")
                                                   else u.split('/')[-2] if u.endswith('jobs?content=false')
                                                   else u.split('/')[-1].split('?')[0]
                                                   for u in run_summary["failed_sources"]))
        if hk:
            L += ["- **Graduate programmes & deadlines:** see `output/hk_programmes.md`", ""]
        else:
            L += ["- **Sponsorship check:** "
                  + ("OFF (load H-1B data)" if not run_summary.get('sponsorship_loaded') else
                     "strict — only confirmed H-1B sponsors kept" if run_summary.get('strict')
                     else "H-1B data loaded — confirmed sponsors marked ✅, unknowns kept + flagged"),
                  ""]
    hk = bool(run_summary) and run_summary.get("region") == "hk"

    L += [f"## Your queue — {len(jobs)} job(s) to act on", ""]
    if not jobs:
        L.append("_Nothing fresh matched today. Re-run tomorrow (daily catches each day's drops)._")
    for i, j in enumerate(jobs, 1):
        e = mani.get(j.key(), {})
        gap = e.get("keyword_gap") or {}
        ats = f"{gap['coverage_pct']}% ({len(gap.get('matched',[]))}/{gap.get('jd_keyword_count',0)} kw)" \
            if gap else "—"
        miss = ", ".join(gap.get("missing", [])[:6]) if gap else ""
        contacts = e.get("contacts", [])
        who = "; ".join(
            f"{c.get('name','?')} ({c.get('title','')}{' · ALUMNI' if c.get('alumni') else ''})"
            for c in contacts[:3]) or "_run prepare (contacts: LinkedIn alumni search)_"
        L += [
            f"### {i}. {j.company_name} — {j.title}",
            f"- **Site:** {_SITE.get(j.source, j.source)}  |  **Job ID:** `{j.job_id}`  "
            f"|  **Posted:** {_age(str(e.get('posted_at','')) or (j.posted_at.isoformat() if j.posted_at else ''))}",
            f"- **Location:** {j.location or '—'}"
            + ("" if hk else f"  |  **Sponsorship:** {_spons(j.sponsors_h1b)}")
            + (f"  |  **Category:** {j.department}" if hk and j.department else "")
            + ("  |  ⭐ entry-level title" if j.entry_signal else "")
            + f"  |  **Fit:** {j.fit_score if j.fit_score is not None else '—'}",
            f"- **ATS match:** {ats}" + (f"  |  **add if you can:** {miss}" if miss else ""),
            f"- **Apply:** {j.url}",
            *(["- **JD:** not scanned (the description could not be fetched); check it for red flags"]
              if len(j.description or "") <= MIN_JD_CHARS else []),
            f"- **Reach out to:** {who}",
            "",
        ]

    out = root / "output" / "report.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(L), encoding="utf-8")
    return str(out)


_CAT = {"role": "Wrong role", "level": "Senior title", "non_us": "Wrong location", "location": "Wrong location",
        "jd": "JD red-flag (language required / too many years / sponsorship etc.)",
        "sponsorship": "No sponsorship record (strict mode)"}


def generate_filtered(root: str | Path, dropped: list, drop_counts: dict) -> str:
    """Audit file: every FRESH job that was dropped, grouped by reason, so you can
    verify the filters. (Stale drops are only counted — they're just old.)"""
    from collections import defaultdict
    root = Path(root)
    groups = defaultdict(list)
    for j, reason in dropped:
        key = reason.split(":")[0].split(" ")[0]
        cat = "jd" if key.startswith("jd") else key
        groups[cat].append((j, reason))

    now = datetime.now().strftime("%A %d %b %Y, %H:%M")
    L = ["# Filtered-Out Audit", f"_{now}_", "",
         f"**Stale** (older than the freshness window): "
         f"**{drop_counts.get('stale', 0)}** — not listed (just too old).",
         f"**Fresh but dropped:** {sum(len(v) for v in groups.values())} "
         f"(these are the decisions to verify)", ""]
    for cat, items in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        L.append(f"## {_CAT.get(cat, cat)} — {len(items)}")
        for j, reason in items[:150]:
            L.append(f"- **{j.title}** @ {j.company_name}  `[{j.source}]`  → {reason}")
        L.append("")
    out = root / "output" / "filtered_out.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(L), encoding="utf-8")
    return str(out)
