"""Scan the full JD text for red flags that company-level sponsorship data misses:
a posting at a sponsoring company can still say "no visa sponsorship" or require
citizenship / clearance. Runs on the (small) filtered set, fetching each JD once.

Every check listed in the region's jd_checks drops the job (US: no_sponsorship,
citizen_only, clearance, too_senior; HK: language_required, too_senior), with the
quoted sentence as evidence. A description that cannot be fetched is kept, unscanned.
"""
from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor

from .jdfetch import fetch_jd_text
from .models import Job

log = logging.getLogger("jobhunt.jdscan")

# negative sponsorship phrasing (do NOT match positive "we sponsor H-1B")
NO_SPONSOR = [
    "not sponsor", "no sponsorship", "without sponsorship", "unable to sponsor",
    "not able to sponsor", "does not sponsor", "do not sponsor", "cannot sponsor",
    "will not sponsor", "not provide sponsorship", "not offer sponsorship",
    "no visa sponsorship", "not provide visa", "not require sponsorship now or in the future",
    "without the need for sponsorship", "not require visa sponsorship",
    "authorized to work in the united states without", "authorization without sponsorship",
    "not eligible for sponsorship", "not eligible for visa sponsorship",
    "sponsorship is not available", "sponsorship will not be provided",
    "not available for sponsorship", "unable to provide sponsorship",
    "unable to provide visa", "no immigration sponsorship", "not offer visa",
    "not offering sponsorship", "not sponsoring", "cannot provide sponsorship", "not offering visa", "does not provide sponsorship",
    "sponsorship is not offered", "without current or future sponsorship",
    "without requiring sponsorship", "without the need for visa",
]
CITIZEN_ONLY = [
    "must be a u.s. citizen", "must be a us citizen", "u.s. citizenship is required",
    "us citizenship is required", "citizenship is required", "u.s. citizens only",
    "us citizens only", "must be a citizen",
    "u.s. citizen or permanent resident", "us citizen or permanent resident",
    "u.s. citizen or green card", "us citizen or green card",
    "citizens or permanent residents", "citizens and permanent residents only",
    "must be a u.s. person", "must be a us person", "qualify as a u.s. person",
    "itar",
]
CLEARANCE = [
    "security clearance", "ts/sci", "top secret", "secret clearance",
    "active clearance", "polygraph", "ability to obtain a clearance",
]
# clearly-senior experience a new grad won't clear (5+ yrs), but ONLY in a real
# requirement context -> avoid false-firing on "founded 5 years ago" etc.
SENIOR_YOE = re.compile(
    r"(\d{1,2})\s*\+\s*(?:years?|yrs?)\b"                             # "5+ years"
    # "5 years of (professional|relevant) experience" / "5 years' experience" / "3 yrs experience" —
    # at most 3 words between, and never "5 years ago ..."
    r"|\b(\d{1,2})\s*(?:years?|yrs?)(?!\s+ago)(?:['’]|\s+of)?\s+(?:[\w/+-]+\s+){0,3}?experience"
    r"|(?:minimum|at least|min\.?)\s*(?:of\s*)?(\d{1,2})\s*(?:years?|yrs?)",  # "minimum 5 years"
    re.IGNORECASE)
_YEAR_WORDS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen".split())}
# "no more than 5 years", "up to 3 years": a cap, not a requirement
_CAP = re.compile(r"(?:no more than|not more than|up to|at most|under|less than|fewer than|maximum(?: of)?|max\.?)\s*$",
                  re.IGNORECASE)


# --- Chinese-language requirement (HK) ------------------------------------
# a language mention is a REQUIREMENT when its sentence carries a requirement
# word and the clause around the mention carries no "nice-to-have" word.
_LANG = re.compile(
    r"cantonese|mandarin|putonghua|trilingual|bilingual\s*\(?\s*(?:english|chinese)"
    r"|english\s*(?:and|&|/|,)\s*(?:written\s+|spoken\s+)?chinese"
    r"|chinese\s*(?:\(|and\s+english|&\s*english|/\s*english|language|speak|writ|literacy|proficien)"
    r"|(?:written|spoken|fluent|fluency in|command of)\s+(?:and\s+(?:written|spoken)\s+)?chinese"
    r"|chinese\s+(?:reading|read|typing|input|writing|literacy)",
    re.IGNORECASE)
_SOFT = re.compile(
    r"advantage|\bplus\b|prefer|desirable|bonus|nice[- ]to[- ]have|\basset\b|beneficial"
    r"|not required|not a must|not necessary|optional|helpful|welcome|added value|merit",
    re.IGNORECASE)
