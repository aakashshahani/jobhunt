"""SQLite store + CSV export. Dedupes by job key; preserves status across runs."""
from __future__ import annotations

import csv
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from .models import APPLIED, RESPONDED, Job

_COLS = [
    "key", "source", "company", "company_name", "title", "location", "url",
    "job_id", "posted_at", "remote", "department", "sponsors_h1b", "entry_signal",
    "fit_score", "resume_variant", "status", "notes", "first_seen",
]
# stored in the db but kept out of CSV / Google Sheet exports (too long)
_EXTRA = ["description", "prescore"]
_ALL = _COLS + _EXTRA


def _utc_key(j: Job) -> float:
    return j.posted_at.timestamp() if j.posted_at else 0.0


def _storable(s: str) -> str:
    """Without half characters: SQLite can't hold one, and a single posting would stop the run."""
    return s.encode("utf-8", "replace").decode()


def _plain(cell):
    """Employers write these cells. Excel runs one that starts like a formula, so it gets a
    leading apostrophe, which makes it text."""
    return "'" + cell if isinstance(cell, str) and cell.startswith(("=", "+", "-", "@", "\t", "\r")) else cell


def rank_key(j: Job):
    """Queue order: best fit first (unscored after scored), then explicit
    new-grad titles, then confirmed H-1B sponsors, then newest."""
    best = j.fit_score if j.fit_score is not None else j.prescore
    return (-(best if best is not None else -1),
            not j.entry_signal, j.sponsors_h1b is not True, -_utc_key(j))


