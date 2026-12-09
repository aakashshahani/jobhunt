"""Freshness / location / level / role filters."""
from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

from .models import Job

# US state abbreviations + a few strong US markers.
_US_STATES = {
    "al", "ak", "az", "ar", "ca", "co", "ct", "de", "fl", "ga", "hi", "id", "il",
    "in", "ia", "ks", "ky", "la", "me", "md", "ma", "mi", "mn", "ms", "mo", "mt",
    "ne", "nv", "nh", "nj", "nm", "ny", "nc", "nd", "oh", "ok", "or", "pa", "ri",
    "sc", "sd", "tn", "tx", "ut", "vt", "va", "wa", "wv", "wi", "wy", "dc",
}
_US_MARKERS = ("united states", "usa", "u.s.", "u.s", "us-", "-us", ", us", " us ",
               "remote us", "remote - us", "remote, us", "remote (us")
# major US cities that often appear WITHOUT a state code (would otherwise drop)
_US_CITIES = ("new york", "san francisco", "seattle", "boston", "austin",
              "los angeles", "chicago", "denver", "atlanta", "dallas", "houston",
              "washington", "san jose", "san diego", "portland", "philadelphia",
              "pittsburgh", "sunnyvale", "mountain view", "palo alto", "menlo park",
              "cupertino", "redmond", "bellevue", "brooklyn", "manhattan",
              "san mateo", "santa clara", "irvine", "phoenix", "nashville",
              "raleigh", "durham", "boulder", "minneapolis", "detroit", "columbus",
              "tampa", "miami", "san bruno", "culver city", "santa monica")


def _norm(s: str) -> str:
    return f" {(s or '').lower().strip()} "


def is_fresh(job: Job, max_age_days: int) -> bool:
    if job.posted_at is None:
        return False  # no timestamp -> can't prove fresh -> drop (be strict)
    posted = job.posted_at
    # date-only timestamps (LinkedIn/Indeed/Amazon give "Sep 18") parse to
    # 00:00 UTC, making a same-day afternoon posting look up to 24h older.
    # Give date-only values end-of-day benefit of the doubt.
    if (posted.hour, posted.minute, posted.second, posted.microsecond) == (0, 0, 0, 0):
        posted = posted + timedelta(hours=23, minutes=59)
    cutoff = datetime.now(UTC) - timedelta(days=max_age_days)
    return posted >= cutoff


_US_STATE_NAMES = (
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado",
    "connecticut", "delaware", "florida", "georgia", "hawaii", "idaho", "illinois",
    "indiana", "iowa", "kansas", "kentucky", "louisiana", "maine", "maryland",
    "massachusetts", "michigan", "minnesota", "mississippi", "missouri", "montana",
    "nebraska", "nevada", "new hampshire", "new jersey", "new mexico", "new york",
    "north carolina", "north dakota", "ohio", "oklahoma", "oregon", "pennsylvania",
    "rhode island", "south carolina", "south dakota", "tennessee", "texas", "utah",
    "vermont", "virginia", "washington", "west virginia", "wisconsin", "wyoming",
    "district of columbia")
_SEG_SPLIT = re.compile(r"\s*(?:\||;|•| / |\bor\b)\s*", re.IGNORECASE)


def _has_word(s: str, markers) -> bool:
    """Whole-word match so 'india' doesn't hit 'Indianapolis'."""
    return any(re.search(r"(?<![a-z])" + re.escape(m.strip().lower()) + r"(?![a-z])", s)
               for m in markers if m.strip())


def _segment_us(seg: str, non_us: list[str]) -> bool | None:
    """True = US, False = foreign, None = no country info (hybrid/remote/blank)."""
    raw = seg.strip()
    s = _norm(raw)
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    last = parts[-1] if parts else ""
    # explicit US
    if last.upper() in ("US", "USA", "UNITED STATES") or any(m in s for m in _US_MARKERS):
        return True
    # "City, ST, XX": a 2-letter third part is a COUNTRY code -> foreign (US caught above)
    if len(parts) >= 3 and len(last) == 2:
        return False
    # "City, ST" / "City, Texas" -> US state
    if len(parts) >= 2 and (last.lower() in _US_STATES or last.lower() in _US_STATE_NAMES):
        if not _has_word(s, non_us):  # "Berlin, DE" -> Germany, not Delaware
            return True
    if any(c in s for c in _US_CITIES) or any(f" {n} " in s for n in _US_STATE_NAMES):
        return True
    if _has_word(s, non_us):
        return False
    return None


def is_us(job: Job, cfg: dict) -> bool:
    non_us = cfg.get("non_us_markers", [])
    segs = [x for x in _SEG_SPLIT.split(job.location or "") if x and x.strip()] or [""]
    verdicts = [_segment_us(x, non_us) for x in segs]
    if any(v is True for v in verdicts):
        return True   # multi-location role with any US option is US-eligible
    if any(v is False for v in verdicts):
        return False  # explicitly foreign
    # no country info at all (remote / hybrid / blank) -> keep + flag
    return bool(cfg.get("remote_counts_as_us", True))


