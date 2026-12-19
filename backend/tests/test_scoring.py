from services.scoring import (
    compute_ai_status, compute_page_score, compute_scan_score, grade_for,
)


def page(*violations):
    return {"accessibility": {"violations": list(violations)}}


def v(severity, elements=1):
    return {"severity": severity, "affectedElements": [{}] * elements}


def test_clean_page_scores_100():
    assert compute_page_score(page()) == {"value": 100, "grade": "A"}


def test_severity_ordering():
    critical = compute_page_score(page(v("Critical")))["value"]
    high = compute_page_score(page(v("High")))["value"]
    low = compute_page_score(page(v("Low")))["value"]
    assert critical < high < low < 100


def test_more_elements_cost_more_with_diminishing_returns():
    one = compute_page_score(page(v("High", 1)))["value"]
    five = compute_page_score(page(v("High", 5)))["value"]
    fifty = compute_page_score(page(v("High", 50)))["value"]
    assert one > five > fifty
    assert (one - five) > (five - fifty) / 5   # growth slows


def test_score_is_clamped_at_zero():
    assert compute_page_score(page(*[v("Critical", 20)] * 10))["value"] == 0


def test_falls_back_to_axe_impact_when_severity_missing():
    serious = {"impact": "serious", "affectedElements": [{}]}
    assert compute_page_score(page(serious))["value"] == 94   # weight 6


def test_grade_boundaries():
    assert [grade_for(x) for x in (100, 90, 89, 80, 70, 60, 59, 0)] == \
        ["A", "A", "B", "B", "C", "D", "F", "F"]


def test_scan_score_is_mean_of_pages():
    pages = [{"score": {"value": 100}}, {"score": {"value": 60}}]
    assert compute_scan_score(pages)["value"] == 80
    assert compute_scan_score([]) is None


def test_ai_status_variants():
    done = {"vision_ai": {"status": "completed"}}
    bad = {"vision_ai": {"status": "failed", "error": "503"}}
    skipped = {"vision_ai": {"status": "failed", "error": "Skipped (run with --no-ai)."}}
    assert compute_ai_status([done, done]) == "completed"
    assert compute_ai_status([done, bad]) == "partial"
    assert compute_ai_status([bad, bad]) == "failed"
    assert compute_ai_status([skipped, skipped]) == "skipped"
    assert compute_ai_status([]) == "none"
