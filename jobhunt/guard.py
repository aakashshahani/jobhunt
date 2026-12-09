"""Claim guard: what an LLM may and may not write onto Aakash's resume.

A model tailoring a resume is allowed to choose library bullets and to reword
them for a job description. It is not allowed to add facts. These checks catch
the common ways a rewording adds one; they compare words and numbers, not meaning:

1. Characters. Anything beyond printable ASCII must already be in a source.
2. Numbers. Every number in a rewrite must appear in the bullet(s) it rewrites
   ("Cut latency 28x" cannot become 30x); quantity words ("millions", "half")
   need a source that uses them too.
3. Phrases. Wording that failed a fact check is rejected (some rules only for one role).
4. Claim words. "led", "production", "customers"... only if a source says them.
5. Terms. Technologies and names must come from the sources or the skills block;
   one taken only from the skills block passes with a warning.
6. Retired sources and length.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .library import Bullet, numbers_in, quantity_words_in

# (pattern, why, sections) — each one is a claim that was checked and found false or unsafe.
# Patterns run on normalised text (lowercase, hyphens as spaces, number words as digits), so
# "five-person" and "leakage free" match too. sections=None applies everywhere; otherwise the
# rule is about one role and only applies to bullets from those sections.
BANNED: list[tuple[str, str, frozenset[str] | None]] = [
    (r"\bpublished (?:in|at|by)\b|\bpaper\b[^.]{0,40}\bpublished\b|\(published\)",
     "the paper is under review, not published", None),
    (r"permanent resident", "state residency status exactly as the record does", None),
    (r"\breplac\w* (?:a |an |the )?\d+ person", "say 'eliminating manual entry for', never 'replacing N people'", None),
    (r"\bhuman (?:level )?ceiling", "say 'approaching agreement between human annotators'", None),
    (r"\bleak(?:age)? ?free", "the re-split is homology-reduced, not leakage-free", frozenset({"usf"})),
    (r"\bnear ?duplicates?", "the leaked pairs are homologs, not near-duplicates", frozenset({"usf"})),
    (r"\b30\+? ?tests?\b", "the record for this role has no test suite", frozenset({"premium"})),
    (r"cssai", "the lab is not named on resumes", None),
    (r"—", "no em dashes", None),
]


@dataclass
class Verdict:
    ok: bool
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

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


def check_quantity_words(rewrite: str, sources: list[Bullet]) -> list[str]:
    """ "millions of", "dozens", "half", "sevenfold" state a quantity without a digit."""
    src: set[str] = set()
    for b in sources:
        src |= quantity_words_in(b.tex)
    return [f"'{w}' states a quantity the source bullet(s) do not"
            for w in sorted(quantity_words_in(rewrite) - src)]


def _normalise(text: str) -> str:
    from .library import _NUMBER_WORDS
    out = text.lower().replace("-", " ")
    for word, n in _NUMBER_WORDS.items():
        out = re.sub(rf"\b{word}\b", str(n), out)
    return out


def check_phrases(text: str, section: str | None = None, *, page: bool = False) -> list[str]:
    """Banned wording in text from `section` (None: unknown, so every rule runs).
    page=True runs only the global rules: a whole page mixes sections, and its bullets
    are checked one by one against the scoped rules."""
    norm = _normalise(text)
    return [f"banned wording ({why}): {m.group(0)!r}"
            for pat, why, where in BANNED
            if where is None or (not page and (section is None or section in where))
            for m in [re.search(pat, norm)] if m]


# Words that raise a claim: a rewording may only use them if a source already does.
# "Built X" must not become "Led a team that built X" or "shipped X to production users".
# Patterns run on _words() text: lowercase, hyphens as spaces, so any word form or spelling matches.
ESCALATIONS = [
    r"led", r"lead\w*", r"manag\w*", r"mentor\w*", r"supervis\w*", r"owned", r"owner\w*",
    r"(?:co )?founded", r"launch\w*", r"prod", r"production\w*", r"customer\w*", r"clients", r"users",
    r"user facing", r"revenue", r"profit\w*", r"patent\w*", r"award\w*", r"promoted", r"head of", r"headed",
    r"spearhead\w*", r"oversaw", r"oversee\w*", r"single handedly", r"team of", r"company wide",
    r"enterprise", r"cross functional", r"end to end", r"exceed\w*", r"surpass\w*", r"outperform\w*",
    r"published", r"peer reviewed", r"state of the art", r"first",
]
# names: "PyTorch", "AWS", "S3", and any capitalized word that is not the first word of the
# bullet ("Google", "Vertex"); the first word is a verb like "Built"
_NAME = re.compile(r"(?<![\w.])(?:[A-Z][A-Za-z0-9]*[A-Z0-9][A-Za-z0-9+#.]*|[A-Z][a-z]+[A-Z]\w*|[A-Z]{2,}[a-z]*)"
                   r"|(?<=[\s(/,;:])[A-Z][a-z][\w+#-]*")


def _words(text: str) -> str:
    # a "." ends a word unless a letter or digit follows ("customers." vs "0.79", "node.js")
    return " " + re.sub(r"[^a-z0-9+#.]+|\.(?![a-z0-9])", " ", text.lower()) + " "


def check_escalation(rewrite: str, sources: list[Bullet]) -> list[str]:
    src = _words(" ".join(b.text for b in sources))
    new = _words(rewrite)
    problems = []
    for pat in ESCALATIONS:
        word = re.compile(rf"(?<= )(?:{pat})(?= )")
        m = word.search(new)
        if m and not word.search(src):
            problems.append(f"'{m.group(0)}' raises the claim and is not in the source bullet(s)")
    return problems


def check_terms(rewrite: str, sources: list[Bullet], allowed_text: str = "") -> list[str]:
    """Technologies and names in a rewording must come from its sources or the skills block:
    swapping "Postgres" for "Kubernetes" adds a claim even though no number changed."""
    from . import keywordgap
    ref = " ".join(b.text for b in sources) + " " + allowed_text
    problems = []
    for canon, pat in keywordgap.VOCAB.items():
        if keywordgap._present(pat, rewrite) and not keywordgap._present(pat, ref):
            problems.append(f"'{canon}' is not in the source bullet(s) or the skills block")
    ref_low = ref.lower()

    def in_ref(name: str) -> bool:
        return re.search(rf"(?<![a-z0-9]){re.escape(name.lower())}(?![a-z0-9])", ref_low) is not None
    for m in _NAME.finditer(rewrite):
        name = m.group(0).rstrip(".")
        if not in_ref(name) and not any(name.lower() in p.lower() for p in problems):
            problems.append(f"'{name}' is not in the source bullet(s) or the skills block")
    # the first word is normally a verb ("Built"); a name there ("Stripe-integrated") still counts
    first = re.match(r"\s*([A-Z][a-z][\w+#-]*)", rewrite)
    if first and not all(in_ref(part) or part.lower() in _PLAIN_FIRST or re.search(r"(?:ed|ing)$", part)
                         for part in first.group(1).split("-") if part):
        problems.append(f"'{first.group(1)}' is not in the source bullet(s) or the skills block")
    return problems


# first words that are neither names nor regular -ed/-ing verbs
_PLAIN_FIRST = set("""built rebuilt cut drove ran wrote led set won grew made brought took taught kept sped
shrank put held spun undertook co re pre auto self multi cross de over across with for from a an the
on in to by as""".split())


def check_characters(rewrite: str, sources: list[Bullet]) -> list[str]:
    """Anything beyond printable ASCII must already be in a source: a zero-width space inside
    "5<ZWSP>5" hides a 55 from the number check, and a roman numeral is a number too."""
    src = "".join(b.tex + b.text for b in sources)
    odd = sorted({c for c in rewrite if not (" " <= c <= "~") and c not in src})
    return [f"character U+{ord(c):04X} is not in the source bullet(s)" for c in odd]


def skills_only_terms(rewrite: str, sources: list[Bullet], allowed_text: str, section_text: str = "") -> list[str]:
    """Tools the rewording takes from the skills block that neither its sources nor the rest of
    its role or project mention. Allowed, but worth a look: the skills block lists everything
    Aakash knows, not what this particular piece of work used."""
    from . import keywordgap
    own = " ".join(b.text for b in sources) + " " + section_text
    own_low, skills_low = own.lower(), allowed_text.lower()

    def has(name: str, text: str) -> bool:
        return re.search(rf"(?<![a-z0-9]){re.escape(name.lower())}(?![a-z0-9])", text) is not None
    found = [canon for canon, pat in keywordgap.VOCAB.items()
             if keywordgap._present(pat, rewrite) and keywordgap._present(pat, allowed_text)
             and not keywordgap._present(pat, own)]
    for m in _NAME.finditer(rewrite):
        name = m.group(0).rstrip(".")
        if has(name, skills_low) and not has(name, own_low) and not any(name.lower() == f.lower() for f in found):
            found.append(name)
    return [f"'{t}' comes from the skills block, not from this work's bullets: use it only if this work used it"
            for t in found]


def check_rewrite(rewrite: str, sources: list[Bullet], allowed_text: str = "", section_text: str = "") -> Verdict:
    problems = (check_characters(rewrite, sources)
                + check_numbers(rewrite, sources) + check_quantity_words(rewrite, sources)
                + check_phrases(rewrite, sources[0].section if sources else None)
                + check_escalation(rewrite, sources) + check_terms(rewrite, sources, allowed_text))
    if any(b.retired for b in sources):
        problems.append("source bullet is retired: " + ", ".join(b.id for b in sources if b.retired))
    if len(rewrite) > 330:
        problems.append(f"too long ({len(rewrite)} chars): keep bullets to about 2 printed lines")
    return Verdict(not problems, problems, skills_only_terms(rewrite, sources, allowed_text, section_text))
