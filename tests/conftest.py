from __future__ import annotations

import shutil
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from jobhunt.library import Library  # noqa: E402
from jobhunt.models import Job  # noqa: E402
from jobhunt.store import Store  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE_MASTER = FIXTURES / "master_prompt_sample.txt"


@pytest.fixture(scope="session")
def master_text() -> str:
    return SAMPLE_MASTER.read_text(encoding="utf-8")


@pytest.fixture(scope="session")
def lib() -> Library:
    return Library.load(SAMPLE_MASTER)


def make_job(i: int, **kw) -> Job:
    base = dict(source="greenhouse", company=f"co{i}", company_name=f"Company {i}",
                title="Software Engineer, New Grad", location="Hong Kong",
                url=f"https://example.com/{i}", job_id=str(1000 + i),
                posted_at=datetime.now(UTC) - timedelta(days=i),
                description="We build Python services with FastAPI and PostgreSQL. " * 6)
    base.update(kw)
    return Job(**base)


@pytest.fixture
def jobhunt_root(tmp_path: Path) -> Path:
    """A throwaway job-hunt root: config copied from the repo, a seeded jobs.db."""
    (tmp_path / "config").mkdir()
    (tmp_path / "output").mkdir()
    shutil.copy(ROOT / "config" / "filters.yaml", tmp_path / "config" / "filters.yaml")
    shutil.copy(ROOT / "config" / "profile.example.md", tmp_path / "config" / "profile.md")
    store = Store(tmp_path / "data" / "jobs.db")
    store.upsert([
        make_job(0, title="AI Engineer (Graduate)", company_name="Alpha Labs",
                 description="Build LLM agents and RAG pipelines in Python. Docker, AWS. " * 5),
        make_job(1, title="Backend Engineer", company_name="Beta Bank",
                 description="Excellent written and spoken Chinese (Cantonese and Mandarin) is required. "
                             "Java and Spring services. " * 3),
        make_job(2, title="Data Engineer", company_name="Gamma",
                 description="Minimum 5 years of professional experience building Spark pipelines. " * 3),
        make_job(9, title="Software Engineer", company_name="Old Co"),
    ])
    store.db.close()
    return tmp_path
