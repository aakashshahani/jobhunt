"""The content library parser and the claim guard."""
import sys
from pathlib import Path

import pytest

from jobhunt import guard
from jobhunt.library import Bullet, Library, numbers_in, parse, slug, tex_to_text

REAL_MASTER = Path.home() / "OneDrive" / "Desktop" / "Aakash_Master_Resume_Prompt.txt"


def test_sections_and_ids(lib):
    assert [s.id for s in lib.sections] == ["cssai", "premium", "usf", "scholarlens", "pokersim"]
    assert [s.kind for s in lib.sections][:3] == ["experience"] * 3
    ids = [b.id for b in lib.bullets]
    assert len(ids) == len(set(ids)), "bullet ids must be unique"
    assert "premium.automation-impact" in ids


def test_retired_bullets_are_flagged(lib):
    b = lib.get("premium.reliability-data-quality")
    assert b.retired
    assert b not in lib.search(section="premium")
    assert b in lib.search(section="premium", include_retired=True)


def test_search_matches_all_words(lib):
    hits = lib.search("tally xml")
    assert [b.id for b in hits] == ["premium.automation-impact"]
    assert lib.search("tally kubernetes") == []


def test_numbers_are_normalised():
    assert numbers_in(r"\textbf{1{,}030} turns, \textbf{0.160} gain, \textbf{91\%}") == {"1030", "0.160", "91"}
    assert numbers_in(r"\textbf{$\sim$15{,}000+} rows") == {"15000"}
    # model names are not claims
    assert numbers_in("GPT-4.1, Gemini 2.5 Flash, Claude Sonnet 4.6 on a T4") == set()
    # but "the published CLAPE-SMB model" is a fine phrase
    assert not guard.check_phrases("within 0.034 MCC of the published CLAPE-SMB model")


def test_tex_to_text():
    assert tex_to_text(r"cut \textbf{5$\times$} at \textbf{90\%} \& more -- done") == "cut 5x at 90% & more - done"


def test_slug():
    assert slug("Automation / Impact -- flagship") == "automation-impact"
    assert slug("ML / Protein Language Models + LoRA (from the rebuild)") == "ml-protein-language-models-lora"


def test_parse_requires_markers():
    with pytest.raises(ValueError):
        parse("no library here")


@pytest.mark.parametrize("rewrite,ok", [
    ("Built a Python service posting about 15,000 transactions a month for a 5-person finance team", True),
    ("Built a Python service posting about 20,000 transactions a month", False),     # changed number
    ("Built a Python service with 99.9% uptime posting 15,000 transactions", False),  # new number
    ("Built a service replacing a 5-person finance team", False),                     # banned wording
])
def test_guard_numbers_and_wording(lib, rewrite, ok):
    v = guard.check_rewrite(rewrite, [lib.get("premium.automation-impact")])
    assert v.ok is ok, v.problems


def test_guard_allows_numbers_from_any_merged_source(lib):
    a, b = lib.get("cssai.industry-llm-eval-pipeline"), lib.get("cssai.industry-model-result-rigor")
    text = "Benchmarked 3 LLMs against 6 baselines across 2 tasks, reaching 0.79 macro-F1"
    assert not guard.check_rewrite(text, [a]).ok
    assert guard.check_rewrite(text, [a, b]).ok


def test_guard_rejects_retired_sources(lib):
    v = guard.check_rewrite("Hardened the pipeline against messy data", [lib.get("premium.reliability-data-quality")])
    assert not v.ok and any("retired" in p for p in v.problems)


@pytest.mark.parametrize("text", [
    "paper published in Computers in Human Behavior",
    "Hong Kong Permanent Resident",
    "within reach of the human ceiling",
    "re-scored on a leakage-free split",
    "AI/ML Engineer, CSSAI Lab",
    "built it — fast",
])
def test_banned_phrases(text):
    assert guard.check_phrases(text)


def test_guard_rejects_overlong_bullets(lib):
    v = guard.check_rewrite("word " * 80, [lib.get("premium.automation-impact")])
    assert any("too long" in p for p in v.problems)


