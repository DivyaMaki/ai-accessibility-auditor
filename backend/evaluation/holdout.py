"""Collect and score the separate synthetic holdout without changing development results."""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from evaluation import gemini_eval
from evaluation.collect import collect_pages
from evaluation.metrics import evaluate, load_json

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TRUTH = HERE / "holdout_truth.json"
RESULTS = HERE / "holdout_results"


def collect(chromium=None):
    import scan
    from playwright.sync_api import sync_playwright

    if not scan.AXE_SCRIPT.exists():
        raise SystemExit("Install frontend dependencies to provide axe-core.")
    base = (ROOT / "frontend" / "public").as_uri()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True, executable_path=chromium, args=scan.launch_args()
        )
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        records = collect_pages(page, base, load_json(TRUTH), RESULTS,
                                scan.inspect_page, scan.capture_screenshot)
        version = page.evaluate("typeof axe !== 'undefined' ? axe.version : null")
        meta = {"collected_at": datetime.now(timezone.utc).isoformat(),
                "base_url": base, "axe_core_version": version,
                "chromium_version": browser.version, "viewport": "1440x900"}
        browser.close()
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "collected.json").write_text(
        json.dumps({"meta": meta, "pages": records}, indent=2), encoding="utf-8"
    )


def pages_for_model(collected):
    return [{"id": p["id"], "screenshot_path": RESULTS / p["screenshot"],
             "dom_context": p["dom_context"], "axe_findings": p["axe"]["violations"]}
            for p in collected["pages"] if p["screenshot"]]


def score():
    truth = load_json(TRUTH)
    collected = load_json(RESULTS / "collected.json")
    results = evaluate(truth, collected, gemini_eval.load_runs(RESULTS / "raw"))
    summaries = {key: value["summary"] for key, value in results.items()}
    lines = ["# Synthetic holdout results", "",
             f"{len(truth['pages'])} pages, "
             f"{sum(len(p['defects']) for p in truth['pages'])} planted defects.", "",
             "| Condition | Runs | Precision | Recall | F1 | False alarms |",
             "|---|---:|---:|---:|---:|---:|"]
    def percent(value):
        return "n/a" if value is None else f"{value * 100:.1f}%"
    for key, s in summaries.items():
        lines.append(f"| {key} | {s['runs']} | {percent(s['precision'])} | "
                     f"{percent(s['recall'])} | {percent(s['f1'])} | {s['fp']:.1f} |")
    lines += ["", "A is axe-core. B, C and C2 require explicit Gemini runs. "
              "D combines A and B. Missing model answers are excluded from model scores. "
              "These template-based pages do not establish real-world accuracy.", ""]
    (RESULTS / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    (RESULTS / "metrics.json").write_text(json.dumps(summaries, indent=2), encoding="utf-8")
    print("\n".join(lines))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["collect", "gemini", "score"])
    parser.add_argument("--chromium", help="Optional Chromium executable path")
    parser.add_argument("--conditions", default="C2")
    parser.add_argument("--runs", type=int, default=1)
    args = parser.parse_args()
    if args.command == "collect":
        collect(args.chromium)
    elif args.command == "score":
        score()
    else:
        pages = pages_for_model(load_json(RESULTS / "collected.json"))
        for condition in args.conditions.split(","):
            for run in range(1, args.runs + 1):
                gemini_eval.run_condition(condition.strip(), pages, run, 4, RESULTS / "raw")


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()
    main()
