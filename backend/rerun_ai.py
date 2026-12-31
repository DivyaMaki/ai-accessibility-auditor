"""
Re-run ONLY the failed Gemini Vision AI step on the most recent saved scan.

No crawling and no axe-core re-run: it reuses the screenshots and results
already stored, so a Gemini outage never costs you a scan.

    python rerun_ai.py            # latest scan
    python rerun_ai.py <scan_id>  # a specific scan
"""

import json
import sys
from pathlib import Path

from bson import ObjectId

from database import scans_collection
from services.recommendation_engine import generate_page_recommendations
from services.scoring import compute_ai_status
from services.vision_ai import analyze_screenshots, attach_vision_results

SCREENSHOT_DIR = Path(__file__).resolve().parent / "screenshots"


def build_vision_pages(pages, screenshot_dir=SCREENSHOT_DIR):
    """Rebuild the batch input for pages whose AI analysis did not complete."""

    vision_pages = []

    for page in pages:

        if page.get("vision_ai", {}).get("status") == "completed":
            continue

        if not page.get("screenshot"):
            continue

        vision_pages.append({
            "visual_measurements": page.get("visual_measurements", []),
            "screenshot_path": Path(screenshot_dir) / page["screenshot"],
            "page_url": page["url"],
            "dom_context": json.dumps({
                "title": page.get("title"),
                "headings": page.get("headings", []),
                "links": page.get("links", []),
                "images": page.get("images", []),
                "formFields": page.get("formFields", []),
                "buttons": page.get("buttons", []),
                "landmarks": page.get("landmarks", []),
                "lang": page.get("lang"),
            }, ensure_ascii=False),
            "axe_findings": page.get("accessibility", {}).get("violations", []),
        })

    return vision_pages


def main(scan_id=None):

    if scan_id:
        scan = scans_collection.find_one({"_id": ObjectId(scan_id)})
    else:
        scan = scans_collection.find_one(sort=[("scanned_at", -1)])

    if scan is None:
        print("No saved scans found. Run python scan.py first.")
        return

    try:
        _rerun(scan)
    finally:
        # Always clear the "AI running" marker the API may have set.
        scans_collection.update_one(
            {"_id": scan["_id"]}, {"$set": {"progress.phase": "done"}}
        )


def _rerun(scan):

    pages = scan["pages"]
    vision_pages = build_vision_pages(pages)

    if not vision_pages:
        print("Every page already has a completed AI analysis. Nothing to do.")
        return

    print(f"Scan {scan['_id']}: re-running Gemini on {len(vision_pages)} page(s)...")

    try:
        analyses = analyze_screenshots(vision_pages)
        error = None
    except (Exception, KeyboardInterrupt) as exc:
        analyses, error = {}, str(exc) or type(exc).__name__
        print("Gemini Vision AI failed again:", error)

    retry_urls = {item["page_url"] for item in vision_pages}
    retry_pages = [page for page in pages if page["url"] in retry_urls]

    attach_vision_results(retry_pages, analyses, error)

    for page in retry_pages:
        page["recommendations"] = generate_page_recommendations(page)

    scans_collection.update_one(
        {"_id": scan["_id"]},
        {"$set": {
            "pages": pages,
            "ai_status": compute_ai_status(pages),
            "progress": {"phase": "done", "pages_scanned": len(pages)},
        }},
    )

    done = sum(1 for p in pages if p["vision_ai"]["status"] == "completed")
    print(f"Saved. AI analysis completed for {done}/{len(pages)} page(s).")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
