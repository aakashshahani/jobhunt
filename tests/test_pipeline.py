"""Cross-board de-duplication and the Hong Kong location check."""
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
