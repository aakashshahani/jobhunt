"""The free pre-ranker that orders the queue before Claude scores anything."""
import pytest

from jobhunt import guard
from jobhunt.score import prescore

from .conftest import make_job


@pytest.mark.parametrize("title,low,high", [
    ("AI Engineer (Graduate)", 45, 100),
    ("Forward Deployed Engineer", 45, 100),
    ("Associate Solutions Architect", 35, 45),
    ("Software Engineer", 30, 40),
    ("Retail Trainee", 0, 15),          # "ai" inside a word is not AI
    ("Email Marketing Executive", 0, 15),
    ("Graduate Engineer (Civil/Structural)", 0, 0),
])
def test_title_families(title, low, high):
    assert low <= prescore(make_job(1, title=title, description="")) <= high


def test_java_only_roles_rank_lower_but_javascript_is_fine():
    java = make_job(1, title="Software Engineer", description="Spring Boot and Java services. " * 10)
    js = make_job(2, title="Software Engineer", description="React and javascript front ends. " * 10)
    assert prescore(java) < prescore(js)


def test_a_jd_with_no_tech_keywords_gets_no_coverage_bonus():
    from jobhunt import keywordgap
    jd = "We are a friendly team that values ownership, curiosity and clear writing. " * 8
    assert keywordgap.analyze(jd, "Python FastAPI")["jd_keyword_count"] == 0
    job = make_job(1, title="Software Engineer", description=jd)
    assert prescore(job, "Python FastAPI", entry=False) == prescore(make_job(1, title="Software Engineer",
                                                                            description=""), "", entry=False)


def test_common_words_are_not_technologies():
    from jobhunt import keywordgap
    jd = "Help the rest of the team react fast, go live, and express ideas; streams of work."
    assert keywordgap.analyze(jd, "")["missing"] == ["streaming"] or "streaming" not in keywordgap.VOCAB
    got = keywordgap.analyze("Build REST APIs in Go with React and Express.js.", "")["missing"]
    assert {"rest", "go", "react", "express"} <= set(got)
    assert not guard.check_terms("Built a service that freed the rest of the team", [], "")
