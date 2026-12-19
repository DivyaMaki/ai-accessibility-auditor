import pytest

from evaluation import metrics
from evaluation.gemini_eval import PLANTED_CATEGORIES


def truth():
    return {"categories": ["alt", "head"], "pages": [
        {"id": "p1", "defects": [{"id": "d1", "category": "alt", "axe_rules": ["image-alt"],
                                   "evidence": "visual"}]},
        {"id": "p2", "defects": [{"id": "d2", "category": "head", "axe_rules": [],
                                   "evidence": "code"}]},
        {"id": "p3", "defects": []},
    ]}


def f(key, label=""):
    return {"key": key, "label": label or key, "source": "t"}


def test_perfect_score():
    s = metrics.score(truth(), {"p1": [f("alt")], "p2": [f("head")], "p3": []})
    assert (s["tp"], s["fn"], s["fp"]) == (2, 0, 0)
    assert s["precision"] == s["recall"] == s["f1"] == 1.0
    assert s["recall_visual"] == 1.0 and s["recall_code"] == 1.0 and s["recall_inferable"] is None


def test_misses_and_false_alarms_are_counted():
    s = metrics.score(truth(), {"p1": [f("alt"), f("low-contrast")], "p2": [], "p3": [f("alt")]})
    assert (s["tp"], s["fn"], s["fp"]) == (1, 1, 2)
    assert s["precision"] == pytest.approx(1 / 3)
    assert s["recall"] == 0.5
    assert s["f1"] == pytest.approx(0.4)
    assert s["recall_visual"] == 1.0 and s["recall_code"] == 0.0


def test_clean_page_false_alarms_are_tracked_separately():
    s = metrics.score(truth(), {"p3": [f("alt"), f("other", "x")]})
    assert s["clean_pages"] == 1 and s["clean_pages_flagged"] == 1 and s["clean_findings"] == 2


def test_finding_must_be_on_the_right_page():
    # the right category on the wrong page is a miss AND a false alarm
    s = metrics.score(truth(), {"p2": [f("alt")]})
    assert s["tp"] == 0 and s["fp"] == 1


def test_adjudicated_extras_are_not_false_alarms():
    s = metrics.score(truth(), {"p1": [f("alt"), f("low-contrast")]},
                      adjudicated=[{"page": "p1", "key": "low-contrast"}])
    assert s["fp"] == 0 and len(s["accepted"]) == 1


def test_scoring_can_be_limited_to_answered_pages():
    s = metrics.score(truth(), {"p1": [f("alt")]}, page_ids={"p1"})
    assert (s["tp"], s["fn"], s["pages_scored"]) == (1, 0, 1)


def test_no_findings_at_all():
    s = metrics.score(truth(), {})
    assert s["tp"] == 0 and s["fn"] == 2 and s["fp"] == 0
    assert s["precision"] is None and s["recall"] == 0 and s["f1"] is None


def test_findings_but_no_hits_gives_zero_f1():
    s = metrics.score(truth(), {"p3": [f("alt")]})
    assert s["precision"] == 0 and s["f1"] == 0.0


def test_wilson_interval():
    low, high = metrics.wilson(7, 10)
    assert low == pytest.approx(0.397, abs=0.002) and high == pytest.approx(0.892, abs=0.002)
    assert metrics.wilson(0, 0) is None
    low, high = metrics.wilson(10, 10)
    assert high == 1.0 and low > 0.65


def test_axe_rules_map_to_categories_and_duplicates_collapse():
    t = {"pages": [{"id": "p", "defects": [{"id": "d", "category": "missing-landmarks",
                    "axe_rules": ["region", "landmark-one-main"], "evidence": "code"}]}]}
    collected = {"pages": [{"id": "p", "axe": {"violations": [
        {"id": "region"}, {"id": "landmark-one-main"}, {"id": "some-new-rule"}]}}]}
    found = metrics.axe_findings(collected, t)["p"]
    assert [x["key"] for x in found] == ["missing-landmarks", "axe:some-new-rule"]


def test_gemini_findings_dedupe_but_keep_distinct_other():
    parsed = {"p": [{"category": "alt", "title": "a"}, {"category": "alt", "title": "b"},
                    {"category": "other", "title": "x"}, {"category": "other", "title": "y"}]}
    assert [x["key"] for x in metrics.gemini_findings(parsed)["p"]] == ["alt", "other", "other"]


def test_union_merges_without_duplicates():
    a = {"p": [f("alt")]}
    b = {"p": [f("alt"), f("head")], "q": [f("x")]}
    merged = metrics.union_findings(a, b)
    assert [x["key"] for x in merged["p"]] == ["alt", "head"] and "q" in merged


