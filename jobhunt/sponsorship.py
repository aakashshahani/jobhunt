"""H-1B sponsorship filter.

Loads a set of employer names that have sponsored H-1B (from USCIS H-1B
Employer Data Hub or DOL LCA disclosure data; see scripts/fetch_sponsorship.py)
and answers whether a company has a sponsorship history via normalized +
fuzzy matching.

If no data file is present, status() returns None (unknown) for everything and
the pipeline lets jobs through but flags them, so nothing silently disappears.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

from rapidfuzz import fuzz, process

log = logging.getLogger("jobhunt.sponsorship")

_SUFFIXES = {
    "inc", "inc.", "llc", "l.l.c", "ltd", "ltd.", "co", "co.", "corp", "corp.",
    "corporation", "incorporated", "company", "holdings", "group", "technologies",
    "technology", "labs", "lab", "software", "systems", "solutions", "usa", "us",
}


def normalize(name: str) -> str:
    n = (name or "").lower()
    n = re.sub(r"[^a-z0-9 ]+", " ", n)
    parts = [p for p in n.split() if p and p not in _SUFFIXES]
    return " ".join(parts).strip()


class Sponsorship:
    def __init__(self, data_path: str | Path | None,
                 supplement_path: str | Path | None = None, fuzzy_cutoff: int = 90):
        self.cutoff = fuzzy_cutoff
        self._names: set[str] = set()
        self._list: list[str] = []
        if data_path and Path(data_path).exists():
            self._load(Path(data_path), "H-1B dataset")
        else:
            log.warning("no sponsorship data at %s -> unknowns kept + flagged", data_path)
        if supplement_path and Path(supplement_path).exists():
            self._load(Path(supplement_path), "known-sponsor supplement")
        self._list = list(self._names)

    def _load(self, path: Path, label: str):
        n0 = len(self._names)
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.strip().startswith("#") or not line.strip():
                continue
            n = normalize(line)
            if n:
                self._names.add(n)
        log.info("loaded %d names from %s", len(self._names) - n0, label)

    @property
    def loaded(self) -> bool:
        return bool(self._list)

    def status(self, company_name: str) -> bool | None:
        """True = confirmed/likely sponsor (in H-1B data or supplement);
        None = not found (UNKNOWN, not proof of non-sponsorship)."""
        if not self.loaded:
            return None
        key = normalize(company_name)
        if not key:
            return None
        if key in self._names:
            return True
        # whole-word hit (e.g. "stripe" in "stripe payments", but NOT "clay" in
        # "claymore" / "ramp" in "trampoline")
        if len(key) >= 4:
            padded = f" {key} "
            if any(padded in f" {n} " for n in self._list):
                return True
        match = process.extractOne(key, self._list, scorer=fuzz.token_sort_ratio,
                                   score_cutoff=self.cutoff)
        return True if match else None


def enrich(jobs, sponsorship: Sponsorship, drop_unknown: bool = False):
    """Set job.sponsors_h1b (True = confirmed/likely, None = unknown).

    By default UNKNOWNS ARE KEPT + flagged (an absent company may still sponsor —
    e.g. newer AI startups not in older data). Pass drop_unknown=True only for a
    strict run that discards everything without a sponsorship record.
    """
    kept, dropped, details = [], 0, []
    cache: dict[str, bool | None] = {}
    for j in jobs:
        cn = j.company_name or j.company
        if cn not in cache:
            cache[cn] = sponsorship.status(cn)
        j.sponsors_h1b = cache[cn]
        if drop_unknown and sponsorship.loaded and j.sponsors_h1b is None:
            dropped += 1
            details.append((j, f"sponsorship: no H-1B record for '{cn}' (strict mode)"))
            continue
        kept.append(j)
    return kept, dropped, details
