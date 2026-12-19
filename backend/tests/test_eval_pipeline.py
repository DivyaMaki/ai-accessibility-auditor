import json

from evaluation import metrics
from evaluation.collect import collect_pages, record_from
from evaluation.report import build_report

TRUTH = {"categories": ["alt"], "pages": [
    {"id": "p1", "path": "/eval/p1.html", "defects": [
        {"id": "d1", "category": "alt", "axe_rules": ["image-alt"], "axe_expectation": "detect",
         "evidence": "visual", "description": "x"}]},
    {"id": "p2", "path": "/eval/p2.html", "defects": []},
]}


def fake_inspect(page, url):
    return {"url": url, "title": "T", "headings": [], "links": [], "images": [], "formFields": [],
            "accessibility": {"violations": [{"id": "image-alt"}] if url.endswith("p1.html") else [],
                              "violationCount": 1, "passedCount": 5, "incompleteCount": 0}}


def test_collect_pages_builds_records_with_the_product_helpers(tmp_path):
    seen = []
    records = collect_pages(
        object(), "http://x:1/", TRUTH, tmp_path,
        inspect=fake_inspect,
        capture=lambda page, path: seen.append(path.name) or True,
        log=lambda m: None,
    )
    assert [r["id"] for r in records] == ["p1", "p2"]
    assert records[0]["url"] == "http://x:1/eval/p1.html"
    assert records[0]["screenshot"] == "screenshots/p1.png" and seen == ["p1.png", "p2.png"]
    assert records[0]["axe"]["violations"] == [{"id": "image-alt"}]


def test_failed_screenshot_is_recorded_as_none(tmp_path):
    records = collect_pages(object(), "http://x", TRUTH, tmp_path, fake_inspect,
                            lambda page, path: False, log=lambda m: None)
    assert records[0]["screenshot"] is None


def test_record_from_keeps_only_what_the_evaluation_needs():
    record = record_from({"id": "p"}, fake_inspect(None, "u1"), "s.png")
    assert set(record) == {"id", "url", "screenshot", "dom_context", "axe"}


def evaluation(runs=1, with_gemini=True):
    collected = {"pages": [{"id": "p1", "axe": {"violations": [{"id": "image-alt"}]}},
                           {"id": "p2", "axe": {"violations": [{"id": "region"}]}}]}
    gemini = {}
    if with_gemini:
        run = {"parsed": {"p1": [{"category": "alt", "title": "t"}], "p2": [{"category": "other", "title": "odd"}]},
               "answered": ["p1", "p2"]}
        gemini = {"B": [run] * runs, "C": [run] * runs}
    return metrics.evaluate(TRUTH, collected, gemini)


def test_report_contains_every_section_and_the_numbers():
    meta = {"models": ["m1"], "batch_size": 4}
    report = build_report(meta, TRUTH, evaluation(), {
        "collected_at": "2026-12-09T00:00:00", "axe_core_version": "4.14", "chromium_version": "1",
        "viewport": "1440x900"})
    for heading in ("Overall results", "What each kind of defect needs", "False alarms on clean", "Per-defect detection",
                    "What each tool uniquely finds", "Unplanted findings to review", "Method and limitations"):
        assert heading in report
    assert "1 / 1" in report                      # defects found
    assert "| p2 | other | odd |" in report        # the false alarm is listed for adjudication


def test_report_shows_spread_for_multiple_runs():
    assert "[" in build_report({"models": [], "batch_size": 4}, TRUTH, evaluation(runs=3))


def test_report_works_with_axe_only():
    report = build_report({"models": [], "batch_size": 4}, TRUTH, evaluation(with_gemini=False))
    assert "axe-core" in report and "Gemini, screenshot only" not in report.split("## Visible")[0].split("| **A**")[-1]


def test_metrics_json_is_serialisable():
    json.dumps({c: v["summary"] for c, v in evaluation().items()}, default=list)


def test_report_has_evidence_groups_and_the_c_vs_c2_comparison():
    truth = {"categories": ["alt"], "pages": [
        {"id": "p1", "path": "/eval/p1.html", "defects": [
            {"id": "d1", "category": "alt", "axe_rules": [], "axe_expectation": "none",
             "evidence": "visual", "description": "x"}]},
        {"id": "p2", "path": "/eval/p2.html", "defects": []}]}
    collected = {"pages": [{"id": "p1", "axe": {"violations": []}}, {"id": "p2", "axe": {"violations": []}}]}
    runs = {"C": [{"parsed": {"p1": [], "p2": []}, "answered": ["p1", "p2"]}],
            "C2": [{"parsed": {"p1": [{"category": "alt", "title": "t"}], "p2": []}, "answered": ["p1", "p2"]}]}
    report = build_report({"models": ["m"], "batch_size": 4, "models_used": {"m": 2}}, truth,
                          metrics.evaluate(truth, collected, runs))
    assert "Visually determinable (1)" in report and "Code-only (0)" in report
    assert "## Does richer HTML context help? (C vs C2)" in report
    assert "`d1`: found in 0/1 runs with C, 1/1 with C2" in report
    assert "Batches answered by: m ×2" in report
    assert "post hoc" in report and "C2" in report
