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
5. Measures. A number keeps its unit, rate, statistic, metric and before/after order:
   "343 ms" cannot become "343 s", nor "p50" "p99", nor "latency" "throughput".
6. Terms. Technologies and names must come from the sources or the skills block;
   one taken only from the skills block passes with a warning.
7. Conditions. A result a source limits ("18% in simulation") keeps that limit.
8. Retired sources and length.

evals/guard_eval.py measures how many overstated rewordings these rules catch.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .library import Bullet, numbers_in, quantity_words_in, tex_to_text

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
    r"architect(?:ed|ing)?", r"deploy\w*", r"live", r"distributed", r"fault tolerant", r"highly available",
    r"high availability", r"scalable", r"at scale", r"real time", r"mission critical", r"banks?", r"hospitals?",
    r"operated", r"fastest", r"largest",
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


# ---- measures: what a number is a number OF ----

_TIME = {"ps": "ps|picoseconds?", "ns": "ns|nanoseconds?", "us": "us|microseconds?", "ms": "ms|milliseconds?",
         "s": "s|secs?|seconds?", "min": "mins?|minutes?", "hour": "h|hrs?|hours?", "day": "days?",
         "week": "weeks?", "month": "months?", "year": "years?"}
_UNITS = {**_TIME, "KB": "kb|kilobytes?", "MB": "mb|megabytes?", "GB": "gb|gigabytes?", "TB": "tb|terabytes?",
          "%": "%|percent", "x": "x|times|fold", "points": "points?|pp"}
_UNIT_AFTER = re.compile(r"[ \t-]{0,2}(?:" + "|".join(
    f"(?P<u{i}>{pat})" for i, pat in enumerate(_UNITS.values())) + r")(?![a-z0-9])", re.I)
_PAIR = re.compile(r"\bfrom\s+\D{0,3}$")


def _measured(text: str) -> tuple[dict[str, set[str]], set[tuple[str, str]]]:
    """({number: units it is stated with}, {(a, b) for each "from a to b"}).
    In "from 343 to 2.3 ms" the first number shares the second one's unit."""
    from .library import _NUM_UNIT, _plain, numbers_in
    plain = _plain(text)
    units: dict[str, set[str]] = {}
    pairs = set()
    prev: tuple[str, str, int, bool] | None = None  # number, unit, end, follows "from"
    for m in _NUM_UNIT.finditer(plain):
        n = next(iter(numbers_in(m.group(0))), None)
        if n is None:
            continue
        u = _UNIT_AFTER.match(plain, m.end())
        unit = next(k for i, k in enumerate(_UNITS) if u.group(f"u{i}")) if u else ""
        if prev and prev[3] and re.fullmatch(r"\s*to\s*(?:about|around|~)?\s*", plain[prev[2]:m.start()], re.I):
            pairs.add((prev[0], n))
            if not prev[1] and unit:
                units[prev[0]].discard("")
                units[prev[0]].add(unit)
        units.setdefault(n, set()).add(unit)
        prev = (n, unit, u.end() if u else m.end(), bool(_PAIR.search(plain[:m.start()].lower())))
    return units, pairs


_ADVERBS = {"hourly": "hour", "daily": "day", "weekly": "week", "monthly": "month",
            "yearly": "year", "annual": "year", "annually": "year"}


def _rates(text: str) -> set[str]:
    """The periods a text states a rate over: "a month", "monthly", "/s", "by day"."""
    low = tex_to_text(text).lower()
    found = {period for word, period in _ADVERBS.items() if re.search(rf"\b{word}\b", low)}
    for period, pat in _TIME.items():
        if re.search(rf"(?:\b(?:per|an?|each|every|by)\s+|/\s?)(?:{pat})(?![a-z])", low):
            found.add(period)
    return found


# name: (what counts as stating it in a rewording, what counts in the source)
_LATENCY = r"latency|latencies|response times?"
_METRICS: dict[str, tuple[str, str]] = {name: (pat, src or pat) for name, pat, src in [
    ("median", r"p50|median", None), ("mean", r"mean|average|averaged|avg", None),
    ("maximum", r"max|maximum|peak|worst case", None), ("minimum", r"minimum|best case", None),
    ("latency", _LATENCY, _LATENCY + r"|time|runtime|delay"),
    ("throughput", r"throughput|qps|rps|tps", r"throughput|qps|rps|tps|per second|/s|/sec"),
    ("accuracy", r"accuracy|accurate", None), ("precision", r"precision", None), ("recall", r"recall", None),
    ("F1", r"(?:macro |micro |weighted )?f1", None), ("macro average", r"macro", None),
    ("micro average", r"micro", None), ("PR-AUC", r"pr auc|auprc", None),
    ("ROC-AUC", r"roc auc|auroc|roc", None), ("MCC", r"mcc", None), ("kappa", r"kappa", None),
    ("nDCG", r"ndcg(?: \d+)?", None), ("uptime", r"uptime|availability", None),
    ("coverage", r"coverage", None),
]}


