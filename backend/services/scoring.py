"""
Accessibility scoring.

Page score = 100 - sum over violated rules of:
    severity_weight * (1 + ln(affected_element_count))

A rule that fails on many elements costs more than one that fails once, but
with diminishing returns so a single noisy rule cannot dominate the page.
Weights: Critical 10, High 6, Medium 3, Low 1. Score is clamped to 0-100.
The scan score is the mean of its page scores.

This is a transparent heuristic, not an official WCAG conformance level.
"""

import math

SEVERITY_WEIGHTS = {"Critical": 10, "High": 6, "Medium": 3, "Low": 1}

IMPACT_TO_SEVERITY = {
    "critical": "Critical",
    "serious": "High",
    "moderate": "Medium",
    "minor": "Low",
}

GRADE_BOUNDARIES = [(90, "A"), (80, "B"), (70, "C"), (60, "D")]


def grade_for(value):
    for boundary, grade in GRADE_BOUNDARIES:
        if value >= boundary:
            return grade
    return "F"


def _severity(violation):
    return violation.get("severity") or IMPACT_TO_SEVERITY.get(
        violation.get("impact"), "Low"
    )


def compute_page_score(page):
    penalty = 0.0

    for violation in page.get("accessibility", {}).get("violations", []):
        weight = SEVERITY_WEIGHTS.get(_severity(violation), 1)
        elements = max(len(violation.get("affectedElements", [])), 1)
        penalty += weight * (1 + math.log(elements))

    value = max(0, min(100, round(100 - penalty)))
    return {"value": value, "grade": grade_for(value)}


def compute_scan_score(pages):
    if not pages:
        return None

    values = [
        (page.get("score") or compute_page_score(page))["value"]
        for page in pages
    ]
    value = round(sum(values) / len(values))
    return {"value": value, "grade": grade_for(value)}


def compute_ai_status(pages):
    """completed | partial | failed | skipped | none"""
    if not pages:
        return "none"

    visions = [page.get("vision_ai", {}) for page in pages]
    done = [v for v in visions if v.get("status") == "completed"]

    if len(done) == len(visions):
        return "completed"
    if done:
        return "partial"
    if all(str(v.get("error", "")).startswith("Skipped") for v in visions):
        return "skipped"
    return "failed"
