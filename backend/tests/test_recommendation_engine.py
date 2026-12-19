import json
from pathlib import Path

import pytest

from services.recommendation_engine import (
    generate_page_recommendations,
    generate_recommendation,
    generate_recommendations,
    wcag_from_tags,
)

REPORT = Path(__file__).resolve().parent.parent / "reports" / "scan_report.json"


def violation(rule_id="image-alt", **extra):
    base = {
        "id": rule_id,
        "impact": "critical",
        "help": "Images must have alternate text",
        "description": "desc",
        "helpUrl": "https://example.test/rule",
        "affectedElements": [{"html": "<img>", "target": ["img.hero"]}],
    }
    base.update(extra)
    return base


def test_curated_rule_uses_template():
    rec = generate_recommendation(violation("image-alt"))
    assert rec["source"] == "curated"
    assert rec["wcag"] == "WCAG 1.1.1"
    assert rec["affected_selectors"] == ["img.hero"]


def test_unknown_rule_gets_generic_recommendation():
    rec = generate_recommendation(
        violation("aria-valid-attr", tags=["wcag2a", "wcag412"])
    )
    assert rec["source"] == "generic"
    assert rec["wcag"] == "WCAG 4.1.2"
    assert "https://example.test/rule" in rec["recommendation"]


def test_generic_without_tags_is_not_mapped():
    assert generate_recommendation(violation("made-up"))["wcag"] == "Not mapped"


@pytest.mark.parametrize("tags,expected", [
    (["wcag111"], "WCAG 1.1.1"),
    (["wcag1410"], "WCAG 1.4.10"),
    (["wcag2a", "wcag21aa", "cat.color"], ""),
    (None, ""),
])
def test_wcag_from_tags(tags, expected):
    assert wcag_from_tags(tags) == expected


def test_no_violation_is_dropped():
    recs = generate_recommendations([violation("image-alt"), violation("zzz")])
    assert len(recs) == 2


def test_page_keeps_vision_result_separate_from_axe():
    page = {
        "url": "http://x/sample",
        "accessibility": {"violations": [violation()]},
        "vision_ai": {"status": "completed", "analysis": "text"},
    }
    result = generate_page_recommendations(page)
    assert result["total_recommendations"] == 1
    assert result["vision_ai_analysis"]["status"] == "completed"


@pytest.mark.skipif(not REPORT.exists(), reason="scan_report.json not present")
def test_regression_on_saved_report():
    pages = json.loads(REPORT.read_text(encoding="utf-8"))
    counts = [generate_page_recommendations(p)["total_recommendations"] for p in pages]
    assert counts == [4, 3, 3]