_HARD = re.compile(
    r"requir|\bmust\b|essential|mandatory|fluen|proficien|command|native|excellent|\bgood\b"
    r"|\bstrong\b|ability to (?:speak|read|write|communicate)|written and spoken"
    r"|spoken and written|spoken\s*(?:&|/)\s*written|written\s*(?:&|/)\s*spoken"
    r"|professional level|business level|bilingual|trilingual|\bable to\b",
    re.IGNORECASE)
_SENT = re.compile(r"(?<=[.!?;])\s+|\n+|\s*[•·▪●◦■]\s*|\s\*\s|\s-\s(?=[A-Z])|\s{3,}(?=[A-Z])")


_LANG_NAMES = r"(?:cantonese|mandarin|putonghua|chinese)"


def language_required(text: str) -> list[str]:
    hits = []
    # LinkedIn/Indeed markdown escapes ("\&", "\-") and bold markers
    text = re.sub(r"\\([&\-+.()])", r"\1", text or "").replace("**", "")
    for sent in _SENT.split(text):
        if not _HARD.search(sent):
            continue
        # an English alternative ("English, Mandarin, or Cantonese", "English or Chinese"): only when
        # "or" joins the languages themselves, not "English and Cantonese for client or vendor calls"
        if re.search(rf"english\s*,?\s*(?:{_LANG_NAMES}\s*,?\s*)*or\s+{_LANG_NAMES}"
                     rf"|{_LANG_NAMES}\s*,?\s*(?:{_LANG_NAMES}\s*,?\s*)*or\s+english", sent, re.IGNORECASE):
            continue
        for m in _LANG.finditer(sent):
            # the clause containing the mention: up to the next comma / " but "
            tail = re.split(r",|\bbut\b|\bwhile\b|\bwhereas\b", sent[m.start():], maxsplit=1)[0]
            head = sent[max(0, m.start() - 25):m.start()]
            if _SOFT.search(tail) or _SOFT.search(head):
                continue
            hits.append('"…' + re.sub(r"\s+", " ", sent.strip())[:140] + '…"')
            break
    return hits[:1]


def _hits(text: str, phrases: list[str]) -> list[str]:
    # word-bounded so "itar" doesn't fire on "guitar"
    return [p for p in phrases
            if re.search(r"(?<![a-z])" + re.escape(p) + r"(?![a-z])", text)]


_NOT_NEEDED = re.compile(r"not required|does not require|doesn't require|not need|no (?:\w+ ){0,3}clearance")


def _clearance(t: str) -> list[str]:
    """Clearance phrases, except in a sentence that says none is needed."""
    sents = re.split(r"(?<=[.!?;])\s+|\n+", t)
    return [p for p in CLEARANCE
            if any(_hits(s, [p]) and not _NOT_NEEDED.search(s) for s in sents)]


# "a 25+ year track record", "with over 20 years of experience in the industry",
# "founded 10 years ago" describe the COMPANY, not what the role requires.
_COMPANY_CTX = re.compile(
    r"track record|history|heritage|legacy|founded|establish|since\b|our\b|we have|we've|"
    r"company|firm|group|with over|over the (?:past|last)|in the industry|in business|serving|trusted",
    re.IGNORECASE)


def _years(m) -> int:
    return int(next(g for g in m.groups() if g))


def _is_requirement(text: str, m, max_years: int) -> bool:
    n = _years(m)
    if n <= max_years or n > 15:   # >15 yrs is company history, never a junior-role ask
        return False
    if _CAP.search(text[max(0, m.start() - 25):m.start()]):
        return False
    # "4 years' experience, or degree holders with 2 years'": the lowest alternative counts
    a = max(text.rfind(c, 0, m.start()) for c in ".;\n") + 1
    ends = [i for i in (text.find(c, m.end()) for c in ".;\n") if i >= 0]
    sent = text[a:min(ends) if ends else len(text)]
    if re.search(r"\bor\b", sent, re.IGNORECASE) and any(
            _years(o) <= max_years for o in SENIOR_YOE.finditer(sent)):
        return False
    window = text[max(0, m.start() - 45):m.end() + 35]
    if _COMPANY_CTX.search(window) and not re.search(
            r"requir|minimum|at least|must|you have|you will have|candidate", window, re.IGNORECASE):
        return False
    if re.match(r"(?:minimum|at least|min\.?)", m.group(0), re.IGNORECASE):
        return True  # "minimum 6 years in software development"
    # "5+ years" with no experience word nearby (e.g. "5+ year roadmap") -> not a requirement
    return bool(re.search(r"experience|exp\b|work(?:ing)?\b|hands-on|professional|industry|in (?:a|an|the)\b",
                          text[m.start():m.end() + 60], re.IGNORECASE))


