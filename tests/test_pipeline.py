"""Cross-board de-duplication and the Hong Kong location check."""
import pytest
import yaml

from jobhunt import filters
from jobhunt.pipeline import _dedupe_cross_source

from .conftest import ROOT, make_job

HK = yaml.safe_load((ROOT / "config" / "filters.yaml").read_text(encoding="utf-8"))


def test_jobsdb_copy_beats_the_linkedin_copy():
    seek = make_job(1, source="jobspy:seek", company_name="Acme", title="AI Engineer", location="Hong Kong")
    li = make_job(2, source="jobspy:linkedin", company_name="Acme", title="AI Engineer", location="Hong Kong")
    assert [j.source for j in _dedupe_cross_source([li, seek])] == ["jobspy:seek"]


def test_a_posting_in_another_city_does_not_swallow_the_hk_one():
    sg = make_job(1, source="greenhouse", company_name="Acme", title="Software Engineer", location="Singapore")
    hk = make_job(2, source="jobspy:linkedin", company_name="Acme", title="Software Engineer", location="Hong Kong SAR")
    assert len(_dedupe_cross_source([sg, hk])) == 2


def test_hk_locations():
    def hk(loc, source="jobspy:linkedin"):
        return filters.is_hk(make_job(1, location=loc, source=source), HK)
    assert hk("Science Park, Tai Po District") and hk("Kwun Tong") and hk("Hong Kong SAR")
    assert not hk("Aberdeen, United Kingdom") and not hk("Cambridge Science Park, UK") and not hk("Singapore")
    assert hk("", source="jobspy:seek") and not hk("", source="jobspy:linkedin")


@pytest.fixture
def offline(jobhunt_root, monkeypatch):
    """pipeline.run with every network source stubbed out: returns (root, set_jobs)."""
    from jobhunt import ats, bigtech, pipeline, sheets
    (jobhunt_root / "config" / "companies.yaml").write_text("{}\n", encoding="utf-8")
    for var in ("APIFY_TOKEN", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("JOBHUNT_RESUME_HK", str(jobhunt_root / "missing.tex"))
    monkeypatch.setattr(sheets, "available", lambda: False)
    monkeypatch.setattr(bigtech, "fetch_all", lambda companies: [])
    state = {"jobs": [], "hook": None}

    def fake_ats(companies):
        if state["hook"]:
            state["hook"]()
        return list(state["jobs"])
    monkeypatch.setattr(ats, "fetch_all", fake_ats)
    return jobhunt_root, state, pipeline


def test_failed_sources_are_per_run_and_cover_every_fetcher(offline):
    from jobhunt import failures
    root, state, pipeline = offline
    failures.add("stale from an earlier run")
    state["hook"] = lambda: failures.add("jobspy:indeed/software engineer")
    s = pipeline.run(root)
    assert s["failed_sources"] == ["jobspy:indeed/software engineer"]


def test_ats_failures_reset_each_run_and_one_bad_board_is_isolated(monkeypatch):
    from jobhunt import ats
    ats.FAILED.append("https://boards-api.greenhouse.io/v1/boards/old/jobs?content=false")

    def fetch(token):
        if token == "bad":
            raise TypeError("'NoneType' object is not iterable")
        return [make_job(1)]
    monkeypatch.setattr(ats, "_FETCHERS", {"greenhouse": fetch})
    jobs = ats.fetch_all({"greenhouse": ["good", "bad"]})
    assert len(jobs) == 1
    assert ats.FAILED == ["greenhouse:bad (error)"]
    ats.fetch_all({"greenhouse": ["good"]})
    assert ats.FAILED == []


def test_jobspy_query_failures_are_reported(monkeypatch):
    import sys
    import types

    from jobhunt import failures, jobspy_source

    def boom(**kw):
        raise ConnectionError("reset")
    monkeypatch.setitem(sys.modules, "jobspy", types.SimpleNamespace(scrape_jobs=boom))
    monkeypatch.setattr(jobspy_source, "available", lambda: True)
    failures.reset()
    assert jobspy_source.fetch({"sites": ["indeed"], "queries": ["software engineer"]}) == []
    assert failures.items() == ["jobspy:indeed/software engineer"]


def test_dedupe_key_is_the_city_not_its_first_word():
    jobs = [make_job(1, source="greenhouse", company_name="Acme", title="SWE", location="San Francisco, CA"),
            make_job(2, source="jobspy:linkedin", company_name="Acme", title="SWE", location="San Jose, CA"),
            make_job(3, source="greenhouse", company_name="Acme", title="SWE", location="New York, NY"),
            make_job(4, source="jobspy:indeed", company_name="Acme", title="SWE", location="New Jersey")]
    assert len(_dedupe_cross_source(jobs)) == 4
    hk = [make_job(5, source="jobspy:seek", company_name="Acme", title="SWE",
                   location="Central and Western District, Hong Kong SAR"),
          make_job(6, source="jobspy:linkedin", company_name="Acme", title="SWE", location="Hong Kong, Hong Kong SAR")]
    assert [j.source for j in _dedupe_cross_source(hk)] == ["jobspy:seek"]


def test_a_locked_queue_csv_does_not_stop_the_briefing(offline, monkeypatch):
    from jobhunt.store import Store
    root, state, pipeline = offline
    state["jobs"] = [make_job(1)]

    def locked(self, path, only_status=None):
        raise PermissionError(13, "Permission denied", str(path))
    monkeypatch.setattr(Store, "export_csv", locked)
    pipeline.run(root)
    assert (root / "output" / "report.md").exists()


def test_the_free_path_never_imports_a_paid_client():
    import subprocess
    import sys
    code = ("import sys, jobhunt.pipeline, jobhunt.mcp_server; "
            "bad = [m for m in ('anthropic', 'jobhunt.llm', 'jobhunt.tailor') if m in sys.modules]; "
            "print(*bad); sys.exit(1 if bad else 0)")
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
