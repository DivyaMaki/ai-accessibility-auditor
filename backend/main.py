import os
import secrets
import shutil
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import database
from database import create_scan, fail_scan
from services.jobs import launch_job
from services.scoring import (
    compute_ai_status,
    compute_page_score,
    compute_scan_score,
)
from services.url_safety import UnsafeURL, validate_scan_url

BASE_DIR = Path(__file__).resolve().parent
SCREENSHOT_DIR = BASE_DIR / "screenshots"
SCREENSHOT_DIR.mkdir(exist_ok=True)

MAX_PAGES_LIMIT = 10
STALE_AFTER = timedelta(minutes=20)

app = FastAPI(
    title="AI Website Accessibility Auditor",
    description="An API for scanning websites for accessibility issues.",
    version="2.0.0"
)

# Origins allowed to call this API (comma-separated in .env for deployment).
allowed_origins = [
    origin.strip()
    for origin in os.getenv(
        "ALLOWED_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Screenshots are served at /screenshots/<scan_id>/page_N.png
app.mount("/screenshots", StaticFiles(directory=SCREENSHOT_DIR), name="screenshots")


# -------------------------------
# HELPERS
# -------------------------------

def scans():
    return database.scans_collection


def parse_object_id(scan_id):
    try:
        return ObjectId(scan_id)
    except (InvalidId, TypeError):
        raise HTTPException(status_code=400, detail="Invalid scan ID")


def get_scan_or_404(scan_id):
    scan = scans().find_one({"_id": parse_object_id(scan_id)})

    if scan is None:
        raise HTTPException(status_code=404, detail="Scan not found")

    return scan


def as_utc(value):
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def serialize_scan(scan, include_pages=True):
    """Make a MongoDB scan document JSON-safe and fill in derived fields."""

    scan = dict(scan)
    scan["_id"] = str(scan["_id"])

    for key in ("scanned_at", "completed_at"):
        if isinstance(scan.get(key), datetime):
            scan[key] = as_utc(scan[key]).isoformat()

    pages = scan.get("pages", [])

    # Older scans were saved before scores existed: compute on the fly.
    if pages and not scan.get("score"):
        scan["score"] = compute_scan_score(pages)

    if "ai_status" not in scan and pages:
        scan["ai_status"] = compute_ai_status(pages)

    scan["status"] = scan.get("status", "completed")
    scan["page_count"] = len(pages)

    if include_pages:
        for page in pages:
            if not page.get("score"):
                page["score"] = compute_page_score(page)
            if page.get("screenshot"):
                page["screenshot_url"] = f"/screenshots/{page['screenshot']}"
    else:
        scan.pop("pages", None)

    return scan


# -------------------------------
# PUBLIC-DEPLOYMENT PROTECTION (all configurable from the environment)
# -------------------------------

_scan_hits = defaultdict(deque)      # client address -> times it started scans
_scan_hits_lock = threading.Lock()


def env_int(name, default):
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


def client_ip(request):
    """Behind a reverse proxy set TRUST_PROXY=true to use X-Forwarded-For."""
    if os.getenv("TRUST_PROXY", "").strip().lower() in ("1", "true", "yes"):
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()

    return request.client.host if request.client else "unknown"


def enforce_rate_limit(request):
    """SCANS_PER_HOUR_PER_IP scans per address per hour (0 disables)."""
    limit = env_int("SCANS_PER_HOUR_PER_IP", 10)

    if limit <= 0:
        return

    now = time.monotonic()
    address = client_ip(request)

    with _scan_hits_lock:
        hits = _scan_hits[address]

        while hits and now - hits[0] > 3600:
            hits.popleft()

        if len(hits) >= limit:
            raise HTTPException(
                status_code=429,
                detail="Too many scans from your address. Please try again later."
            )

        hits.append(now)


def enforce_daily_cap():
    """MAX_SCANS_PER_DAY scans in total per rolling 24 hours (0 disables)."""
    cap = env_int("MAX_SCANS_PER_DAY", 200)

    if cap <= 0:
        return

    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    recent = 0

    for scan in scans().find({}, {"scanned_at": 1}).sort("scanned_at", -1).limit(cap):
        started = scan.get("scanned_at")
        if started and as_utc(started) >= cutoff:
            recent += 1

    if recent >= cap:
        raise HTTPException(
            status_code=429,
            detail="The daily scan limit has been reached. Please try again tomorrow."
        )


def require_admin(x_api_key: str | None = Header(default=None)):
    """Deleting scans and re-running AI need ADMIN_API_KEY when it is set."""
    expected = os.getenv("ADMIN_API_KEY")

    if not expected:
        return    # open: local development

    if not x_api_key or not secrets.compare_digest(x_api_key, expected):
        raise HTTPException(
            status_code=401, detail="An admin API key is required for this action."
        )


def ensure_not_busy():
    """Only one scan at a time: protects the machine and the Gemini quota."""

    now = datetime.now(timezone.utc)

    for scan in scans().find({"status": {"$in": ["queued", "running"]}}):

        started = as_utc(scan.get("scanned_at", now))

        if now - started >= STALE_AFTER:
            # A crashed worker never reported back: close it out.
            fail_scan(scan["_id"], "Scan timed out or was interrupted.")
            continue

        raise HTTPException(
            status_code=429,
            detail="A scan is already running. Please wait for it to finish."
        )


# -------------------------------
# BASIC ENDPOINTS
# -------------------------------

@app.get("/")
def home():
    return {
        "message": "Welcome to the AI Website Accessibility Auditor API"
    }


@app.get("/health")
def health_check():
    try:
        database.ping()
        db_status = "ok"
    except Exception:
        db_status = "unreachable"

    return {
        "status": "healthy",
        "service": "accessibility-auditor-backend",
        "database": db_status
    }


# -------------------------------
# SCANS
# -------------------------------

class ScanRequest(BaseModel):
    url: str
    skip_ai: bool = False
    max_pages: int = Field(default=5, ge=1, le=MAX_PAGES_LIMIT)


@app.post("/scans", status_code=202)
def start_scan(request: ScanRequest, http_request: Request):
    """Queue a new scan. Poll GET /scans/{id}/status for progress."""

    try:
        url = validate_scan_url(request.url)
    except UnsafeURL as error:
        raise HTTPException(status_code=400, detail=str(error))

    ensure_not_busy()
    enforce_daily_cap()
    enforce_rate_limit(http_request)

    ai_disabled = os.getenv("DISABLE_AI", "").strip().lower() in ("1", "true", "yes")

    scan_id = create_scan(url, {
        "skip_ai": request.skip_ai or ai_disabled,
        "max_pages": request.max_pages,
    })

    try:
        launch_job("scan_job.py", str(scan_id))
    except Exception as error:
        fail_scan(scan_id, f"Could not start scan worker: {error}")
        raise HTTPException(status_code=500, detail="Could not start the scan")

    return {"scan_id": str(scan_id), "status": "queued"}


@app.get("/scans")
def get_all_scans(summary: bool = Query(False)):
    """Scan history. summary=true leaves out the heavy per-page data."""

    found = list(scans().find().sort("scanned_at", -1).limit(50))

    result = [serialize_scan(scan, include_pages=not summary) for scan in found]

    return {
        "total_scans": len(result),
        "scans": result
    }


@app.get("/scans/{scan_id}")
def get_scan_by_id(scan_id: str):
    return serialize_scan(get_scan_or_404(scan_id))


@app.get("/scans/{scan_id}/status")
def get_scan_status(scan_id: str):
    scan = get_scan_or_404(scan_id)

    return {
        "scan_id": str(scan["_id"]),
        "status": scan.get("status", "completed"),
        "progress": scan.get("progress", {}),
        "error": scan.get("error"),
        "ai_status": scan.get("ai_status"),
        "total_pages": scan.get("total_pages", 0),
    }


@app.post("/scans/{scan_id}/rerun-ai", status_code=202, dependencies=[Depends(require_admin)])
def rerun_ai(scan_id: str):
    """Retry only the Gemini step for a finished scan."""

    scan = get_scan_or_404(scan_id)

    if scan.get("status", "completed") != "completed":
        raise HTTPException(
            status_code=409, detail="The scan has not finished yet."
        )

    ensure_not_busy()

    if scan.get("progress", {}).get("phase") == "ai":
        raise HTTPException(
            status_code=409, detail="AI analysis is already running."
        )

    scans().update_one(
        {"_id": scan["_id"]},
        {"$set": {"progress": {"phase": "ai"}}}
    )

    try:
        launch_job("rerun_ai.py", str(scan["_id"]))
    except Exception as error:
        scans().update_one(
            {"_id": scan["_id"]},
            {"$set": {"progress": {"phase": "done"}}}
        )
        raise HTTPException(
            status_code=500, detail=f"Could not start AI analysis: {error}"
        )

    return {"scan_id": str(scan["_id"]), "status": "ai_started"}


@app.delete("/scans/{scan_id}", dependencies=[Depends(require_admin)])
def delete_scan(scan_id: str):
    scan = get_scan_or_404(scan_id)

    scans().delete_one({"_id": scan["_id"]})
    shutil.rmtree(SCREENSHOT_DIR / str(scan["_id"]), ignore_errors=True)

    return {"deleted": str(scan["_id"])}


# -------------------------------
# DASHBOARD
# -------------------------------

@app.get("/dashboard/summary")
def get_dashboard_summary():

    all_scans = list(scans().find())

    total_pages = 0
    total_violations = 0
    total_passed = 0
    score_values = []

    severity_counts = {
        "Critical": 0,
        "High": 0,
        "Medium": 0,
        "Low": 0
    }

    scans_by_status = {}

    for scan in all_scans:

        status = scan.get("status", "completed")
        scans_by_status[status] = scans_by_status.get(status, 0) + 1

        total_pages += scan.get("total_pages", 0)
        total_violations += scan.get("total_violations", 0)
        total_passed += scan.get("total_passed", 0)

        pages = scan.get("pages", [])

        if status == "completed" and pages:
            score = scan.get("score") or compute_scan_score(pages)
            score_values.append(score["value"])

        for page in pages:

            accessibility = page.get("accessibility", {})

            for violation in accessibility.get("violations", []):

                severity = violation.get("severity", "Unknown")

                if severity in severity_counts:
                    severity_counts[severity] += 1

    average_score = (
        round(sum(score_values) / len(score_values))
        if score_values else None
    )

    return {
        "total_scans": len(all_scans),
        "total_pages": total_pages,
        "total_violations": total_violations,
        "total_passed": total_passed,
        "severity_counts": severity_counts,
        "average_score": average_score,
        "scans_by_status": scans_by_status
    }
