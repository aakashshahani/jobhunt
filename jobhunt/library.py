"""The resume CONTENT LIBRARY as data.

The master prompt (Aakash_Master_Resume_Prompt.txt) holds every bullet Aakash is
allowed to put on a resume, grouped by role or project, each under an [Angle]
tag. This module parses that section into Bullet objects with stable ids
("premium.automation-impact", "scholarlens.testing-security") so tools can pick
bullets by id instead of copying text around, and records the numbers each
bullet states so a rewrite can be checked against them (see guard.py).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

LIBRARY_START = "CONTENT LIBRARY"
LIBRARY_END = "FROZEN LaTeX SKELETON"

# section header -> short id used in bullet ids
_SECTION_IDS = {
    "bellini": "cssai", "cssai": "cssai",
    "premium toys": "premium",
    "university of south florida": "usf",
}


@dataclass
class Section:
    id: str
    kind: str                  # "experience" | "project"
    header: str                # the raw header line
    name: str                  # employer or project name
    meta: list[str] = field(default_factory=list)  # remaining header fields
    notes: list[str] = field(default_factory=list)  # parenthesised notes under the header


@dataclass
class Bullet:
    id: str
    section: str               # Section.id
    angle: str                 # text inside [ ], without the trailing remarks
    remark: str                # anything after the ], e.g. "(corporate-leaning default)"
    tex: str                   # the bullet exactly as written (LaTeX)
    retired: bool = False

    @property
    def text(self) -> str:
        return tex_to_text(self.tex)

    @property
    def numbers(self) -> set[str]:
        return numbers_in(self.tex)


def slug(s: str) -> str:
    s = re.sub(r"\(.*?\)", "", s)
    s = re.sub(r"--.*$", "", s)
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s[:48].rstrip("-") or "bullet"


_TEX_SUBS = [
    (r"\\textbf\{([^{}]*)\}", r"\1"), (r"\\emph\{([^{}]*)\}", r"\1"),
    (r"\$\\sim\$", "~"), (r"\$\\times\$", "x"), (r"\$\\kappa\$", "kappa"),
    (r"\$\\uparrow\$", "up"), (r"\$<\$", "<"), (r"\{,\}", ","),
    (r"\\%", "%"), (r"\\\$", "$"), (r"\\&", "&"), (r"--", "-"),
]


def tex_to_text(tex: str) -> str:
    out = tex
    for _ in range(2):  # nested \textbf{\textbf{..}} is rare but cheap to handle
        for pat, rep in _TEX_SUBS:
            out = re.sub(pat, rep, out)
    return re.sub(r"\s+", " ", out).strip()


_NUM = re.compile(r"(?<![A-Za-z])[+-]?\d+(?:[.,]\d+)*")


def numbers_in(tex: str) -> set[str]:
    """Every number a bullet states, normalised: "1{,}030" -> "1030", "+0.160" -> "0.16"."""
    plain = tex_to_text(tex)
    # model and hardware names carry version numbers that are not claims
    plain = re.sub(r"(?i)\b(?:gpt|claude|gemini|sonnet|opus|haiku|llama|mistral|esm)[- ]?\d[\w.]*", " ", plain)
    plain = re.sub(r"\bT4\b", " ", plain)
    found = set()
    for m in _NUM.finditer(plain):
        n = m.group(0).lstrip("+-").replace(",", "")
        if not n:
            continue
        if "." in n:
            n = n.rstrip("0").rstrip(".") or "0"
        found.add(n)
    return found


def _section_for(header: str) -> Section | None:
    name = header.split("|")[0].strip()
    meta = [p.strip() for p in header.split("|")[1:]]
    low = name.lower()
    for key, sid in _SECTION_IDS.items():
        if low.startswith(key):
            return Section(sid, "experience", header, name, meta)
    if "|" in header:
        return Section(slug(name), "project", header, name, meta)
    return None


def parse(text: str) -> tuple[list[Section], list[Bullet]]:
    """Parse the CONTENT LIBRARY section of the master prompt."""
    # the section headers sit alone on their lines; the words also appear in prose above
    ms = re.search(rf"(?m)^{LIBRARY_START}\s*$", text)
    me = re.search(rf"(?m)^{LIBRARY_END}\s*$", text)
    start, end = (ms.start() if ms else -1), (me.start() if me else -1)
    if start < 0 or end < 0 or end < start:
        raise ValueError("master prompt has no CONTENT LIBRARY / FROZEN LaTeX SKELETON markers")
    body = text[start:end].splitlines()

    sections: list[Section] = []
    bullets: list[Bullet] = []
    cur: Section | None = None
    angle, remark = "", ""
    seen: dict[str, int] = {}
    for raw in body:
        line = raw.strip()
        if not line or line.startswith("=") or line == "PROJECTS" or line.startswith(LIBRARY_START) \
                or line.startswith("(Select from"):
            continue
        if line.startswith("[") and "]" in line:
            angle = line[1:line.index("]")].strip()
            remark = line[line.index("]") + 1:].strip()
            continue
        if line.startswith("* "):
            if cur is None:
                continue
            bid = f"{cur.id}.{slug(angle)}"
            seen[bid] = seen.get(bid, 0) + 1
            if seen[bid] > 1:
                bid = f"{bid}-{seen[bid]}"
            tex = line[2:].strip()
            retired = any(k in angle.upper() for k in ("DO NOT USE", "NOT UNDER")) or tex.startswith("(retired)")
            bullets.append(Bullet(bid, cur.id, re.sub(r"\s*--.*$", "", angle).strip(), remark, tex, retired))
            continue
        if line.startswith("(") and cur is not None:
            cur.notes.append(line)
            continue
        sec = _section_for(line)
        if sec is not None:
            cur = sec
            sections.append(sec)
            angle, remark = "", ""
    return sections, bullets


@dataclass
class Library:
    sections: list[Section]
    bullets: list[Bullet]
    source: Path | None = None

    @classmethod
    def load(cls, path: str | Path) -> Library:
        p = Path(path)
        s, b = parse(p.read_text(encoding="utf-8"))
        return cls(s, b, p)

    def get(self, bid: str) -> Bullet:
        for b in self.bullets:
            if b.id == bid:
                return b
        raise KeyError(f"no bullet with id {bid!r}")

    def section(self, sid: str) -> Section:
        for s in self.sections:
            if s.id == sid:
                return s
        raise KeyError(f"no section with id {sid!r}")

    def search(self, query: str = "", section: str | None = None, include_retired: bool = False) -> list[Bullet]:
        words = [w for w in re.split(r"\W+", query.lower()) if w]
        out = []
        for b in self.bullets:
            if b.retired and not include_retired:
                continue
            if section and b.section != section:
                continue
            hay = f"{b.id} {b.angle} {b.remark} {b.text}".lower()
            if all(w in hay for w in words):
                out.append(b)
        return out
