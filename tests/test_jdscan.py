"""Red-flag scanning of job descriptions: the rules that decide which jobs are dropped."""
import pytest

from jobhunt.jdscan import US_CHECKS, language_required, scan_text

HK = ("language_required", "too_senior")


@pytest.mark.parametrize("text,flag", [
    ("We are unable to sponsor visas for this role.", "no_sponsorship"),
    ("Candidates must be authorized to work in the United States without sponsorship.", "no_sponsorship"),
    ("Must be a U.S. citizen due to ITAR requirements.", "citizen_only"),
    ("An active TS/SCI clearance is required.", "clearance"),
    ("Requires 6+ years of professional experience in backend development.", "too_senior"),
])
def test_us_red_flags(text, flag):
    res = scan_text(text, US_CHECKS, 4)
    assert res["drop"] and flag in res["flags"]


@pytest.mark.parametrize("text", [
    "We sponsor H-1B visas for new graduates.",
    "Our firm has a 25+ year track record in markets.",
    "Founded 10 years ago, we now serve 1M users.",
    "Plays the guitar? Great. We build Python services.",          # 'itar' inside a word
    "2-5 years of experience is a plus but new grads are welcome.",  # range counts at 2
])
def test_us_false_positives_stay_clean(text):
    assert not scan_text(text, US_CHECKS, 4)["drop"], scan_text(text, US_CHECKS, 4)


@pytest.mark.parametrize("text,required", [
    ("Excellent written and spoken Chinese is required.", True),
    ("Fluency in Cantonese and Mandarin is essential.", True),
    ("Cantonese or Mandarin is an advantage.", False),
    ("Proficiency in English, Mandarin, or Cantonese.", False),
    ("Strong communication skills in English; Chinese is a plus.", False),
])
def test_hk_language_requirement(text, required):
    assert bool(language_required(text)) is required


def test_evidence_is_quoted():
    res = scan_text("Minimum 5 years of experience in data engineering.", HK, 2)
    assert res["reason"] == "too_senior"
    assert res["flags"]["too_senior"][0].startswith('"')


def test_jobsdb_stands_down_on_a_bot_challenge(monkeypatch):
    """One challenged request stops the source: no retries, no further searches."""
    from jobhunt import jobsdb

    calls = []

    class Resp:
        status_code = 403
        headers = {"Cf-Mitigated": "challenge"}
        text = "<html>challenge</html>"

    def fake_get(*a, **kw):
        calls.append(kw.get("params"))
        return Resp()

    monkeypatch.setattr(jobsdb.requests, "get", fake_get)
    monkeypatch.setattr(jobsdb.time, "sleep", lambda s: None)
    jobs = jobsdb.fetch({"classifications": ["6281"], "keywords": ["graduate", "trainee"]})
    assert jobs == []
    assert len(calls) == 1
    assert jobsdb.BLOCKED


def test_linkedin_details_stop_at_the_first_429(monkeypatch):
    """After LinkedIn rate-limits once, the run stops asking instead of retrying."""
    pytest.importorskip("jobspy.linkedin")
    from jobspy import linkedin as li_mod

    from jobhunt import jobspy_source as js

    calls = []

    def fake_details(self, job_id):
        calls.append(job_id)
        if len(calls) == 2:
            self.warnings.append(f"job {job_id}: response status code 429 (blocked: use a proxy)")
            return {}
        return {"description": f"text for {job_id}"}

    monkeypatch.setattr(li_mod.LinkedIn, "_fetch_details", fake_details)
    monkeypatch.setattr(js, "LI_MIN_GAP", 0.0)
    monkeypatch.setattr(js.random, "uniform", lambda a, b: 0.0)
    js.reset_linkedin_state()
    assert js.linkedin_description("li-1") == "text for 1"
    assert js.linkedin_description("li-2") == ""
    assert js.linkedin_description("li-3") == ""
    assert calls == ["1", "2"]
    js.reset_linkedin_state()


def test_unfetched_descriptions_are_kept_unscanned_not_stored(monkeypatch):
    from jobhunt import jdscan

    from .conftest import make_job
    monkeypatch.setattr(jdscan, "fetch_jd_text", lambda j: f"{j.title} at {j.company_name}. {j.location}.")
    stub, full = make_job(1, description=""), make_job(2)
    kept, dropped, details, unscanned = jdscan.enrich([stub, full], cfg={"jd_checks": list(US_CHECKS)})
    assert kept == [stub, full] and dropped == 0 and unscanned == 1
    assert stub.description == ""  # the title stub is never stored as the description


def test_briefing_marks_unscanned_jobs(jobhunt_root):
    from pathlib import Path

    from jobhunt import report
    from jobhunt.store import Store

    from .conftest import make_job
    s = Store(jobhunt_root / "data" / "jobs.db")
    s.upsert([make_job(20, title="Platform Engineer", description="")])
    s.db.close()
    text = Path(report.generate(jobhunt_root, {"jd_unscanned": 1, "drops": {}})).read_text(encoding="utf-8")
    block = text[text.index("Platform Engineer"):].split("###")[0]
    assert "not scanned" in block
    assert "1 job description(s) could not be fetched" in text


@pytest.mark.parametrize("text,drop", [
    ("Fluent English and Cantonese for client or vendor calls.", True),
    ("Excellent English and Cantonese, or Mandarin is a plus.", True),
    ("Requirements: three years of experience in Python.", True),
    ("Degree holder with 3 yrs experience in Java", True),
    ("Diploma holders with 4 years' experience, or degree holders with 2 years' experience.", False),
    ("No more than 5 years of full-time work experience", False),
    ("Fluent in English, Mandarin, or Cantonese.", False),
    ("Minimum 3 years of experience in Java.", True),
])
def test_hk_scan_edge_cases(text, drop):
    assert scan_text(text, HK, 2)["drop"] is drop


@pytest.mark.parametrize("text,drop", [
    ("A security clearance is not required for this role.", False),
    ("This role does not require a security clearance.", False),
    ("Active TS/SCI clearance required.", True),
])
def test_clearance_negation(text, drop):
    assert scan_text(text, US_CHECKS, 4)["drop"] is drop


def test_a_posting_full_of_angle_brackets_is_read_quickly():
    import time

    from jobhunt.jdfetch import _strip_html
    t = time.perf_counter()
    for text in ("<" * 200_000, "&lt;" * 200_000, "<p" * 100_000):
        _strip_html(text)
    assert time.perf_counter() - t < 5
    assert _strip_html('<div class="x">Python<br>and <b>SQL</b></div>') == "• Python • and SQL"
