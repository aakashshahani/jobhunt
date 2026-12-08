"""The free pre-ranker that orders the queue before Claude scores anything."""
import pytest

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
