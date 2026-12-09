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


def _plain(tex: str) -> str:
    """Bullet text with model names removed and number words turned into digits."""
    plain = tex_to_text(tex)
    # model and hardware names carry version numbers that are not claims; only the version
    # shape is stripped, so "Claude 20k prompts" still states 20000
    plain = re.sub(r"(?i)\b(?:gpt|claude|gemini|sonnet|opus|haiku|llama|mistral|esm)[- ]?"
                   r"\d+(?:\.\d+)*(?:o|-?mini|-?turbo|-?pro|-?flash)?\b"
                   r"(?![ \t]{0,2}(?:k|m|b|mn|thousand|million|billion)\b)", " ", plain)
    plain = re.sub(r"\bT4\b", " ", plain)
    # "x50" is 50x; x86/x64 are architectures
    plain = re.sub(r"(?<![A-Za-z0-9])[xX](?=\d)(?!86\b|64\b)", " ", plain)
    # multipliers written as words are numbers too ("doubled" is a 2x claim)
    for word, n in _MULTIPLIERS.items():
        plain = re.sub(rf"(?i)\b{word}\b", f" {n}x ", plain)
    for word, n in _NUMBER_WORDS.items():
        plain = re.sub(rf"(?i)\b{word}\b", f" {n} ", plain)
    return plain


def numbers_in(tex: str) -> set[str]:
    """Every number a bullet states, normalised: "1{,}030" -> "1030", "+0.160" -> "0.16"."""
    plain = _plain(tex)
    found = set()
    for m in _NUM_UNIT.finditer(plain):
        n = m.group("n").lstrip("+-").replace(",", "")
        if not n:
            continue
        if n.startswith("."):
            n = "0" + n
        value = float(n) * _MAGNITUDE.get((m.group("mag") or "").lower(), 1)
        # a magnitude makes it a different number: "15k" is 15000, never 15
        # decimals keep the precision they are written with: "0.80" claims more than "0.8",
        # and the guard must be able to tell 0.80 apart from a source of 0.788
        found.add(_canon(value) if m.group("mag") else n)
    return found


def _canon_str(n: str) -> str:
    if "." in n:
        n = n.rstrip("0").rstrip(".") or "0"
    return n


def _canon(v: float) -> str:
    return str(int(v)) if v == int(v) else _canon_str(f"{v:.6f}")


_MAGNITUDE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "mn": 1e6, "b": 1e9, "billion": 1e9}
_NUM_UNIT = re.compile(r"(?<![\w.])(?P<n>[+-]?(?:\d+(?:[.,]\d+)*|\.\d+))"
                       r"(?:[ \t]{0,2}(?P<mag>k|K|M|B|mn|thousand|million|billion)(?![A-Za-z]))?")
_MULTIPLIERS = {"doubled": 2, "doubles": 2, "twice": 2, "tripled": 3, "triples": 3, "quadrupled": 4,
                "halved": 2, "tenfold": 10}
_NUMBER_WORDS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve".split())}
_NUMBER_WORDS.update({w: 13 + i for i, w in enumerate(
    "thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())})
_NUMBER_WORDS.update({"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
                      "eighty": 80, "ninety": 90, "hundred": 100, "dozen": 12})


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
            # "CONFIRM ROLE" marks a bullet whose authorship Aakash has not confirmed yet: unusable
            retired = any(k in angle.upper() for k in ("DO NOT USE", "NOT UNDER", "CONFIRM ROLE")) or tex.startswith("(retired)")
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


# quantity claims with no digit: "millions of", "dozens", "half", "sevenfold"
_QUANTITY = re.compile(
    r"(?i)(?P<num>\d[\d.,]*[ \t]{0,2})?\b(?P<w>millions?|billions?|thousands?|hundreds?|dozens?"
    r"|half|halves|quarters?|thirds?(?![- ]part)"
    r"|(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|hundred|thousand|many|multi)fold"
    r"|orders? of magnitude|[a-z]+-digit)\b")


def quantity_words_in(tex: str) -> set[str]:
    """Quantity words a bullet uses, singular: {"million", "half", "sevenfold"}.
    A word right after digits ("15 thousand") is a magnitude, read by numbers_in instead."""
    found = set()
    for m in _QUANTITY.finditer(_plain(tex)):
        if m.group("num"):
            continue
        w = m.group("w").lower()
        w = {"halves": "half", "orders of magnitude": "order of magnitude"}.get(w, w)
        found.add(w[:-1] if w.endswith("s") and not w.endswith("fold") else w)
    return found
