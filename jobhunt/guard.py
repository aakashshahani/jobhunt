"""Claim guard: what an LLM may and may not write onto Aakash's resume.

A model tailoring a resume is allowed to choose library bullets and to reword
them for a job description. It is not allowed to add facts. Two checks enforce
that mechanically, so the guarantee does not depend on the model behaving:

1. Numbers. Every number in a rewrite must appear in the bullet(s) it rewrites.
   "Cut latency 28x" cannot become "Cut latency 30x", and "15,000 transactions"
   cannot grow a "99.9% uptime" it never had.
2. Phrases. Wording the master prompt bans (claims that failed fact checks or
   that read as inflated) is rejected wherever it appears.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .library import Bullet, numbers_in

# (pattern, why) — each one is a claim that was checked and found false or unsafe
BANNED: list[tuple[str, str]] = [
    (r"\bpublished (?:in|at|by)\b|\bpaper\b[^.]{0,40}\bpublished\b|\(published\)",
     "the paper is under review, not published"),
    (r"permanent resident", "state residency status exactly as the record does"),
    (r"\breplac\w* (?:a |an |the )?\d+[- ]person", "say 'eliminating manual entry for', never 'replacing N people'"),
    (r"human ceiling", "say 'approaching agreement between human annotators'"),
    (r"leakage-free", "the re-split is homology-reduced, not leakage-free"),
    (r"near-duplicate", "the leaked pairs are homologs, not near-duplicates"),
    (r"\b30\+?[- ]test", "the record for this role has no test suite"),
    (r"CSSAI", "the lab is not named on resumes"),
    (r"—", "no em dashes"),
]


@dataclass
class Verdict:
    ok: bool
    problems: list[str] = field(default_factory=list)

    def __bool__(self) -> bool:
        return self.ok


def _decimals(n: str) -> int:
    return len(n.split(".")[1]) if "." in n else 0


def supported(n: str, allowed: set[str]) -> bool:
    """A number is supported if a source states it, or states a more precise number that
    rounds to it: 0.788 supports 0.79, but nothing supports 0.80 or 20000 from 15000."""
    if n in allowed:
        return True
    places = _decimals(n)
    # rounding must keep at least one decimal and stay within 2%: 0.788 -> 0.79 is fine,
    # 0.79 -> 1 (which would let "1 million users" through) is not
    if places == 0:
        return False
    return any(_decimals(s) > places and round(float(s), places) == float(n)
               and abs(float(s) - float(n)) <= 0.02 * abs(float(s)) for s in allowed)


def check_numbers(rewrite: str, sources: list[Bullet]) -> list[str]:
    allowed: set[str] = set()
    for b in sources:
        allowed |= b.numbers
    extra = sorted((n for n in numbers_in(rewrite) if not supported(n, allowed)), key=lambda n: (len(n), n))
    return [f"number {n} is not in the source bullet(s) {', '.join(b.id for b in sources)}"
            for n in extra]


def check_phrases(text: str) -> list[str]:
    return [f"banned wording ({why}): {m.group(0)!r}"
            for pat, why in BANNED
            for m in [re.search(pat, text, re.IGNORECASE)] if m]


def check_rewrite(rewrite: str, sources: list[Bullet]) -> Verdict:
    problems = check_numbers(rewrite, sources) + check_phrases(rewrite)
    if any(b.retired for b in sources):
        problems.append("source bullet is retired: " + ", ".join(b.id for b in sources if b.retired))
    if len(rewrite) > 330:
        problems.append(f"too long ({len(rewrite)} chars): keep bullets to about 2 printed lines")
    return Verdict(not problems, problems)