US_CHECKS = ("no_sponsorship", "citizen_only", "clearance", "too_senior")


def scan_text(text: str, checks=US_CHECKS, max_years: int = 4) -> dict:
    """checks: which red flags drop a job. max_years: the most years of required
    experience still OK for you (US new-grad: 4 -> drop at 5+; HK: 2 -> drop at 3+)."""
    raw = text or ""
    t = re.sub(r"\s+", " ", raw.lower())
    # a range counts at its LOWER bound: "2-5 years" / "2 to 5 years" -> "2 years"
    # (Indeed escapes the dash as "2\-5")
    text = re.sub(r"\b(\d{1,2})\s*(?:\\?[-–—]|to)\s*\d{1,2}(\s*\+?\s*(?:years?|yrs?))", r"\1\2",
                  (text or "").replace("\\-", "-"))
    # "three (3) years" -> "3 years"
    text = re.sub(r"(?i)\b(" + "|".join(_YEAR_WORDS) + r")\b(?:\s*\(\d{1,2}\))?(?=\s*\+?\s*(?:years?|yrs?)\b)",
                  lambda w: str(_YEAR_WORDS[w.group(1).lower()]), text)
    text = re.sub(r"\b(\d{1,2})\s*\(\d{1,2}\)(?=\s*\+?\s*(?:years?|yrs?)\b)", r"\1", text)
    m = next((x for x in SENIOR_YOE.finditer(text) if _is_requirement(text, x, max_years)), None)
    # quote the matched text (with a little context) so the audit is checkable
    too_senior = []
    if m:
        a, b = max(0, m.start() - 40), min(len(text), m.end() + 30)
        too_senior = ['"…' + re.sub(r"\s+", " ", text[a:b]).strip() + '…"']
    flags = {
        "no_sponsorship": _hits(t, NO_SPONSOR) if "no_sponsorship" in checks else [],
        "citizen_only": _hits(t, CITIZEN_ONLY) if "citizen_only" in checks else [],
        "clearance": _clearance(t) if "clearance" in checks else [],
        "language_required": language_required(raw) if "language_required" in checks else [],
        "too_senior": too_senior if "too_senior" in checks else [],
    }
    drop = any(flags.values())
    reason = next((k for k, v in flags.items() if v), "")
    return {"drop": drop, "reason": reason,
            "flags": {k: v for k, v in flags.items() if v}}


MIN_JD_CHARS = 200  # shorter than this is a title stub, not a job description


def _jd(j: Job) -> str | None:
    """The job description, or None when it could not be fetched.
    Sources that ship the JD (Amazon, JobSpy, Lever, Ashby) -> use it; Greenhouse and
    LinkedIn need a per-job fetch. A fetched JD is stored on the job so tailoring and
    keyword-gap reuse it; a failed fetch returns a one-line stub, which is never stored."""
    if len(j.description or "") > MIN_JD_CHARS:
        return j.description
    text = fetch_jd_text(j)
    if len(text) <= MIN_JD_CHARS:
        return None
    j.description = text
    return text


def enrich(jobs: list[Job], enabled: bool = True, workers: int = 10, cfg: dict | None = None):
    """Return (kept, dropped_count, dropped_details[(job, reason)], unscanned_count).
    A job whose description could not be fetched is kept, unscanned."""
    cfg = cfg or {}
    if not enabled:
        return jobs, 0, [], 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        texts = list(ex.map(_jd, jobs))
    kept, dropped, details, unscanned = [], 0, [], 0
    for j, jd in zip(jobs, texts):
        if jd is None:
            unscanned += 1
            kept.append(j)
            continue
        res = scan_text(jd, tuple(cfg.get("jd_checks", US_CHECKS)),
                        int(cfg.get("max_required_years", 4)))
        if res["drop"]:
            dropped += 1
            ev = "; ".join(f"{k}: {', '.join(v)}" for k, v in res["flags"].items())
            details.append((j, f"jd_{res['reason']} ({ev})"))
            log.info("JD red-flag drop: %s @ %s (%s)", j.title, j.company_name, res["reason"])
            continue
        kept.append(j)
    return kept, dropped, details, unscanned
