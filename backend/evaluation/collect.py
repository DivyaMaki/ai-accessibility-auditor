"""
Collect axe-core results, screenshots and HTML context for every evaluation
page, using the SAME inspection and screenshot code the product uses (scan.py).
Needs the frontend dev server running:  npm run dev
"""

import json
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


def server_reachable(url):
    try:
        urllib.request.urlopen(url, timeout=5).close()
        return True
    except (urllib.error.URLError, OSError, ValueError):
        return False


def record_from(entry, data, screenshot):
    accessibility = data["accessibility"]

    return {
        "id": entry["id"],
        "url": data["url"],
        "screenshot": screenshot,
        "dom_context": {
            "title": data.get("title"),
            "lang": data.get("lang"),
            "headings": data.get("headings", []),
            "links": data.get("links", []),
            "images": data.get("images", []),
            "formFields": data.get("formFields", []),
            "buttons": data.get("buttons", []),
            "landmarks": data.get("landmarks", []),
        },
        "axe": {
            "violations": accessibility["violations"],
            "violationCount": accessibility.get("violationCount", len(accessibility["violations"])),
            "passedCount": accessibility.get("passedCount", 0),
            "incompleteCount": accessibility.get("incompleteCount", 0),
        },
    }


def collect_pages(page, base_url, truth, out_dir, inspect, capture, log=print):
    shots = Path(out_dir) / "screenshots"
    shots.mkdir(parents=True, exist_ok=True)
    records = []

    for entry in truth["pages"]:
        url = base_url.rstrip("/") + entry["path"]
        log(f"  {entry['id']}")

        data = inspect(page, url)
        screenshot_file = shots / f"{entry['id']}.png"
        captured = capture(page, screenshot_file)

        records.append(record_from(
            entry, data,
            f"screenshots/{entry['id']}.png" if captured else None,
        ))

    return records


def collect(base_url, truth, out_dir, log=print):
    import scan                                   # the product's own scanner
    from playwright.sync_api import sync_playwright

    probe = base_url.rstrip("/") + "/eval/index.html"
    if not server_reachable(probe):
        raise SystemExit(
            f"Cannot reach {probe}\n"
            "Start the frontend first:  cd frontend ; npm run dev"
        )

    if not scan.AXE_SCRIPT.exists():
        raise SystemExit(f"axe-core not found at {scan.AXE_SCRIPT} (run npm install in frontend)")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, args=scan.launch_args())
        page = browser.new_page(viewport={"width": 1440, "height": 900})

        records = collect_pages(
            page, base_url, truth, out_dir,
            inspect=scan.inspect_page, capture=scan.capture_screenshot, log=log,
        )

        axe_version = page.evaluate("typeof axe !== 'undefined' ? axe.version : null")
        browser_version = browser.version
        browser.close()

    collected = {
        "meta": {
            "collected_at": datetime.now(timezone.utc).isoformat(),
            "base_url": base_url,
            "axe_core_version": axe_version,
            "chromium_version": browser_version,
            "viewport": "1440x900",
        },
        "pages": records,
    }

    Path(out_dir).mkdir(parents=True, exist_ok=True)
    (Path(out_dir) / "collected.json").write_text(json.dumps(collected, indent=2), encoding="utf-8")

    return collected