class Store:
    def __init__(self, db_path: str | Path):
        self.path = Path(db_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path)
        self.db.execute(
            f"CREATE TABLE IF NOT EXISTS jobs ({', '.join(c + ' TEXT' for c in _COLS)}, "
            f"PRIMARY KEY (key))"
        )
        have = {r[1] for r in self.db.execute("PRAGMA table_info(jobs)")}
        for c in _EXTRA:  # migrate older dbs
            if c not in have:
                self.db.execute(f"ALTER TABLE jobs ADD COLUMN {c} TEXT")
        self.db.commit()

    def upsert(self, jobs: list[Job]) -> int:
        """Insert new jobs (status='new'); update enrichment on existing without
        clobbering their status/notes. Returns count of newly-added jobs."""
        now = datetime.now(UTC).isoformat()
        new = 0
        for j in jobs:
            row = j.to_row()
            row["key"] = j.key()
            exists = self.db.execute("SELECT 1 FROM jobs WHERE key=?", (j.key(),)).fetchone()
            if exists:
                self.db.execute(
                    # fit_score / resume_variant come from Claude (record_fit) or the paid
                    # scorer; a re-run must not wipe them, so only overwrite when set
                    "UPDATE jobs SET sponsors_h1b=?, entry_signal=?, prescore=?, "
                    "fit_score=CASE WHEN ?<>'None' THEN ? ELSE fit_score END, "
                    "resume_variant=CASE WHEN ?<>'' THEN ? ELSE resume_variant END, "
                    "description=CASE WHEN ?<>'' THEN ? ELSE description END WHERE key=?",
                    (str(row["sponsors_h1b"]), str(row["entry_signal"]), str(row.get("prescore")),
                     str(row["fit_score"]), str(row["fit_score"]),
                     row["resume_variant"], row["resume_variant"],
                     _storable(j.description or ""), _storable(j.description or ""), j.key()),
                )
            else:
                row["first_seen"] = now
                vals = [_storable(str(row.get(c, ""))) for c in _ALL]
                self.db.execute(
                    f"INSERT INTO jobs ({', '.join(_ALL)}) "
                    f"VALUES ({', '.join('?' for _ in _ALL)})", vals,
                )
                new += 1
        self.db.commit()
        return new

    def _row_to_job(self, d: dict) -> Job:
        from dateutil import parser as dtp
        def _b(x):
            return None if x in ("", "None") else (x == "True")
        def _i(x):
            try:
                return int(x)
            except (TypeError, ValueError):
                return None
        pa = None
        if d.get("posted_at"):
            try:
                pa = dtp.parse(d["posted_at"])
            except Exception:  # noqa: BLE001
                pa = None
        return Job(
            source=d["source"], company=d["company"], company_name=d["company_name"],
            title=d["title"], location=d["location"], url=d["url"], job_id=d["job_id"],
            posted_at=pa, remote=_b(d.get("remote", "")), department=d.get("department", ""),
            sponsors_h1b=_b(d.get("sponsors_h1b", "")),
            entry_signal=(d.get("entry_signal") == "True"), fit_score=_i(d.get("fit_score")),
            resume_variant=d.get("resume_variant", ""), status=d.get("status", "new"),
            notes=d.get("notes", ""), description=d.get("description") or "",
            prescore=_i(d.get("prescore")),
        )

    def fetch(self, status: str | None = "new", limit: int | None = None,
              min_score: int = 0) -> list[Job]:
        q = "SELECT " + ", ".join(_ALL) + " FROM jobs"
        conds, params = [], []
        if status:
            conds.append("status=?"); params.append(status)
        if conds:
            q += " WHERE " + " AND ".join(conds)
        rows = self.db.execute(q, params).fetchall()
        jobs = [self._row_to_job(dict(zip(_ALL, r))) for r in rows]
        jobs = [j for j in jobs if (j.fit_score or 0) >= min_score]
        # rank in Python: posted_at strings mix UTC offsets, so SQL text sort lies
        jobs.sort(key=rank_key)
        return jobs[:limit] if limit else jobs

    def get(self, key: str) -> Job | None:
        """One job by its key (the primary key, so this is an index lookup)."""
        row = self.db.execute(f"SELECT {', '.join(_ALL)} FROM jobs WHERE key=?", (key,)).fetchone()
        return self._row_to_job(dict(zip(_ALL, row))) if row else None

    def set_status(self, key: str, status: str) -> int:
        """Returns the number of rows changed: 0 means no job has that key."""
        n = self.db.execute("UPDATE jobs SET status=? WHERE key=?", (status, key)).rowcount
        self.db.commit()
        return n

    def purge(self, fcfg: dict) -> int:
        """Delete still-untouched ('new') rows that are now stale or no longer
        match the role filter (e.g. old false-positives). Never touches jobs
        you've acted on (shortlisted/applied/etc.)."""
        from . import filters
        dead = []
        for j in self.fetch(status="new", limit=None):
            # anything you or Claude touched stays: a status change, a fit score, a note
            if j.fit_score is not None or (j.notes or "").strip():
                continue
            # a job with no posting date can't be judged stale; keep it
            stale = j.posted_at is not None and not filters.is_fresh(j, fcfg.get("max_age_days", 2))
            if stale or not filters.title_ok_role(j.title, fcfg):
                dead.append(j.key())
        for k in dead:
            self.db.execute("DELETE FROM jobs WHERE key=?", (k,))
        self.db.commit()
        return len(dead)

    def stats(self) -> dict:
        from collections import Counter
        rows = self.db.execute("SELECT status, resume_variant FROM jobs").fetchall()
        by_status = Counter((r[0] or "new") for r in rows)
        # response funnel: everything past 'applied' counts as applied; a rejection is not a response
        applied = sum(by_status.get(s, 0) for s in APPLIED)
        responded = sum(by_status.get(s, 0) for s in RESPONDED)
        by_variant = Counter((r[1] or "-") for r in rows if r[1])
        return {
            "total": len(rows), "by_status": dict(by_status),
            "applied_or_reached": applied, "responses": responded,
            "response_rate_pct": round(100 * responded / applied) if applied else 0,
            "by_variant": dict(by_variant),
        }

    def all_rows(self) -> list[list]:
        return self.db.execute(
            "SELECT " + ", ".join(_COLS) + " FROM jobs ORDER BY posted_at DESC"
        ).fetchall()

    def export_csv(self, path: str | Path, only_status: str | None = None):
        q = "SELECT " + ", ".join(_COLS) + " FROM jobs"
        params: tuple = ()
        if only_status:
            q += " WHERE status=?"
            params = (only_status,)
        q += " ORDER BY posted_at DESC"
        rows = self.db.execute(q, params).fetchall()
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        # write a temp file and swap it in: a file locked by Excel fails the swap, not halfway
        tmp = path.with_name(path.name + ".tmp")
        with open(tmp, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(_COLS)
            w.writerows([_plain(c) for c in row] for row in rows)
        try:
            os.replace(tmp, path)
        except OSError:
            tmp.unlink(missing_ok=True)
            raise
        return len(rows)
