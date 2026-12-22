"""The SQLite store: re-runs keep Claude's work, purge never deletes jobs you touched."""
from datetime import UTC, datetime, timedelta
from pathlib import Path

import yaml

from jobhunt.store import Store

from .conftest import ROOT, make_job

CFG = yaml.safe_load((ROOT / "config" / "filters.yaml").read_text(encoding="utf-8"))


def test_rerun_keeps_fit_scores_and_status(tmp_path):
    s = Store(tmp_path / "jobs.db")
    j = make_job(1)
    s.upsert([j])
    s.db.execute("UPDATE jobs SET fit_score='88', resume_variant='AI', status='shortlisted' WHERE key=?", (j.key(),))
    s.db.commit()
    s.upsert([make_job(1)])  # the next pipeline run sees the same job, unscored
    got = s.fetch(status=None)[0]
    assert (got.fit_score, got.resume_variant, got.status) == (88, "AI", "shortlisted")


def test_purge_only_drops_untouched_stale_jobs(tmp_path):
    s = Store(tmp_path / "jobs.db")
    old = datetime.now(UTC) - timedelta(days=60)
    s.upsert([make_job(1, posted_at=old), make_job(2, posted_at=old), make_job(3, posted_at=old),
              make_job(4, posted_at=None), make_job(5, posted_at=datetime.now(UTC))])
    k = {i: make_job(i).key() for i in range(1, 6)}
    s.db.execute("UPDATE jobs SET status='applied' WHERE key=?", (k[2],))
    s.db.execute("UPDATE jobs SET fit_score='70' WHERE key=?", (k[3],))
    s.db.commit()
    assert s.purge(CFG) == 1  # only job 1: stale, new, unscored
    left = {j.key() for j in s.fetch(status=None)}
    assert left == {k[2], k[3], k[4], k[5]}


def test_ranking_uses_fit_then_prescore(tmp_path):
    s = Store(tmp_path / "jobs.db")
    a, b, c = make_job(1), make_job(2), make_job(3)
    a.prescore, b.prescore, c.prescore = 40, 90, 10
    s.upsert([a, b, c])
    s.db.execute("UPDATE jobs SET fit_score='95' WHERE key=?", (c.key(),))
    s.db.commit()
    assert [j.job_id for j in s.fetch(status=None)] == [c.job_id, b.job_id, a.job_id]


def test_funnel_counts_every_applied_outcome(tmp_path):
    s = Store(tmp_path / "jobs.db")
    s.upsert([make_job(i) for i in range(10)])
    for i, st in enumerate(["applied"] * 6 + ["interview", "offer", "rejected", "rejected"]):
        assert s.set_status(make_job(i).key(), st) == 1
    st = s.stats()
    # a rejection is an outcome of applying, not a response
    assert (st["applied_or_reached"], st["responses"], st["response_rate_pct"]) == (10, 2, 20)
    assert s.set_status("nope:nope:nope", "applied") == 0


def test_status_names_live_in_one_place():
    from typing import get_args

    from jobhunt import mcp_server, models
    assert get_args(mcp_server.Status) == models.STATUSES
    assert set(models.ACTIVE) | set(models.APPLIED) <= set(models.STATUSES)


def test_briefing_lists_shortlisted_jobs(jobhunt_root):
    from jobhunt import report
    s = Store(jobhunt_root / "data" / "jobs.db")
    key = s.fetch(status=None)[0]
    s.set_status(key.key(), "shortlisted")
    s.db.close()
    out = report.generate(jobhunt_root)
    assert key.title in Path(out).read_text(encoding="utf-8")


def test_get_finds_one_job_by_key(tmp_path):
    s = Store(tmp_path / "jobs.db")
    s.upsert([make_job(1), make_job(2)])
    assert s.get(make_job(2).key()).key() == make_job(2).key()
    assert s.get("no-such-key") is None
    plan = s.db.execute("EXPLAIN QUERY PLAN SELECT * FROM jobs WHERE key='x'").fetchone()[-1]
    assert "USING INDEX" in plan  # not a scan of the whole table


def test_an_employers_formula_stays_text_in_the_csv(tmp_path):
    import csv

    from jobhunt.models import Job
    s = Store(tmp_path / "j.db")
    s.upsert([Job(source="lever", company="x", company_name="+Plus", title='=HYPERLINK("http://evil.example","Apply")',
                  location="NY", url="https://x.example/1", job_id="1")])
    s.export_csv(tmp_path / "q.csv")
    row = next(csv.DictReader((tmp_path / "q.csv").open(encoding="utf-8")))
    assert row["title"].startswith("'=HYPERLINK") and row["company_name"] == "'+Plus"
    assert row["url"] == "https://x.example/1"


def test_a_broken_character_in_one_posting_does_not_stop_the_run(tmp_path):
    s = Store(tmp_path / "j.db")
    bad, good = make_job(1), make_job(2)
    bad.title, bad.description = "Engineer \ud800", "text \ud800"
    assert s.upsert([bad, good]) == 2 and s.upsert([bad, good]) == 0
    s.export_csv(tmp_path / "q.csv")
