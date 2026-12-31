
import json
import os
import struct
import sys
from pathlib import Path
from urllib.parse import urldefrag, urlparse
from database import complete_scan, create_scan, fail_scan, set_progress
from services.vision_ai import analyze_screenshots, attach_vision_results
from services.recommendation_engine import generate_page_recommendations
from services.keyboard_audit import audit_keyboard
from services.visual_measurements import collect_measurements
from playwright.sync_api import sync_playwright


# -------------------------------
# CONFIGURATION
# -------------------------------

START_URL = "http://localhost:5173/sample"
MAX_PAGES = 10

BASE_DIR = Path(__file__).resolve().parent

REPORT_DIR = BASE_DIR / "reports"
SCREENSHOT_DIR = BASE_DIR / "screenshots"

# Locally axe-core comes from the frontend's node_modules; Docker images
# point AXE_SCRIPT_PATH at a copy baked into the image.
AXE_SCRIPT = Path(os.getenv("AXE_SCRIPT_PATH") or (
    BASE_DIR.parent
    / "frontend"
    / "node_modules"
    / "axe-core"
    / "axe.min.js"
))


def launch_args():
    """Containers run Chromium as a non-root user without kernel sandbox support."""
    if os.getenv("CHROMIUM_NO_SANDBOX", "").strip().lower() in ("1", "true", "yes"):
        return ["--no-sandbox", "--disable-dev-shm-usage"]
    return []

REPORT_DIR.mkdir(exist_ok=True)
SCREENSHOT_DIR.mkdir(exist_ok=True)


# -------------------------------
# SEVERITY MAPPING
# -------------------------------

SEVERITY_LEVELS = {
    "critical": "Critical",
    "serious": "High",
    "moderate": "Medium",
    "minor": "Low"
}


# -------------------------------
# ACCESSIBILITY ANALYSIS
# -------------------------------

def analyze_accessibility(page):

    # Inject axe-core into the current webpage
    page.add_script_tag(path=str(AXE_SCRIPT))

    # Execute axe-core accessibility checks
    results = page.evaluate("""
        async () => {

            const results = await axe.run(document);

            return {

                violations: results.violations.map(rule => ({

                    id: rule.id,

                    impact: rule.impact,

                    description: rule.description,

                    help: rule.help,

                    helpUrl: rule.helpUrl,

                    tags: rule.tags,

                    affectedElements: rule.nodes.map(node => ({

                        html: node.html,

                        target: node.target,

                        failureSummary: node.failureSummary

                    }))

                })),

                violationCount: results.violations.length,

                passedCount: results.passes.length,

                incompleteCount: results.incomplete.length

            };

        }
    """)

    # Convert axe-core impact into our severity format
    for violation in results["violations"]:

        impact = violation["impact"]

        violation["severity"] = SEVERITY_LEVELS.get(
            impact,
            "Unknown"
        )

    return results


# -------------------------------
# PAGE INSPECTION
# -------------------------------

# -------------------------------
# PAGE INSPECTION
# -------------------------------

# Runs inside the browser. Extra fields (lang, buttons, landmarks, field
# labels) were added after the evaluation showed the AI lacked that context.
PAGE_INFO_SCRIPT = """
        () => {

            const text = element => (element.innerText || "").trim();

            const headings = Array.from(
                document.querySelectorAll("h1, h2, h3, h4, h5, h6")
            ).map(element => ({
                tag: element.tagName,
                text: text(element)
            }));

            const links = Array.from(
                document.querySelectorAll("a[href]")
            ).map(element => ({
                text: text(element),
                href: element.href
            }));

            const images = Array.from(
                document.querySelectorAll("img")
            ).map(element => ({
                src: element.src,
                alt: element.getAttribute("alt")
            }));

            const formFields = Array.from(
                document.querySelectorAll("input, textarea, select")
            ).map(element => ({
                tag: element.tagName,
                type: element.type || null,
                placeholder: element.getAttribute("placeholder"),
                id: element.id,
                ariaLabel: element.getAttribute("aria-label"),
                labels: Array.from(element.labels || []).map(text)
            }));

            const buttons = Array.from(
                document.querySelectorAll(
                    'button, [role="button"], input[type="button"], ' +
                    'input[type="submit"], input[type="reset"]'
                )
            ).map(element => ({
                tag: element.tagName,
                text: text(element) || (element.value || "").trim(),
                ariaLabel: element.getAttribute("aria-label"),
                title: element.getAttribute("title")
            }));

            const landmarks = Array.from(
                document.querySelectorAll(
                    'header, nav, main, footer, aside, [role="banner"], ' +
                    '[role="navigation"], [role="main"], [role="contentinfo"], ' +
                    '[role="complementary"], [role="search"], [role="region"]'
                )
            ).map(element => ({
                tag: element.tagName.toLowerCase(),
                role: element.getAttribute("role"),
                ariaLabel: element.getAttribute("aria-label")
            }));

            return {
                title: document.title,
                lang: document.documentElement.getAttribute("lang"),
                headings,
                links,
                images,
                formFields,
                buttons,
                landmarks
            };
        }
"""


