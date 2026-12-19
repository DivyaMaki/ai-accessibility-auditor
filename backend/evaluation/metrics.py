"""
Scoring for the evaluation. Pure functions, no I/O, no network.

Terminology
  finding   : one reported problem on one page, reduced to a category key
  TP        : a planted defect whose category was reported on its page
  FN        : a planted defect that was not reported
  FP        : a reported finding whose category is not planted on that page
              (and has not been accepted as a genuine extra defect)
Axe-core rule ids are mapped onto the same category keys as Gemini's
categories (via the ground truth), so the tools are scored identically.
"""

import json
import math
from pathlib import Path

CONDITION_NAMES = {
    "A": "axe-core",
    "B": "Gemini, screenshot only",
    "C": "Gemini, screenshot + HTML + axe results",
    "C2": "Gemini, screenshot + richer HTML + axe results",
    "D": "axe-core + Gemini B (union)",
}


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def rule_to_category(truth):
    mapping = {}
    for page in truth["pages"]:
        for defect in page["defects"]:
            for rule in defect["axe_rules"]:
                mapping[rule] = defect["category"]
    return mapping


def wilson(successes, total, z=1.96):
    """95% Wilson score interval for a proportion (suits small samples)."""
    if total == 0:
        return None
    p = successes / total
    denominator = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denominator
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return (max(0.0, centre - half), min(1.0, centre + half))


# ---------- turning raw tool output into findings ----------

def axe_findings(collected, truth):
    mapping = rule_to_category(truth)
    result = {}

    for page in collected["pages"]:
        seen, findings = set(), []

        for violation in page["axe"]["violations"]:
            rule = violation["id"]
            key = mapping.get(rule, f"axe:{rule}")

            if key in seen:      # e.g. region + landmark-one-main are one defect
                continue

            seen.add(key)
            findings.append({"key": key, "label": rule, "source": "axe"})

        result[page["id"]] = findings

    return result


def gemini_findings(parsed_by_page):
    result = {}

    for page_id, items in parsed_by_page.items():
        seen, findings = set(), []

        for item in items:
            key = item.get("category") or "other"
            title = item.get("title", "")
            marker = (key, title if key == "other" else "")

            if marker in seen:
                continue

            seen.add(marker)
            findings.append({"key": key, "label": title, "source": "gemini"})

        result[page_id] = findings

    return result


def union_findings(first, second):
    result = {}

    for page_id in set(first) | set(second):
        seen, merged = set(), []

        for finding in first.get(page_id, []) + second.get(page_id, []):
            marker = (finding["key"], finding["label"] if finding["key"] == "other" else "")
            if marker in seen:
                continue
            seen.add(marker)
            merged.append(finding)

        result[page_id] = merged

    return result


# ---------- scoring ----------

def _ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def score(truth, findings, adjudicated=None, page_ids=None):
    """Score one condition (one run). page_ids limits scoring to answered pages."""

    accepted_pairs = {(a["page"], a["key"]) for a in (adjudicated or [])}

    tp = fn = fp = 0
    by_evidence = {"visual": [0, 0], "inferable": [0, 0], "code": [0, 0]}   # [detected, total]
    defects, unplanted, accepted = [], [], []
    clean_pages = clean_flagged = clean_findings = 0
    pages_scored = 0

    for page in truth["pages"]:
        pid = page["id"]

        if page_ids is not None and pid not in page_ids:
            continue

        pages_scored += 1
        found = findings.get(pid, [])
        keys = {finding["key"] for finding in found}
        planted = {defect["category"] for defect in page["defects"]}

        for defect in page["defects"]:
            hit = defect["category"] in keys
            tp += hit
            fn += not hit

            group = by_evidence[defect["evidence"]]
            group[1] += 1
            group[0] += hit

            defects.append({
                "page": pid,
                "defect": defect["id"],
                "category": defect["category"],
                "evidence": defect["evidence"],
                "detected": hit,
            })

        page_fp = 0

        for finding in found:
            if finding["key"] in planted:
                continue

            record = {"page": pid, "key": finding["key"], "label": finding["label"]}

            if (pid, finding["key"]) in accepted_pairs:
                accepted.append(record)
            else:
                fp += 1
                page_fp += 1
                unplanted.append(record)

        if not page["defects"]:
            clean_pages += 1
            clean_findings += page_fp
            clean_flagged += page_fp > 0

    precision = _ratio(tp, tp + fp)
    recall = _ratio(tp, tp + fn)
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision and recall else (0.0 if tp + fn and tp + fp else None)
    )

    return {
        "pages_scored": pages_scored,
        "tp": tp, "fn": fn, "fp": fp,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "recall_ci": wilson(tp, tp + fn),
        "precision_ci": wilson(tp, tp + fp),
        "recall_visual": _ratio(*by_evidence["visual"]),
        "recall_inferable": _ratio(*by_evidence["inferable"]),
        "recall_code": _ratio(*by_evidence["code"]),
        "by_evidence": by_evidence,
        "clean_pages": clean_pages,
        "clean_pages_flagged": clean_flagged,
        "clean_findings": clean_findings,
        "defects": defects,
        "unplanted": unplanted,
        "accepted": accepted,
    }


