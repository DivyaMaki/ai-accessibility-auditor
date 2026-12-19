"""
Run the evaluation.  From the backend folder (venv active, frontend running):

    python -m evaluation.run_eval collect      # axe-core + screenshots (Chromium)
    python -m evaluation.run_eval gemini       # Gemini conditions B and C
    python -m evaluation.run_eval score        # offline: metrics + report
    python -m evaluation.run_eval check        # CI: collect, then verify axe-core vs the answer key
    python -m evaluation.run_eval all

Options:  --base-url  --conditions B,C,C2  --runs N  --batch-size N
Everything Gemini returns is cached under evaluation/results/raw, so an
outage or quota error never wastes finished work: run the same command again.
"""

import argparse
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

from evaluation import gemini_eval
from evaluation.metrics import check_axe, evaluate, load_json
from evaluation.report import build_report

HERE = Path(__file__).resolve().parent
TRUTH = HERE / "ground_truth.json"
ADJUDICATION = HERE / "adjudication.json"
RESULTS = HERE / "results"
RAW = RESULTS / "raw"


def load_collected():
    path = RESULTS / "collected.json"
    if not path.exists():
        raise SystemExit("No collected data yet. Run:  python -m evaluation.run_eval collect")
    return load_json(path)


def gemini_pages(collected):
    pages = []
    for record in collected["pages"]:
        if not record["screenshot"]:
            continue
        pages.append({
            "id": record["id"],
            "screenshot_path": RESULTS / record["screenshot"],
            "dom_context": record["dom_context"],
            "axe_findings": record["axe"]["violations"],
        })
    return pages


def cmd_collect(args):
    from evaluation.collect import collect
    print("Collecting axe-core results and screenshots...")
    collected = collect(args.base_url, load_json(TRUTH), RESULTS)
    print(f"Done: {len(collected['pages'])} pages -> {RESULTS / 'collected.json'}")


def cmd_gemini(args):
    pages = gemini_pages(load_collected())

    try:
        for condition in args.conditions.split(","):
            for run in range(1, args.runs + 1):
                gemini_eval.run_condition(condition.strip(), pages, run, args.batch_size, RAW)
    except gemini_eval.GeminiEvalError as error:
        print(f"\nStopped: {error}")
        print("Finished batches are saved. Run the same command again to resume.")
        sys.exit(1)

    print("Gemini runs complete.")


def cmd_score(args):
    truth = load_json(TRUTH)
    collected = load_collected()
    adjudicated = load_json(ADJUDICATION).get("accepted", [])

    evaluation = evaluate(truth, collected, gemini_eval.load_runs(RAW), adjudicated)

    meta = {"models": gemini_eval._model_chain(), "batch_size": args.batch_size,
            "models_used": gemini_eval.models_used(RAW)}
    report = build_report(meta, truth, evaluation, collected["meta"])

    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "REPORT.md").write_text(report, encoding="utf-8")
    (RESULTS / "metrics.json").write_text(
        json.dumps({c: v["summary"] for c, v in evaluation.items()}, indent=2, default=list),
        encoding="utf-8",
    )

    print(report)
    print(f"\nSaved: {RESULTS / 'REPORT.md'}")


def cmd_check(args):
    """Deterministic CI gate: needs Chromium and the frontend, never Gemini."""
    cmd_collect(args)
    problems, notices = check_axe(
        load_json(TRUTH), load_collected(), load_json(ADJUDICATION).get("accepted", [])
    )

    for notice in notices:
        print("NOTICE:", notice)

    if problems:
        for problem in problems:
            print("FAIL:", problem)
        sys.exit(1)

    print("OK: axe-core still matches the answer key.")


def main(argv=None):
    load_dotenv()
    parser = argparse.ArgumentParser(description="Accessibility auditor evaluation")
    parser.add_argument("command", choices=["collect", "gemini", "score", "check", "all"])
    parser.add_argument("--base-url", default="http://localhost:5173")
    parser.add_argument("--conditions", default="B,C")
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--batch-size", type=int, default=4)
    args = parser.parse_args(argv)

    if args.command == "check":
        cmd_check(args)
        return

    if args.command in ("collect", "all"):
        cmd_collect(args)
    if args.command in ("gemini", "all"):
        cmd_gemini(args)
    if args.command in ("score", "all"):
        cmd_score(args)


if __name__ == "__main__":
    main()