def inspect_page(page, url):

    page.goto(url, wait_until="domcontentloaded")

    page.wait_for_timeout(500)

    # Collect webpage information
    data = page.evaluate(PAGE_INFO_SCRIPT)

    # Run accessibility analysis
    accessibility_results = analyze_accessibility(page)

    data["url"] = url

    data["accessibility"] = accessibility_results

    return data


# -------------------------------
# SCREENSHOT CAPTURE (with fallbacks)
# -------------------------------

MAX_CAPTURE_HEIGHT = 6000


def capture_screenshot(page, path, metadata=None):
    """
    Save a screenshot, trying progressively safer options.
    Returns True if one succeeded. A failure never loses the page's
    axe-core results.
    """

    try:
        height = page.evaluate("document.documentElement.scrollHeight")
    except Exception:
        height = MAX_CAPTURE_HEIGHT

    attempts = [
        ("full page", {"full_page": True}),
        ("height-capped full page", {
            "full_page": True,
            "clip": {
                "x": 0, "y": 0, "width": 1440,
                "height": min(height, MAX_CAPTURE_HEIGHT)
            }
        }),
        ("viewport only", {"full_page": False}),
    ]

    for label, options in attempts:
        try:
            page.screenshot(path=str(path), **options)
            if metadata is not None:
                # PNG dimensions describe the actual capture, including fallbacks.
                try:
                    with Path(path).open("rb") as image:
                        header = image.read(24)
                    if header[:8] == b"\x89PNG\r\n\x1a\n":
                        width, height = struct.unpack(">II", header[16:24])
                        origin = {"x": 0, "y": 0}
                        if label == "viewport only":
                            origin = page.evaluate("() => ({x: window.scrollX, y: window.scrollY})")
                        metadata.update(width=width, height=height, origin=origin)
                except Exception:
                    pass  # Keep the screenshot even if dimensions are unavailable.
            if label != "full page":
                print(f"Screenshot captured using fallback: {label}")
            return True
        except Exception as error:
            first_line = str(error).splitlines()[0] if str(error) else type(error).__name__
            print(f"Screenshot attempt '{label}' failed: {first_line}")

    return False


def collect_screenshot_bounds(page, violations):
    """Attach document coordinates for simple axe targets to their affected elements.

    Nested frame and shadow targets need separate coordinate handling and are skipped.
    """
    targets = []
    elements = []
    for violation in violations:
        for element in violation.get("affectedElements", []):
            target = element.get("target", [])
            if len(target) == 1 and isinstance(target[0], str):
                targets.append(target[0])
                elements.append(element)
    if not targets:
        return
    try:
        bounds = page.evaluate("""selectors => selectors.map(selector => {
            try {
                const element = document.querySelector(selector);
                if (!element) return null;
                const rect = element.getBoundingClientRect();
                if (!rect.width || !rect.height) return null;
                return {x: rect.left + window.scrollX, y: rect.top + window.scrollY,
                    width: rect.width, height: rect.height};
            } catch { return null; }
        })""", targets)
        for element, rect in zip(elements, bounds):
            if rect:
                element["screenshot_bounds"] = rect
    except Exception:
        # A changing page can invalidate targets. The audit remains usable.
        return


# -------------------------------
# WEBSITE SCANNER
# -------------------------------

