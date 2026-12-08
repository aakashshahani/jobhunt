"""Hong Kong profile regression cases: location, Chinese-language requirement,
experience threshold, role coverage.
Run: .venv/Scripts/python.exe tests/test_hk.py"""
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jobhunt import filters  # noqa: E402
from jobhunt.jdscan import language_required, scan_text  # noqa: E402
from jobhunt.models import Job  # noqa: E402

CFG = yaml.safe_load((Path(__file__).resolve().parents[1] / "config" / "filters.yaml").read_text(encoding="utf-8"))
CHECKS = tuple(CFG["jd_checks"])
MAXY = int(CFG["max_required_years"])

LOC = {  # (location, source) -> HK?
    ("Hong Kong SAR", "greenhouse"): True, ("Hong Kong", "lever"): True,
    ("Central, Hong Kong", "lever"): True, ("Quarry Bay", "jobspy:linkedin"): True,
    ("Sheung Wan, HKI, HK", "jobspy:indeed"): True, ("Kowloon Bay, KLN, HK", "jobspy:indeed"): True,
    ("HK", "jobspy:indeed"): True, ("Singapore | Hong Kong", "ashby"): True,
    ("Cyberport", "jobspy:linkedin"): True, ("", "jobsdb"): True,
    ("Singapore", "greenhouse"): False, ("London, UK", "greenhouse"): False,
    ("Shanghai, China", "lever"): False, ("New York, NY", "greenhouse"): False,
    ("", "greenhouse"): False, ("Remote", "ashby"): False,
}

# text -> should "language_required" fire?
LANG = {
    "Fluent in spoken Cantonese is required.": True,
    "Good command of written and spoken English and Chinese.": True,
    "Excellent command of English and Chinese (including Putonghua).": True,
    "Must be proficient in Mandarin to liaise with mainland teams.": True,
    "Trilingual (English, Cantonese, Putonghua).": True,
    "Good command of English and Chinese, Putonghua is an advantage.": True,
    "Proficiency in Cantonese and Mandarin is an advantage.": False,
    "Fluent English required; Cantonese is a plus.": False,
    "Excellent English communication skills. • Knowledge of Mandarin preferred.": False,
    "Strong Python skills. • Mandarin or Cantonese would be beneficial.": False,
    "Chinese language skills are not required.": False,
    "We serve clients across Greater China and Southeast Asia.": False,
    "Strong communication skills in English.": False,
    "Experience with Chinese New Year campaigns is good.": False,
    "Strong communication skills in English, Mandarin, or Cantonese.": False,
    "Fluent in English or Chinese.": False,
    "Fluent in Cantonese and English, Mandarin is an advantage.": True,
    "Excellent command of the English and Cantonese language.": True,
    "* Excellent English communication skills (written and verbal) * Excellent Chinese reading skill * Ability": True,
    "**Mandatory Requirements:**     * **Languages:**  **Cantonese**   (mandatory for local stakeholder engagement) and strong English": True,
    r"* Professional level of Spoken \& Written skills in  **English and Cantonese**": True,
    "Good command of both written & spoken English & Chinese        Immediately available is an advantage": True,
    "* Proficiency in Cantonese and Mandarin would be an advantage.": False,
}

YOE = {
    "Fresh graduates are welcome. 0-2 years of experience.": False,
    "1-3 years of experience in software development.": False,
    "Minimum 3 years of experience in Java.": True,
    "3+ years of hands-on experience with AWS.": True,
    "2 years of experience preferred.": False,
    "At least 5 years experience in banking IT.": True,
    "independent trading teams. We have a 25+ year track record of innovation and": False,
    "With over 20 years of experience in the industry, we provide hosting": False,
    "Founded 10 years ago, our firm values experience.": False,
    "Requirements: 5 years of experience with a strong Risk & Pricing background": True,
    "3 years of hands-on technical experience in a startup or agency": True,
    "Minimum of 4 years' experience in a Linux Engineering role": True,
}

ROLE = {
    "Analyst Programmer": True, "Graduate Trainee - Technology": True, "Data Analyst": True,
    "Cloud Engineer": True, "Cyber Security Analyst": True, "Trade Support Analyst": True,
    "FIX Onboarding & Connectivity Engineer": True, "Technology Analyst Programme 2027": True,
    "AI Engineer": True, "Solutions Engineer": True, "Quant Developer": True,
    "IT Support Technician": False, "Digital Marketing Executive": False,
    "Customer Service Officer": False, "Sales Executive": False, "Accounting Clerk": False,
    "Thai Restaurant Supervisor": False,
    "IT Recruitment Consultant": False, "Technology Co-Founder & CTO — Equity Role": False,
    "Junior Technical Developer (Product Creation)": False,
    "Advanced Packaging Process Integration Engineer": False,
    "Integration Engineer": True, "Data Analyst, CRM data": True,
}


def _job(loc, src):
    return Job(source=src, company="t", company_name="T", title="Software Engineer",
               location=loc, url="u", job_id="1")


def run():
    bad = []
    bad += [("loc", k, e) for k, e in LOC.items() if filters.is_hk(_job(*k), CFG) != e]
    bad += [("lang", k, e) for k, e in LANG.items() if bool(language_required(k)) != e]
    bad += [("yoe", k, e) for k, e in YOE.items()
            if (scan_text(k, CHECKS, MAXY)["reason"] == "too_senior") != e]
    bad += [("role", k, e) for k, e in ROLE.items()
            if (filters.title_ok_role(k, CFG) and filters.title_ok_level(k, CFG)) != e]
    return bad


def test_hk():
    bad = run()
    assert not bad, bad


if __name__ == "__main__":
    bad = run()
    for b in bad:
        print("MISMATCH", b)
    total = len(LOC) + len(LANG) + len(YOE) + len(ROLE)
    print(f"hk: {total - len(bad)}/{total} pass")
