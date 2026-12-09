"""Resume assembly from bullet ids, and (when LaTeX is installed) compilation."""
import pytest

from jobhunt.resume import ProjectPick, ResumeSpec, assemble, ats_check, build, pdflatex_path, plain_to_tex

GOOD = dict(
    experience={"cssai": ["cssai.industry-llm-eval-pipeline"],
                "premium": ["premium.automation-impact"],
                "usf": ["usf.ml-deep-learning"]},
    projects=[ProjectPick("pokersim", ["pokersim.ai-agents-tool-calling"]),
              ProjectPick("scholarlens", ["scholarlens.technical-depth"])],
)


def test_us_and_hk_headers(lib, master_text):
    us, p1 = assemble(lib, master_text, ResumeSpec(region="us", **GOOD))
    hk, p2 = assemble(lib, master_text, ResumeSpec(region="hk", **GOOD))
    assert not p1 and not p2
    assert "Right to work in HK" not in us and "Right to work in HK" in hk
    assert "(WhatsApp)" not in us and "(WhatsApp)" in hk
    assert "Spoken Languages" not in us and "Spoken Languages" in hk
    assert "Relevant Coursework" in us and "Relevant Coursework" not in hk


def test_chosen_bullets_and_project_order(lib, master_text):
    tex, problems = assemble(lib, master_text, ResumeSpec(**GOOD))
    assert not problems
    assert "BULLET_" not in tex
    assert lib.get("premium.automation-impact").tex in tex
    projects = tex[tex.index("\\section{Projects}"):]
    assert projects.index("PokerSim") < projects.index("ScholarLens"), "projects follow the spec's order"
    assert "TradePulse" not in projects, "unchosen projects are removed"


def test_problems_are_reported(lib, master_text):
    spec = ResumeSpec(experience={"cssai": ["cssai.nope"], "premium": ["premium.reliability-data-quality"], "usf": []},
                      projects=[ProjectPick("scholarlens", ["pokersim.ai-agents-tool-calling"]),
                                ProjectPick("ghost", [])])
    _, problems = assemble(lib, master_text, spec)
    joined = "\n".join(problems)
    assert "cssai.nope" in joined
    assert "retired" in joined
    assert "no bullets chosen for usf" in joined
    assert "does not belong to project scholarlens" in joined
    assert "'ghost'" in joined


def test_rewrites_are_guarded(lib, master_text):
    spec = ResumeSpec(**GOOD, rewrites={"premium.automation-impact": "Posted 20,000 transactions a month"})
    _, problems = assemble(lib, master_text, spec)
    assert any("20000" in p for p in problems)


def test_plain_to_tex_escapes_and_bolds():
    out = plain_to_tex("Cut p50 from 64 ms to 2.3 ms (28x) for 15,000 users, 91% coverage & $0 cost")
    assert r"\textbf{15{,}000}" in out and r"\textbf{91\%}" in out and r"\textbf{28x}" in out
    assert r"\&" in out and r"\$" in out


def test_ats_check_flags_missing_contact():
    warns = ats_check("EDUCATION\nTECHNICAL SKILLS\nEXPERIENCE\nPROJECTS\n", "hk")
    assert any("aakashshahani76@gmail.com" in w for w in warns)
    assert any("Right to work" in w for w in warns)
    assert ats_check("", "us") == ["pdftotext not found: text layer not checked"]


@pytest.mark.skipif(pdflatex_path() is None, reason="needs pdflatex")
def test_build_compiles_to_one_page(lib, master_text, tmp_path):
    res = build(lib, master_text, ResumeSpec(**GOOD), tmp_path, name="t")
    assert res.ok, res.problems
    assert res.pages == 1
    assert (tmp_path / "t.pdf").exists()
    assert not list(tmp_path.glob("t.aux"))


def test_merged_rewrites_may_use_every_source(lib, master_text):
    text = "Benchmarked 3 LLMs against 6 baselines across 2 tasks, reaching 0.79 macro-F1"
    alone = ResumeSpec(**GOOD, rewrites={"cssai.industry-llm-eval-pipeline": text})
    merged = ResumeSpec(**GOOD, rewrites={"cssai.industry-llm-eval-pipeline": text},
                        merged_from={"cssai.industry-llm-eval-pipeline": ["cssai.industry-model-result-rigor"]})
    assert any("0.79" in p for p in assemble(lib, master_text, alone)[1])
    assert not assemble(lib, master_text, merged)[1]


@pytest.mark.skipif(pdflatex_path() is None, reason="needs pdflatex")
def test_long_file_names_still_report_pages(lib, master_text, tmp_path):
    # TeX wraps "Output written on <name>.pdf (1 page" across lines for long names
    name = "Aakash_Shahani_EdvanceInternationalHoldingsLimited_Resume"
    res = build(lib, master_text, ResumeSpec(**GOOD), tmp_path, name=name)
    assert res.ok and res.pages == 1, res.problems


def test_versions_in_names_are_not_bolded():
    out = plain_to_tex("took GPT-4.1 to 0.79 with a 650M-parameter ESM-2 on a T4 in C++20")
    assert "GPT-4.1" in out and "ESM-2" in out and "T4" in out and "C++20" in out
    assert r"\textbf{0.79}" in out and r"\textbf{650M}" in out


