"""
Background worker started by the API:  python scan_job.py <scan_id>
Reads the options stored on the scan record and runs the scan.
"""

import sys

from bson import ObjectId

import database
from scan import scan_website


def main(scan_id_text):
    scan_id = ObjectId(scan_id_text)
    scan = database.scans_collection.find_one({"_id": scan_id})

    if scan is None:
        raise SystemExit(f"Scan {scan_id_text} not found")

    options = scan.get("options", {})

    scan_website(
        scan["website_url"],
        skip_vision=options.get("skip_ai", False),
        max_pages=options.get("max_pages", 5),
        scan_id=scan_id,
    )


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python scan_job.py <scan_id>")
    main(sys.argv[1])