# "SDE-2", "Software Engineer 2", "Engineer III", "(Level 2)" -> mid-level.
# Not "L4"/"L5": Amazon SDE I is L4, so bare L-numbers are left alone.
_MID_LEVEL = re.compile(
    r"\b(?:sde|swe|engineer|developer|scientist|analyst|level)\s*[-,]?\s*(?:ii|iii|iv|[2-9])\b")


# Hong Kong: the SAR + its districts / tech hubs (postings often name only a district)
_HK_MARKERS = (
    "hong kong", " hk ", " hk,", ",hk", " hksar", " hki", " kln", " nt,", "kowloon",
    "new territories", "central,", " central ", "admiralty", "wan chai", "causeway bay",
    "quarry bay", "taikoo", "tai koo", "north point", "sheung wan", "tsim sha tsui",
    "kwun tong", "kowloon bay", "cyberport", "science park", "sha tin", "shatin",
    "tsuen wan", "lai chi kok", "cheung sha wan", "kwai chung", "kwai fong",
    "tseung kwan o", "mong kok", "hung hom", "wong chuk hang", "pok fu lam",
    "aberdeen", "san po kong", "tai po", "tuen mun", "yuen long", "chek lap kok",
    "lantau", "fo tan",
)


# district names that also exist elsewhere: only trust them when no other country is named
_FOREIGN = (" uk", "united kingdom", "england", "scotland", "london", "singapore", "australia", "china",
            "shenzhen", "shanghai", "beijing", "guangzhou", "macau", "taiwan", "japan", "india", "usa",
            "united states", "canada", "germany", "france")


def is_hk(job: Job, cfg: dict) -> bool:
    s = _norm(job.location)
    if "hong kong" in s or s.strip() == "hk" or " hksar" in s:
        return True
    if any(f in s for f in _FOREIGN):  # "Aberdeen, United Kingdom", "Cambridge Science Park, UK"
        return False
    if any(m in s for m in _HK_MARKERS):
        return True
    # blank location: only trust it from HK-only sources (JobsDB, HK searches)
    return not s.strip() and job.source in cfg.get("hk_only_sources", ["jobsdb"])


def location_ok(job: Job, cfg: dict) -> bool:
    if cfg.get("region", "us") == "hk":
        return is_hk(job, cfg)
    return not cfg.get("us_only", True) or is_us(job, cfg)


def title_ok_level(title: str, cfg: dict) -> bool:
    # "lead generation" is a product area, not a lead role
    t = _norm(title).replace("lead generation", " ")
    # an allowed phrase only clears its own words: "Senior Forward Deployed Engineer" is still senior
    for term in cfg.get("allow_title_terms", []):
        t = t.replace(term, " ")
    if _MID_LEVEL.search(t):
        return False
    # whole words: "intern" is not "International", "staff" is not "Staffing"
    return not _has_word(t, cfg.get("exclude_title_terms", []))


def has_entry_signal(title: str, cfg: dict) -> bool:
    return _has_word(_norm(title), cfg.get("entry_title_terms", []))


def title_ok_role(title: str, cfg: dict) -> bool:
    t = _norm(title)
    if any(term in t for term in cfg.get("exclude_role_terms", [])):
        return False
    return any(term in t for term in cfg.get("role_title_terms", []))


def apply_filters(jobs: list[Job], cfg: dict):
    """Return (kept, drop_counts_by_reason, dropped_details).

    dropped_details is a list of (job, reason) for FRESH-but-dropped jobs
    (role/level/non_us) — the interesting filter decisions to audit. Stale
    drops are only counted (too many, and obviously just old)."""
    kept: list[Job] = []
    drops = {"stale": 0, "non_us": 0, "level": 0, "role": 0}
    dropped: list[tuple[Job, str]] = []
    max_age = cfg.get("max_age_days", 2)
    for j in jobs:
        if not is_fresh(j, max_age):
            drops["stale"] += 1
            continue
        if not title_ok_role(j.title, cfg):
            drops["role"] += 1
            dropped.append((j, "role: title isn't SWE/ML/Data (or matched an exclude term)"))
            continue
        if not title_ok_level(j.title, cfg):
            drops["level"] += 1
            dropped.append((j, "level: title contains a senior signal"))
            continue
        if not location_ok(j, cfg):
            drops["non_us"] += 1
            where = "HK" if cfg.get("region") == "hk" else "US"
            dropped.append((j, f"location: not {where} — '{j.location}'"))
            continue
        j.entry_signal = has_entry_signal(j.title, cfg)
        kept.append(j)
    return kept, drops, dropped