def test_evaluate_runs_all_conditions_and_tracks_stability():
    collected = {"pages": [
        {"id": "p1", "axe": {"violations": [{"id": "image-alt"}]}},
        {"id": "p2", "axe": {"violations": []}},
        {"id": "p3", "axe": {"violations": []}},
    ]}
    runs = {"B": [
        {"parsed": {"p1": [], "p2": [{"category": "head", "title": "t"}], "p3": []}, "answered": ["p1", "p2", "p3"]},
        {"parsed": {"p1": [], "p2": [], "p3": []}, "answered": ["p1", "p2", "p3"]},
    ]}
    result = metrics.evaluate(truth(), collected, runs)

    assert result["A"]["summary"]["recall"] == 0.5          # axe finds d1, not d2
    assert result["B"]["summary"]["runs"] == 2
    assert result["B"]["summary"]["stability"]["d2"]["found_in"] == 1
    assert result["D"]["runs"][0]["recall"] == 1.0           # union covers both
    assert result["D"]["runs"][1]["recall"] == 0.5
    assert "C" not in result


def test_gemini_taxonomy_covers_every_planted_category():
    real = metrics.load_json(__import__("pathlib").Path(__file__).resolve().parent.parent
                             / "evaluation" / "ground_truth.json")
    assert set(real["categories"]) == set(PLANTED_CATEGORIES)


def test_inferable_group_is_scored_separately():
    t = {"pages": [{"id": "p", "defects": [
        {"id": "a", "category": "x", "axe_rules": [], "evidence": "inferable"},
        {"id": "b", "category": "y", "axe_rules": [], "evidence": "inferable"}]}]}
    s = metrics.score(t, {"p": [{"key": "x", "label": "x", "source": "t"}]})
    assert s["recall_inferable"] == 0.5 and s["by_evidence"]["inferable"] == [1, 2]


def test_real_ground_truth_v2_labels_every_defect_with_an_evidence_type():
    from pathlib import Path
    real = metrics.load_json(Path(__file__).resolve().parent.parent / "evaluation" / "ground_truth.json")
    assert real["version"] == 2 and real["changelog"]
    defects = [d for p in real["pages"] for d in p["defects"]]
    assert {d["evidence"] for d in defects} == {"visual", "inferable", "code"}
    assert all("visible_in_screenshot" not in d for d in defects)
    # things a screenshot cannot show must never be labelled visual
    for d in defects:
        if d["category"] in {"missing-alt", "missing-lang", "missing-title", "heading-structure", "empty-link"}:
            assert d["evidence"] == "code", d["id"]


# ---------- CI gate ----------

def gate_truth():
    return {"categories": [], "pages": [
        {"id": "p1", "defects": [{"id": "d1", "category": "alt", "axe_rules": ["image-alt"],
                                   "axe_expectation": "detect", "evidence": "code"}]},
        {"id": "p2", "defects": [{"id": "d2", "category": "foc", "axe_rules": [],
                                   "axe_expectation": "none", "evidence": "code"},
                                  {"id": "d3", "category": "lab", "axe_rules": ["label"],
                                   "axe_expectation": "uncertain", "evidence": "inferable"}]},
        {"id": "p3", "defects": []},
    ]}


def axe_result(**by_page):
    return {"pages": [{"id": pid, "axe": {"violations": [{"id": r} for r in rules]}}
                      for pid, rules in by_page.items()]}


def test_check_passes_when_axe_behaves_as_documented():
    problems, notices = metrics.check_axe(gate_truth(), axe_result(p1=["image-alt"], p2=[], p3=[]))
    assert problems == [] and notices == []


def test_check_fails_when_an_expected_detection_disappears():
    problems, _ = metrics.check_axe(gate_truth(), axe_result(p1=[], p2=[], p3=[]))
    assert problems == ["axe-core no longer detects d1 on p1"]


def test_check_fails_on_unexpected_findings_including_clean_pages():
    problems, _ = metrics.check_axe(gate_truth(), axe_result(p1=["image-alt"], p2=[], p3=["region"]))
    assert len(problems) == 1 and "region" in problems[0] and "p3" in problems[0]


def test_check_only_notices_when_axe_newly_catches_a_documented_blind_spot():
    problems, notices = metrics.check_axe(gate_truth(), axe_result(p1=["image-alt"], p2=["label"], p3=[]))
    assert problems == [] and notices == ["axe-core now detects d3 (expected: uncertain)"]


def test_check_honours_adjudication():
    problems, _ = metrics.check_axe(gate_truth(), axe_result(p1=["image-alt", "color-contrast"], p2=[], p3=[]),
                                    adjudicated=[{"page": "p1", "key": "axe:color-contrast"}])
    assert problems == []


def test_the_real_answer_key_expects_nine_detections_and_two_uncertain():
    from pathlib import Path
    real = metrics.load_json(Path(__file__).resolve().parent.parent / "evaluation" / "ground_truth.json")
    expectations = [d["axe_expectation"] for p in real["pages"] for d in p["defects"]]
    assert expectations.count("detect") == 9 and expectations.count("uncertain") == 2