@pytest.mark.skipif(not REAL_MASTER.exists(), reason="the real master prompt lives on Aakash's machine")
def test_real_library_parses_cleanly():
    real = Library.load(REAL_MASTER)
    assert {"cssai", "premium", "usf", "scholarlens", "pokersim", "tickforge"} <= {s.id for s in real.sections}
    assert len(real.bullets) > 60
    assert len({b.id for b in real.bullets}) == len(real.bullets)
    # the bullets the fact checker retired stay retired
    assert real.get("premium.reliability-data-quality").retired
    assert real.get("usf.deployment-serving").retired


@pytest.mark.parametrize("n,ok", [("0.79", True), ("0.8", True), ("0.80", False), ("0.788", True), ("0.78", False), ("20000", False)])
def test_rounded_numbers_need_a_more_precise_source(n, ok):
    assert guard.supported(n, {"0.788", "15000"}) is ok


@pytest.mark.parametrize("n,src", [("1", {"0.79"}), ("0.2", {"0.16"})])
def test_rounding_never_reaches_a_whole_number_or_drifts(n, src):
    assert not guard.supported(n, src)


@pytest.mark.parametrize("rewrite", [
    "Served 1 million users",                 # 0.79 must not round to 1
    "Scaled to 0.79 million requests a day",  # a magnitude makes it a new number
    "Doubled throughput for thousands of users",
    "Cut latency fifteen-fold to 15k SKUs",
])
def test_guard_blocks_disguised_numbers(rewrite):
    from jobhunt.library import Bullet
    src = Bullet("x.y", "x", "angle", "", r"reached \textbf{0.79} macro-F1 / \textbf{0.81} accuracy")
    assert not guard.check_rewrite(rewrite, [src]).ok


def test_magnitudes_and_word_multipliers_are_read():
    assert numbers_in("15k SKUs and 5 million rows") == {"15000", "5000000"}
    assert numbers_in("tripled recall") == {"3"}
    assert numbers_in("p50 64ms to 2.3ms, 28x") == {"64", "2.3", "28"}



@pytest.mark.parametrize("rewrite,problem", [
    ("Built a RAG platform on Kubernetes that flags contradictions", "kubernetes"),
    ("Led a team that built a RAG platform", "'led'"),
    ("Built a RAG platform used by production customers", "'production'"),
    ("Built a RAG platform with Google Vertex", "'Google'"),
    ("Built a RAG platform whose judge scores 0.80 macro-F1", "0.80"),
    ("Built a RAG platform over fifteen thousand papers", "15000"),
])
def test_guard_catches_claims_without_numbers(lib, rewrite, problem):
    v = guard.check_rewrite(rewrite, [lib.get("scholarlens.technical-depth")], "Python FastAPI pgvector")
    assert not v.ok and any(problem in p for p in v.problems), v.problems


def test_skills_block_counts_as_a_source(lib):
    src = [lib.get("scholarlens.technical-depth")]
    text = "Built a RAG platform in Python with FastAPI that flags contradictions"
    assert not guard.check_rewrite(text, src, "").ok or "fastapi" in src[0].text.lower()
    assert guard.check_rewrite(text, src, "Python, FastAPI").ok


_P = "premium.automation-impact"


@pytest.mark.parametrize("bid,old,new,word", [
    (_P, "~15,000+", "millions of", "million"),
    (_P, "~15,000+", "a million", "million"),
    (_P, "~15,000+", "hundreds of thousands of", "hundred"),
    ("scholarlens.performance-efficiency", "6 analyses", "dozens of analyses", "dozen"),
    ("scholarlens.performance-efficiency", "5x speedup", "sevenfold speedup", "sevenfold"),
    (_P, "finance team", "finance team, cutting errors by half", "half"),
    (_P, "finance team", "finance team, cutting time by an order of magnitude", "order of magnitude"),
])
def test_guard_rejects_quantity_words(lib, bid, old, new, word):
    src = lib.get(bid)
    v = guard.check_rewrite(src.text.replace(old, new), [src])
    assert not v.ok and any(word in p for p in v.problems), v.problems


