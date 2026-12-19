"""
Phase 6 verification. Run from the backend folder:

    python verify_scan.py

Checks the newest scan stored in MongoDB: every page has its own completed
Gemini analysis, recommendations match the axe-core violations, and no page
received another page's analysis.
"""

from database import scans_collection

scan = scans_collection.find_one(sort=[("scanned_at", -1)])

if scan is None:
    raise SystemExit("No scans found in MongoDB.")

print(f"Scan {scan['_id']}  ({scan.get('scanned_at')})")
print(f"Pages: {scan['total_pages']} | violations: {scan['total_violations']} "
      f"| passed: {scan.get('total_passed')}\n")

problems = []
analyses = []

for number, page in enumerate(scan["pages"], start=1):
    vision = page.get("vision_ai", {})
    recs = page.get("recommendations", {})
    violations = page.get("accessibility", {}).get("violationCount", 0)
    rec_count = recs.get("total_recommendations", 0)
    nested = recs.get("vision_ai_analysis", {})
    analysis = vision.get("analysis") or ""
    analyses.append(analysis)

    print(f"--- Page {number}: {page['url']}")
    print(f"screenshot: {page.get('screenshot')}")
    print(f"vision_ai.status: {vision.get('status')}")
    print(f"violations: {violations} | recommendations: {rec_count}")
    print(f"recommendations.vision_ai_analysis.status: {nested.get('status')}")
    print("analysis preview:", analysis[:250].replace("\n", " "), "...\n")

    if vision.get("status") != "completed":
        problems.append(f"Page {number}: vision_ai not completed "
                        f"({vision.get('error')})")
    if rec_count != violations:
        problems.append(f"Page {number}: {rec_count} recommendations "
                        f"but {violations} violation rules")
    if nested.get("status") != "completed":
        problems.append(f"Page {number}: recommendations hold no completed "
                        "Vision AI analysis (generated too early?)")

if len({a for a in analyses if a}) < len([a for a in analyses if a]):
    problems.append("Two pages have identical analysis text (mixed up?)")

print("=" * 50)
if problems:
    print("PROBLEMS FOUND:")
    for problem in problems:
        print(" -", problem)
else:
    print("ALL CHECKS PASSED. Phase 6 can be closed.")