def test_a_role_left_out_is_removed(lib, master_text):
    spec = ResumeSpec(region="hk", experience={"cssai": ["cssai.industry-llm-eval-pipeline"],
                                               "usf": ["usf.ml-deep-learning"]},
                      projects=GOOD["projects"])
    tex, problems = assemble(lib, master_text, spec)
    assert not problems, problems
    assert "Premium Toys" not in tex and "Software Engineering Intern" not in tex
    assert "Machine Learning Research Intern" in tex and "AI/ML Engineer" in tex


def test_unlinked_projects_show_no_link(lib, master_text):
    spec = ResumeSpec(**GOOD, unlinked=["scholarlens"])
    tex, problems = assemble(lib, master_text, spec)
    assert not problems
    projects = tex[tex.index("\\section{Projects}"):]
    assert "github.com/aakashshahani/ScholarLens" not in projects
    assert "github.com/aakashshahani/pokersim" in projects


@pytest.mark.parametrize("text", ["Ranked in the top-1% of 200 teams", "cut 30 % of calls", "100% coverage and 5% error", "% of jobs"])
def test_every_percent_is_escaped(text):
    import re as _re
    out = plain_to_tex(text)
    assert not _re.search(r"(?<!\\)%", out), out


def test_merges_stay_within_one_section(lib, master_text):
    spec = ResumeSpec(**GOOD, rewrites={"premium.automation-impact": "Built a service; 42 pairs"},
                      merged_from={"premium.automation-impact": ["scholarlens.technical-depth"]})
    _, problems = assemble(lib, master_text, spec)
    assert any("another section" in p for p in problems)


def test_banned_wording_is_caught_through_latex_markup(master_text):
    # a library bullet written in LaTeX: "replacing a \textbf{5}-person" must still match
    from jobhunt.library import Library, parse
    bad = master_text.replace(r"eliminating manual bookkeeping for a \textbf{5}-person finance team",
                              r"replacing a \textbf{5}-person finance team")
    assert bad != master_text
    lib2 = Library(*parse(bad))
    spec = ResumeSpec(**{**GOOD, "experience": {**GOOD["experience"], "premium": ["premium.automation-impact"]}})
    _, problems = assemble(lib2, bad, spec)
    assert any("replacing N people" in p for p in problems)


def test_scoped_banned_wording_is_checked_per_bullet(lib, master_text):
    spec = ResumeSpec(**GOOD, rewrites={"premium.automation-impact":
                                        "Built an unattended Python service into Tally with a 30-test suite"})
    _, problems = assemble(lib, master_text, spec)
    assert any("no test suite" in p for p in problems), problems


def test_experience_bullets_must_belong_to_their_role(lib, master_text):
    spec = ResumeSpec(experience={"cssai": ["premium.automation-impact", "scholarlens.performance-efficiency"],
                                  "premium": ["cssai.industry-model-result-rigor"],
                                  "bogus": ["usf.ml-deep-learning"]},
                      projects=GOOD["projects"])
    _, problems = assemble(lib, master_text, spec)
    assert any("premium.automation-impact does not belong to cssai" in p for p in problems), problems
    assert any("cssai.industry-model-result-rigor does not belong to premium" in p for p in problems)
    assert any("bogus" in p for p in problems)
    assert not assemble(lib, master_text, ResumeSpec(**GOOD))[1]


def test_skills_block_tools_in_a_rewrite_are_warned(lib, master_text):
    from jobhunt.resume import assemble
    warnings: list[str] = []
    spec = ResumeSpec(**GOOD, rewrites={"premium.automation-impact":
                                        "Built an unattended Python service on AWS that auto-posted transactions into Tally"})
    _, problems = assemble(lib, master_text, spec, warnings)
    assert not problems and any("'aws'" in w for w in warnings), (problems, warnings)


class _Run:
    def __init__(self, log):
        self.stdout = log.encode()


def _fake_latex(monkeypatch, behaviour):
    from jobhunt import resume
    monkeypatch.setattr(resume, "pdflatex_path", lambda: "pdflatex")
    monkeypatch.setattr(resume.subprocess, "run", behaviour)


def test_pdflatex_timeout_is_a_clear_problem(lib, master_text, tmp_path, monkeypatch):
    import subprocess

    def hang(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 180)
    _fake_latex(monkeypatch, hang)
    res = build(lib, master_text, ResumeSpec(**GOOD), tmp_path, name="t")
    assert not res.ok and any("timed out" in p for p in res.problems), res.problems


def test_latex_errors_fail_the_build_even_with_a_pdf(lib, master_text, tmp_path, monkeypatch):
    seen = []

    def broken(cmd, cwd=None, **kw):
        seen.append(cwd)
        return _Run("! Undefined control sequence.\nl.42 \foo\nOutput written on t.pdf (1 page, 100 bytes).")
    _fake_latex(monkeypatch, broken)
    res = build(lib, master_text, ResumeSpec(**GOOD), tmp_path / "out", name="t")
    assert not res.ok and any("Undefined control sequence" in p for p in res.problems), res.problems
    # compiled in a private temp dir, so two builds with the same name cannot overwrite each other
    assert seen and all(str(c) != str(tmp_path / "out") for c in seen)
    assert (tmp_path / "out" / "t.tex").exists()
