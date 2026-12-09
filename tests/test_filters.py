"""Regression cases for the location / level / role filters.
Run: .venv/Scripts/python.exe -m pytest tests -q   (or python tests/test_filters.py)"""
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jobhunt import filters  # noqa: E402
from jobhunt.models import Job  # noqa: E402

CFG = yaml.safe_load((Path(__file__).resolve().parents[1] / "config" / "us" / "filters.yaml").read_text(encoding="utf-8"))

LOC_CASES = {
    "San Francisco, CA": True, "New York, NY": True, "Seattle": True, "Austin, Texas": True,
    "Remote - US": True, "United States": True, "Remote": True, "": True, "Hybrid": True,
    "Indianapolis, IN": True, "Albuquerque, NM": True, "Portland, OR": True,
    "Cambridge, MA": True, "Toronto, ON | San Francisco, CA": True,
    "London, UK or New York, NY": True, "Remote (US)": True, "Mountain View, CA, US": True,
    "Chicago, IL, USA": True, "Washington, DC": True, "Pittsburgh, PA": True,
    "Stuttgart, DE": False, "Kochi, KL, IN": False, "Toronto, ON, CA": False,
    "Remote in Canada": False, "Bengaluru, Karnataka, India": False, "London, UK": False,
    "Berlin, Germany": False, "Toronto": False, "Dublin, Ireland": False,
    "Hyderabad": False, "Tel Aviv, Israel": False, "Mexico City, Mexico": False,
    "Vancouver, BC": False, "Paris, France": False,
}

LEVEL_CASES = {
    "Software Engineer": True, "Software Engineer I": True, "Software Engineer, New Grad": True,
    "Senior Software Engineer": False, "Software Engineer II": False, "SDE II": False,
    "SDE-2": False, "Software Engineer 2": False, "Software Engineer III": False,
    "Staff ML Engineer": False, "Engineering Manager": False, "Software Engineer Intern": False,
    "Software Development Engineer, AWS": True, "Data Engineer (Level 2)": False,
}

ROLE_CASES = {
    "Software Engineer": True, "Technology Analyst": True, "Technology Consultant - AI & Data": True,
    "Analyst, Technology Consulting": True, "Programmer Analyst Trainee": True,
    "Business Analyst": False, "Copywriter": False, "Product Designer": False,
}


def test_roles():
    bad = {t: e for t, e in ROLE_CASES.items() if filters.title_ok_role(t, CFG) != e}
    assert not bad, bad


def _job(title="Software Engineer", loc=""):
    return Job(source="t", company="t", company_name="T", title=title,
               location=loc, url="u", job_id="1")


def test_locations():
    bad = {l: e for l, e in LOC_CASES.items() if filters.is_us(_job(loc=l), CFG) != e}
    assert not bad, bad


def test_levels():
    bad = {t: e for t, e in LEVEL_CASES.items() if filters.title_ok_level(t, CFG) != e}
    assert not bad, bad


if __name__ == "__main__":
    for name, cases, fn in (("location", LOC_CASES, lambda k: filters.is_us(_job(loc=k), CFG)),
                            ("level", LEVEL_CASES, lambda k: filters.title_ok_level(k, CFG)),
                            ("role", ROLE_CASES, lambda k: filters.title_ok_role(k, CFG))):
        bad = [(k, e) for k, e in cases.items() if fn(k) != e]
        for k, e in bad:
            print(f"MISMATCH {name} {k!r}: expected {e}")
        print(f"{name}: {len(cases) - len(bad)}/{len(cases)} pass")


# ---- JD red-flag scan -------------------------------------------------------
from jobhunt.jdscan import scan_text  # noqa: E402

JD_CASES = {
    "Sponsorship is not available for this role.": "no_sponsorship",
    "We are not sponsoring visas at this time.": "no_sponsorship",
    "Must be authorized to work in the United States without sponsorship.": "no_sponsorship",
    "Candidates must be a U.S. person per ITAR.": "citizen_only",
    "Must be a U.S. citizen or permanent resident.": "citizen_only",
    "Active TS/SCI required.": "clearance",
    "Requires 5+ years of backend experience.": "too_senior",
    "Minimum 6 years in software development.": "too_senior",
    "5 years of professional experience with Python.": "too_senior",
    "We sponsor H-1B visas for strong candidates.": "",
    "We were founded 5 years ago and value your experience.": "",
    "Our team plays guitar on Fridays.": "",
    "Equal opportunity without regard to citizenship status.": "",
    "0-2 years of experience; new grads welcome.": "",
    r"* 2\-5 years of experience in machine learning": "",
    "2 to 5 years of experience required": "",
    "5-7 years of experience required": "too_senior",
}