def _scan(start_url, skip_vision, max_pages, scan_id):

    if not AXE_SCRIPT.exists():
        raise FileNotFoundError(
            f"axe-core not found at: {AXE_SCRIPT}. "
            "Run 'npm install axe-core' inside frontend."
        )

    # Each scan keeps its own screenshots: screenshots/<scan_id>/page_N.png
    shots_folder = str(scan_id)
    (SCREENSHOT_DIR / shots_folder).mkdir(parents=True, exist_ok=True)

    set_progress(scan_id, "crawling", 0)

    visited = set()

    queue = [start_url]

    results = []

    vision_pages = []

    start_origin = urlparse(start_url).netloc

    with sync_playwright() as playwright:

        browser = playwright.chromium.launch(
            headless=True,
            args=launch_args()
        )

        page = browser.new_page(
            viewport={
                "width": 1440,
                "height": 900
            }
        )

        while queue and len(visited) < max_pages:

            current_url = urldefrag(queue.pop(0))[0]

            if current_url in visited:
                continue

            if urlparse(current_url).netloc != start_origin:
                continue

            visited.add(current_url)

            print(f"\nScanning: {current_url}")

            try:

                data = inspect_page(page, current_url)
                data["visual_measurements"] = collect_measurements(page)
                # data["recommendations"] = generate_page_recommendations(data)

                screenshot_name = (
                    f"{shots_folder}/page_{len(results) + 1}.png"
                )

                screenshot_metadata = {}
                captured = capture_screenshot(
                    page, SCREENSHOT_DIR / screenshot_name, screenshot_metadata
                )

                data["screenshot"] = screenshot_name if captured else None
                if captured and screenshot_metadata:
                    data["screenshot_metadata"] = screenshot_metadata
                    collect_screenshot_bounds(page, data["accessibility"]["violations"])

                data["keyboard_audit"] = audit_keyboard(page)

                # Collect context for the single batch Gemini request
                # that runs after crawling finishes.
                vision_entry = {
                    "visual_measurements": data["visual_measurements"],
                    "screenshot_path": SCREENSHOT_DIR / screenshot_name,
                    "page_url": current_url,
                    "dom_context": json.dumps({
                        "title": data["title"],
                        "headings": data["headings"],
                        "links": data["links"],
                        "images": data["images"],
                        "formFields": data["formFields"],
                        "buttons": data.get("buttons", []),
                        "landmarks": data.get("landmarks", []),
                        "lang": data.get("lang")
                    }, ensure_ascii=False),
                    "axe_findings": data["accessibility"]["violations"]
                }

                if captured:
                    vision_pages.append(vision_entry)
                else:
                    print("WARNING: no screenshot captured; "
                          "axe-core results are kept, AI skipped for this page.")

                results.append(data)
                set_progress(scan_id, "crawling", len(results))

                print(
                    "Accessibility violations:",
                    data["accessibility"]["violationCount"]
                )

                # Discover other pages
                for link in data["links"]:

                    next_url = urldefrag(link["href"])[0]

                    if (
                        urlparse(next_url).netloc == start_origin
                        and next_url not in visited
                        and next_url not in queue
                    ):

                        queue.append(next_url)

            except Exception as error:

                print(
                    f"Error scanning {current_url}: {error}"
                )

        browser.close()

    if not results:
        print("\nNo pages were scanned. Nothing to save.")
        fail_scan(scan_id, "No pages could be scanned. Is the URL reachable?")
        return None

    # -------------------------------
    # GEMINI VISION AI (ONE REQUEST)
    # -------------------------------

    set_progress(scan_id, "ai", len(results))

    analyses = {}
    batch_error = None

    if skip_vision:
        batch_error = "Skipped (run with --no-ai)."
        print("\nSkipping Gemini Vision AI (--no-ai).")
    else:
        print(f"\nRunning Gemini Vision AI on {len(results)} page(s) in one request...")

        try:
            analyses = analyze_screenshots(vision_pages)
            print("Gemini Vision AI analysis completed!")

        except (Exception, KeyboardInterrupt) as error:
            # axe-core results are always kept, even if Gemini fails
            # or the user presses Ctrl+C during the AI step.
            batch_error = str(error) or type(error).__name__
            print("Gemini Vision AI failed:", batch_error)
            print("Re-run only the AI step later with:  python rerun_ai.py")

    attach_vision_results(results, analyses, batch_error)

    # Recommendations are generated AFTER Vision AI is attached
    for page_data in results:
        page_data["recommendations"] = generate_page_recommendations(page_data)

    # Save the complete report
    report_path = REPORT_DIR / "scan_report.json"

    with open(
        report_path,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            results,
            file,
            indent=4
        )

    # Calculate overall statistics
    total_violations = sum(
        page["accessibility"]["violationCount"]
        for page in results
    )

    total_passed = sum(
        page["accessibility"]["passedCount"]
        for page in results
    )

    # -------------------------------
    # SAVE SCAN RESULTS TO MONGODB
    # -------------------------------

    complete_scan(scan_id, results)

    print("\n========== ACCESSIBILITY SCAN SUMMARY ==========")

    print(f"Pages scanned: {len(results)}")

    print(f"Total violation rules across pages: {total_violations}")

    print(f"Total passed rule checks across pages: {total_passed}")

    print(f"Report saved: {report_path}")

    print(f"Screenshots saved: {SCREENSHOT_DIR}")

    return scan_id


# -------------------------------
# PUBLIC ENTRY POINT
# -------------------------------

def scan_website(start_url, skip_vision=False, max_pages=MAX_PAGES, scan_id=None):
    """
    Scan a website and save the results. Creates the scan record first (or
    reuses scan_id when the API already created it) and always leaves it in
    a final state: completed or failed.
    """

    if scan_id is None:
        scan_id = create_scan(start_url, {
            "skip_ai": skip_vision, "max_pages": max_pages
        })

    try:
        return _scan(start_url, skip_vision, max_pages, scan_id)

    except BaseException as error:
        fail_scan(scan_id, str(error) or type(error).__name__)
        raise


# -------------------------------
# MAIN
# -------------------------------

if __name__ == "__main__":

    if not AXE_SCRIPT.exists():

        raise FileNotFoundError(
            f"axe-core not found at: {AXE_SCRIPT}. "
            "Run 'npm install axe-core' inside frontend."
        )

    scan_website(START_URL, skip_vision="--no-ai" in sys.argv)