def check_measures(rewrite: str, sources: list[Bullet]) -> list[str]:
    """A supported number can still describe the wrong thing. These rules compare what each
    number is attached to. They cannot tell two facts with the same unit apart."""
    problems = []
    src_units: dict[str, set[str]] = {}
    src_pairs: set[tuple[str, str]] = set()
    for b in sources:
        units, pairs = _measured(b.tex)
        for n, us in units.items():
            src_units.setdefault(n, set()).update(us)
        src_pairs |= pairs
    new_units, new_pairs = _measured(rewrite)
    for n, us in new_units.items():
        known = set().union(*(s for m, s in src_units.items() if supported(n, {m})), set())
        for u in sorted(us - known - {""}):
            if known:  # an unsupported number is already reported by check_numbers
                stated = " or ".join(sorted(k for k in known if k)) or "no unit"
                problems.append(f"{n} is given in {u}, but the source gives it in {stated}")
    for a, b in sorted(new_pairs):
        if any(supported(a, {y}) and supported(b, {x}) for x, y in src_pairs) and (a, b) not in src_pairs:
            problems.append(f"'from {a} to {b}' reverses the source")

    src_text = " ".join(b.text for b in sources)
    for period in sorted(_rates(rewrite) - _rates(src_text)):
        problems.append(f"a rate per {period} is not in the source bullet(s)")
    new_words, src_words = _words(rewrite), _words(src_text)
    for noun in sorted(set(re.findall(r" per ([a-z]+)", new_words))):
        if not any(re.fullmatch(pat, noun) for pat in _TIME.values()) and noun not in src_words:
            problems.append(f"'per {noun}' is not in the source bullet(s)")
    for p in sorted(set(re.findall(r" (p\d{2,3}(?:\.\d+)?)(?= )", new_words)) - {"p50"}):
        if f" {p} " not in src_words:
            problems.append(f"'{p}' is not in the source bullet(s)")
    for name, (pat, src_pat) in _METRICS.items():
        if re.search(rf" (?:{pat}) ", new_words) and not re.search(rf"(?: |(?<=\d))(?:{src_pat}) ", src_words):
            problems.append(f"{name} is not what the source bullet(s) measure")
    return problems


# A condition that makes a result smaller than it sounds. name: (in the source, enough in a rewording)
_CONDITIONS: dict[str, tuple[str, str]] = {
    "in a load test": (r"load test(?:s|ed|ing)?|stress test\w*", r"load test\w*|stress test\w*|benchmark\w*"),
    "on a test set": (r"test (?:set|data|split)", r"test\w*|held out|evaluat\w*"),
    "in simulation": (r"simulat\w*", r"simulat\w*"),
    "on synthetic data": (r"synthetic\w*|made up|generated data", r"synthetic\w*|made up|artificial\w*|generated"),
    "in a backtest": (r"backtest\w*|paper trading|replay\w*", r"backtest\w*|paper trading|replay\w*|historical"),
    "in a prototype": (r"prototype\w*|proof of concept|pilot", r"prototype\w*|proof of concept|pilot"),
}


def check_conditions(rewrite: str, sources: list[Bullet]) -> list[str]:
    """"1,500 rows per second in a load test" may not become "1,500 rows per second". A condition
    belongs to the numbers in its own clause, so a rewording that leaves those out may drop it."""
    new, kept = _words(rewrite), numbers_in(rewrite)
    problems = []
    for b in sources:
        for clause in re.split(r"[,;](?!\d)|\band\b", b.text):
            words, numbers = _words(clause), numbers_in(clause)
            used = sorted(n for n in kept if supported(n, numbers))
            for name, (pat, enough) in _CONDITIONS.items():
                if used and re.search(rf" (?:{pat}) ", words) and not re.search(rf" (?:{enough}) ", new):
                    problems.append(f"the source gives {', '.join(used)} only {name}: say so")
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
                + check_measures(rewrite, sources) + check_conditions(rewrite, sources)
                + check_escalation(rewrite, sources) + check_terms(rewrite, sources, allowed_text))
    if any(b.retired for b in sources):
        problems.append("source bullet is retired: " + ", ".join(b.id for b in sources if b.retired))
    if len(rewrite) > 330:
        problems.append(f"too long ({len(rewrite)} chars): keep bullets to about 2 printed lines")
    return Verdict(not problems, problems, skills_only_terms(rewrite, sources, allowed_text, section_text))