def test_jdscan():
    bad = {t: e for t, e in JD_CASES.items() if scan_text(t)["reason"] != e}
    assert not bad, bad


if __name__ == "__main__":
    bad = [(t, e, scan_text(t)["reason"]) for t, e in JD_CASES.items() if scan_text(t)["reason"] != e]
    for t, e, g in bad:
        print(f"MISMATCH jd {t!r}: expected {e!r} got {g!r}")
    print(f"jdscan: {len(JD_CASES) - len(bad)}/{len(JD_CASES)} pass")


def test_hk_new_grad_titles_that_look_senior():
    hk = yaml.safe_load((Path(__file__).resolve().parents[1] / "config" / "filters.yaml").read_text(encoding="utf-8"))
    def ok(t):
        return filters.title_ok_level(t, hk) and filters.title_ok_role(t, hk)
    assert ok("Associate Solutions Architect") and ok("Consulting Engineer") and ok("Forward Deployed Engineer")
    assert not ok("Senior Solutions Architect")
    assert not ok("Graduate Engineer (Civil/Structural/Geotechnical)")


HK = yaml.safe_load((Path(__file__).resolve().parents[1] / "config" / "filters.yaml").read_text(encoding="utf-8"))


@pytest.mark.parametrize("title,ok", [
    ("Software Engineer, International Payments", True),
    ("Software Engineer, Internal Tools", True),
    ("VPN Network Engineer", True),
    ("Graduate Software Engineer - Staffing Platform", True),
    ("Data Engineer - Lead Generation Platform", True),
    ("Technology Leadership Development Program", True),
    ("Associate Solutions Architect", True),
    ("Forward Deployed Engineer", True),
    ("Senior Software Engineer", False),
    ("Software Engineer Intern", False),
    ("Engineer II", False),
    ("Tech Lead, Payments", False),
    ("Senior Forward Deployed Engineer", False),
    ("Forward Deployed Engineer III", False),
    ("Principal Consulting Engineer", False),
])
def test_level_terms_are_whole_words_and_allow_rescues_only_its_phrase(title, ok):
    assert filters.title_ok_level(title, HK) is ok


def test_is_fresh_gives_date_only_stamps_the_whole_day():
    from datetime import UTC, datetime, timedelta
    now = datetime.now(UTC)
    def job(posted):
        return Job("greenhouse", "c", "C", "Software Engineer", "Hong Kong", "u", "1", posted_at=posted)
    assert filters.is_fresh(job(now - timedelta(hours=30)), 2)
    assert not filters.is_fresh(job(now - timedelta(days=3)), 2)
    assert not filters.is_fresh(job(None), 2)
    midnight = (now - timedelta(days=2)).replace(hour=0, minute=0, second=0, microsecond=0)
    assert filters.is_fresh(job(midnight), 2)  # "posted 2 days ago" with no time of day


def test_apply_filters_counts_each_drop_reason():
    from datetime import UTC, datetime, timedelta
    now = datetime.now(UTC)
    def job(i, title="Software Engineer", loc="Hong Kong", age=1):
        return Job("greenhouse", "c", "C", title, loc, f"u{i}", str(i), posted_at=now - timedelta(days=age))
    jobs = [job(1, title="Graduate Software Engineer"), job(2, age=30), job(3, title="Sales Executive"),
            job(4, title="Senior Software Engineer"), job(5, loc="Singapore")]
    kept, drops, dropped = filters.apply_filters(jobs, HK)
    assert [j.job_id for j in kept] == ["1"] and kept[0].entry_signal
    assert drops == {"stale": 1, "non_us": 1, "level": 1, "role": 1}
    assert {r.split(":")[0] for _, r in dropped} == {"role", "level", "location"}
