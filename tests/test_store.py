"""The SQLite store: re-runs keep Claude's work, purge never deletes jobs you touched."""
from datetime import UTC, datetime, timedelta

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