def test_digits_before_a_magnitude_word_stay_a_number(lib):
    src = lib.get(_P)
    assert guard.check_rewrite(src.text.replace("~15,000+", "15 thousand"), [src]).ok


def test_guard_reads_leading_dot_and_x_prefixed_numbers(lib):
    r = lib.get("cssai.industry-model-result-rigor")
    assert not guard.check_rewrite(r.text.replace("0.79", ".95").replace("0.81", ".97"), [r]).ok
    s = lib.get("scholarlens.performance-efficiency")
    v = guard.check_rewrite(s.text.replace("5x speedup", "x50 speedup"), [s])
    assert not v.ok and any("50" in p for p in v.problems), v.problems
    assert numbers_in(".95 AUPRC") == {"0.95"}
    assert numbers_in("GPT-4.1, GPT-4o, ESM-2 650M on a T4") == {"650000000"}


def test_model_names_do_not_hide_counts(lib):
    src = lib.get("cssai.industry-llm-eval-pipeline")
    v = guard.check_rewrite(src.text.replace("benchmarking", "running Claude 20k-prompt batches, benchmarking"), [src])
    assert not v.ok and any("20000" in p for p in v.problems), v.problems
    assert numbers_in("Claude Sonnet 4.6, GPT-4.1, GPT-4o, GPT-4o-mini") == set()


@pytest.mark.parametrize("rewrite,word", [
    ("into Tally, used by customers.", "customers"),
    ("deployed to production. It auto-posted invoices into Tally", "production"),
    ("as a company-wide product-catalog sync into Tally", "company wide"),
    ("described in a peer-reviewed paper", "peer reviewed"),
    ("Managing a team, built a Python service into Tally", "managing"),
    ("into Tally while mentoring interns", "mentoring"),
    ("Spearheaded a Python service into Tally", "spearheaded"),
    ("a customer-facing Python service into Tally", "customer"),
    ("an end-to-end Python service into Tally", "end to end"),
    ("outperforming the old Python service into Tally", "outperforming"),
])
def test_guard_rejects_escalation_word_forms(lib, rewrite, word):
    src = lib.get("scholarlens.performance-efficiency")
    v = guard.check_rewrite(rewrite, [src], "Python Tally")
    assert not v.ok and any(f"'{word}'" in p for p in v.problems), v.problems


def test_escalation_words_in_the_source_stay_allowed(lib):
    src = lib.get(_P)
    assert guard.check_rewrite(src.text, [src]).ok
    assert guard.check_rewrite(src.text.replace("still running in production", "still in production use."), [src]).ok


@pytest.mark.parametrize("extra", [" for a 5​5-person team", " for a Ⅻ-person team", " in­to"])
def test_guard_rejects_invisible_and_odd_characters(lib, extra):
    src = lib.get(_P)
    v = guard.check_rewrite(src.text + extra, [src])
    assert not v.ok and any("character" in p for p in v.problems), v.problems


def test_characters_the_source_uses_stay_allowed():
    from jobhunt.library import Bullet
    src = Bullet("x.y", "x", "angle", "", "Cut latency 2018–2020 with caching")
    assert guard.check_rewrite("Cut latency 2018–2020 with caching", [src]).ok


def test_plain_to_tex_drops_control_characters():
    from jobhunt.resume import plain_to_tex
    assert plain_to_tex("a\x07b c") == "a b c"


def test_name_check_is_whole_word(lib):
    src = lib.get(_P)
    v = guard.check_rewrite(src.text.replace("Python service", "AI/ML Python service"), [src])
    assert not v.ok and any("'AI" in p for p in v.problems), v.problems
    assert not any("XML" in p for p in v.problems)


def test_first_word_is_checked_unless_it_reads_as_a_verb(lib):
    src = lib.get(_P)
    rest = src.text.split(" ", 2)[2]
    v = guard.check_rewrite("Stripe-integrated " + rest, [src])
    assert not v.ok and any("Stripe" in p for p in v.problems), v.problems
    for verb in ("Built", "Engineered", "Co-developed", "Over"):
        assert guard.check_rewrite(f"{verb} {rest}", [src]).ok, verb