def _mean(values):
    values = [value for value in values if value is not None]
    return sum(values) / len(values) if values else None


def aggregate(runs):
    """Summarise several runs of one condition."""

    summary = {"runs": len(runs)}

    for field in ("precision", "recall", "f1", "recall_visual", "recall_inferable", "recall_code"):
        values = [run[field] for run in runs if run[field] is not None]
        summary[field] = _mean(values)
        summary[f"{field}_min"] = min(values) if values else None
        summary[f"{field}_max"] = max(values) if values else None

    for field in ("tp", "fn", "fp", "clean_findings", "clean_pages_flagged"):
        summary[field] = _mean([run[field] for run in runs])

    summary["clean_pages"] = runs[0]["clean_pages"] if runs else 0
    summary["recall_ci"] = runs[0]["recall_ci"] if len(runs) == 1 else None

    # in how many runs was each defect found?
    stability = {}
    for run in runs:
        for row in run["defects"]:
            entry = stability.setdefault(row["defect"], {
                "page": row["page"], "category": row["category"],
                "evidence": row["evidence"], "found_in": 0,
            })
            entry["found_in"] += row["detected"]
    summary["stability"] = stability

    return summary


def check_axe(truth, collected, adjudicated=None):
    """
    Regression check for CI (no Gemini, no network): does axe-core still behave
    as the answer key says?  Returns (problems, notices).
      problems : fail the build (an expected detection vanished, or axe reported
                 something unplanted, e.g. on a clean control page)
      notices  : worth reading but not failing (axe now catches something it was
                 expected to miss, which would change the project's claims)
    """
    expectation = {
        defect["id"]: defect["axe_expectation"]
        for page in truth["pages"] for defect in page["defects"]
    }
    result = score(truth, axe_findings(collected, truth), adjudicated)
    problems, notices = [], []

    for row in result["defects"]:
        expected = expectation[row["defect"]]
        if expected == "detect" and not row["detected"]:
            problems.append(f"axe-core no longer detects {row['defect']} on {row['page']}")
        if expected in ("none", "uncertain") and row["detected"]:
            notices.append(f"axe-core now detects {row['defect']} (expected: {expected})")

    for extra in result["unplanted"]:
        problems.append(f"unexpected axe finding '{extra['label']}' on {extra['page']}")

    return problems, notices


def evaluate(truth, collected, gemini_runs, adjudicated=None):
    """
    gemini_runs: {"B": [run, ...], "C": [run, ...]} where each run is
    {"parsed": {page_id: [finding dicts]}, "answered": [page ids]}.
    Returns {condition: {"runs": [score, ...], "summary": {...}}}.
    """

    axe = axe_findings(collected, truth)
    results = {"A": [score(truth, axe, adjudicated)]}

    for condition in ("B", "C", "C2"):
        for run in gemini_runs.get(condition, []):
            found = gemini_findings(run["parsed"])
            results.setdefault(condition, []).append(
                score(truth, found, adjudicated, set(run["answered"]))
            )

    for run in gemini_runs.get("B", []):
        combined = union_findings(axe, gemini_findings(run["parsed"]))
        results.setdefault("D", []).append(
            score(truth, combined, adjudicated, set(run["answered"]))
        )

    return {
        condition: {"runs": runs, "summary": aggregate(runs)}
        for condition, runs in results.items()
    }
