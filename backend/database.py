import os
from datetime import datetime, timezone

from dotenv import load_dotenv
from pymongo import MongoClient

from services.scoring import (
    compute_ai_status,
    compute_page_score,
    compute_scan_score,
)

load_dotenv()

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
DB_NAME = os.getenv("MONGO_DB", "accessibility_auditor")

# MongoClient connects lazily, so importing this module never needs a live
# database (tests and CI can import it safely). Call ping() to verify.
client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)

db = client[DB_NAME]
scans_collection = db["scans"]


def ping():
    """Raise if MongoDB is unreachable; return True otherwise."""
    client.admin.command("ping")
    return True


def save_scan(pages, website_url):
    """Save one complete accessibility scan to MongoDB and return its id."""

    total_violations = sum(
        page.get("accessibility", {}).get("violationCount", 0)
        for page in pages
    )

    total_passed = sum(
        page.get("accessibility", {}).get("passedCount", 0)
        for page in pages
    )

    scan_document = {
        "website_url": website_url,
        "scanned_at": datetime.now(timezone.utc),
        "status": "completed",
        "total_pages": len(pages),
        "total_violations": total_violations,
        "total_passed": total_passed,
        "pages": pages,
    }

    result = scans_collection.insert_one(scan_document)

    print("MongoDB: Scan results saved successfully!")
    print("Document ID:", result.inserted_id)

    return result.inserted_id


# -------------------------------
# SCAN LIFECYCLE (queued -> running -> completed | failed)
# -------------------------------

def _now():
    return datetime.now(timezone.utc)


def create_scan(website_url, options=None):
    """Create the scan document up front so progress can be tracked."""
    document = {
        "website_url": website_url,
        "scanned_at": _now(),
        "status": "queued",
        "options": options or {},
        "progress": {"phase": "queued", "pages_scanned": 0},
        "total_pages": 0,
        "total_violations": 0,
        "total_passed": 0,
        "pages": [],
    }
    return scans_collection.insert_one(document).inserted_id


def set_progress(scan_id, phase, pages_scanned=0):
    scans_collection.update_one(
        {"_id": scan_id},
        {"$set": {
            "status": "running",
            "progress": {"phase": phase, "pages_scanned": pages_scanned},
        }},
    )


def complete_scan(scan_id, pages):
    for page in pages:
        page["score"] = compute_page_score(page)

    total_violations = sum(
        page.get("accessibility", {}).get("violationCount", 0) for page in pages
    )
    total_passed = sum(
        page.get("accessibility", {}).get("passedCount", 0) for page in pages
    )

    scans_collection.update_one(
        {"_id": scan_id},
        {"$set": {
            "status": "completed",
            "completed_at": _now(),
            "progress": {"phase": "done", "pages_scanned": len(pages)},
            "total_pages": len(pages),
            "total_violations": total_violations,
            "total_passed": total_passed,
            "score": compute_scan_score(pages),
            "ai_status": compute_ai_status(pages),
            "pages": pages,
        }},
    )

    print("MongoDB: Scan results saved successfully!")
    print("Document ID:", scan_id)


def fail_scan(scan_id, error):
    scans_collection.update_one(
        {"_id": scan_id},
        {"$set": {
            "status": "failed",
            "error": str(error)[:500],
            "completed_at": _now(),
            "progress": {"phase": "done"},
        }},
    )