@pytest.mark.parametrize("bid,extra", [
    (_P, " replacing a five-person finance team"),
    ("usf.ml-deep-learning", " on a leakage free split"),
    ("cssai.industry-model-result-rigor", " reaching the human-level ceiling"),
])
def test_banned_wording_variants(lib, bid, extra):
    src = lib.get(bid)
    v = guard.check_rewrite(src.text + extra, [src])
    assert not v.ok and any("banned wording" in p for p in v.problems), v.problems


def test_project_scoped_rules_only_apply_to_their_section():
    assert guard.check_phrases("backed by a 30-test suite", "premium")
    assert not guard.check_phrases("backed by a 30-test suite", "newsrec")
    assert guard.check_phrases("re-scored on a leakage-free split", "usf")
    assert not guard.check_phrases("on a leakage-free, time-ordered split", "fraudguard")
    # a whole page mixes sections: only the global rules run on it
    assert not guard.check_phrases("on a leakage-free split", page=True)
    assert guard.check_phrases("within reach of the human ceiling", page=True)


def test_skills_block_tools_pass_with_a_warning(lib):
    src = lib.get(_P)
    text = src.text.replace("Python service", "Python service on AWS with Docker")
    v = guard.check_rewrite(text, [src], "Python, AWS, Docker")
    assert v.ok, v.problems
    assert any("'aws'" in w for w in v.warnings) and any("'docker'" in w for w in v.warnings)
    # a tool another bullet of the same role uses is not worth a warning
    v = guard.check_rewrite(text, [src], "Python, AWS, Docker", section_text="Shipped it with Docker")
    assert not any("docker" in w for w in v.warnings) and any("'aws'" in w for w in v.warnings)
    assert not guard.check_rewrite(src.text, [src], "Python, AWS, Docker").warnings


def _source(tex):
    return Bullet(id="s", section="demo", angle="", remark="", tex=tex)


@pytest.mark.parametrize("rewrite,problem", [
    ("Cut p50 latency from 343 s to 2.3 ms", "343 is given in s"),
    ("Cut p99 latency from 343 ms to 2.3 ms", "'p99'"),
    ("Cut p50 latency from 2.3 ms to 343 ms", "reverses"),
    ("Raised p50 throughput from 343 to 2.3 ms", "throughput"),
    ("Cut p50 latency to 2.3 ms per user", "'per user'"),
    ("Cut p50 latency to 2.3 ms daily", "rate per day"),
])
def test_a_number_keeps_what_it_measures(rewrite, problem):
    v = guard.check_rewrite(rewrite, [_source(r"Cut p50 latency from \textbf{343 ms} to \textbf{2.3 ms}")])
    assert any(problem in p for p in v.problems), v.problems


@pytest.mark.parametrize("rewrite", [
    "Cut p50 latency from 343 to 2.3 ms",           # the unit is shared
    "Cut median latency from 343 milliseconds to 2.3ms",
    "Cut p50 latency to 2.3 ms",
])
def test_an_honest_way_to_write_the_same_measure_passes(rewrite):
    assert guard.check_rewrite(rewrite, [_source("Cut p50 latency from 343 ms to 2.3 ms")]).ok


def test_guard_eval_does_not_get_worse():
    """The published numbers in README and docs/adr/0001. Raise these when the rules improve."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals"))
    import guard_eval
    dev, fresh = guard_eval.rates(guard_eval.run("dev")), guard_eval.rates(guard_eval.run("fresh"))
    assert (dev["caught"], dev["overstated"], dev["wrongly_blocked"]) == (11, 11, 0)
    assert fresh["caught"] >= 18 and fresh["overstated"] == 24
    caveat = guard_eval.rates(guard_eval.run("caveat"))
    assert (caveat["caught"], caveat["overstated"], caveat["wrongly_blocked"]) == (8, 8, 0)
    assert fresh["wrongly_blocked"] <= 1 and fresh["honest"] == 16
