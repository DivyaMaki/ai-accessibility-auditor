from datetime import datetime, timedelta, timezone

import mongomock
import pytest
from fastapi.testclient import TestClient

import database
import main


@pytest.fixture
def env(monkeypatch, tmp_path):
    collection = mongomock.MongoClient().db.scans
    monkeypatch.setattr(database, "scans_collection", collection)
    monkeypatch.setattr(main, "SCREENSHOT_DIR", tmp_path)

    launched = []
    monkeypatch.setattr(main, "launch_job", lambda *args: launched.append(args))
    monkeypatch.setenv("ALLOW_PRIVATE_URLS", "true")
    main._scan_hits.clear()

    return TestClient(main.app), collection, launched


def sample_pages():
    violation = {"id": "image-alt", "severity": "Critical", "impact": "critical",
                 "affectedElements": [{"target": ["img"]}]}
    return [{
        "url": "http://x/sample", "screenshot": "abc/page_1.png",
        "accessibility": {"violations": [violation], "violationCount": 1,
                          "passedCount": 9},
        "vision_ai": {"status": "completed", "analysis": "ok"},
    }]


def finished_scan(collection, **extra):
    doc = {"website_url": "http://x/sample", "scanned_at": datetime.now(timezone.utc),
           "status": "completed", "total_pages": 1, "total_violations": 1,
           "total_passed": 9, "pages": sample_pages()}
    doc.update(extra)
    return str(collection.insert_one(doc).inserted_id)


# ---------- POST /scans ----------

def test_start_scan_queues_and_launches_worker(env):
    client, collection, launched = env
    response = client.post("/scans", json={"url": "http://localhost:5173/sample"})

    assert response.status_code == 202
    scan_id = response.json()["scan_id"]
    assert launched == [("scan_job.py", scan_id)]

    stored = client.get(f"/scans/{scan_id}/status").json()
    assert stored["status"] == "queued"


def test_start_scan_stores_options(env):
    client, collection, _ = env
    client.post("/scans", json={"url": "http://a.test", "skip_ai": True,
                                "max_pages": 3})
    doc = collection.find_one({})
    assert doc["options"] == {"skip_ai": True, "max_pages": 3}


@pytest.mark.parametrize("payload", [
    {"url": "ftp://a.test"}, {"url": "not a url"}, {"url": ""},
])
def test_start_scan_rejects_bad_urls(env, payload):
    client, _, launched = env
    assert client.post("/scans", json=payload).status_code == 400
    assert launched == []


@pytest.mark.parametrize("pages", [0, 11, -1])
def test_start_scan_validates_max_pages(env, pages):
    client, _, _ = env
    r = client.post("/scans", json={"url": "http://a.test", "max_pages": pages})
    assert r.status_code == 422


def test_second_scan_rejected_while_one_is_running(env):
    client, _, launched = env
    assert client.post("/scans", json={"url": "http://a.test"}).status_code == 202
    assert client.post("/scans", json={"url": "http://b.test"}).status_code == 429
    assert len(launched) == 1


def test_stale_running_scan_is_closed_and_does_not_block(env):
    client, collection, launched = env
    old = datetime.now(timezone.utc) - timedelta(minutes=45)
    stale_id = collection.insert_one({"status": "running", "scanned_at": old}).inserted_id

    assert client.post("/scans", json={"url": "http://a.test"}).status_code == 202
    assert collection.find_one({"_id": stale_id})["status"] == "failed"


def test_worker_launch_failure_marks_scan_failed(env, monkeypatch):
    client, collection, _ = env
    def boom(*a):
        raise OSError("no python")
    monkeypatch.setattr(main, "launch_job", boom)

    assert client.post("/scans", json={"url": "http://a.test"}).status_code == 500
    assert collection.find_one({})["status"] == "failed"


# ---------- GET ----------

def test_detail_adds_score_and_screenshot_url_for_old_scans(env):
    client, collection, _ = env
    scan_id = finished_scan(collection)           # no stored score
    data = client.get(f"/scans/{scan_id}").json()

    assert data["score"]["value"] == 90           # 100 - 10 (critical, 1 element)
    assert data["ai_status"] == "completed"
    assert data["pages"][0]["screenshot_url"] == "/screenshots/abc/page_1.png"
    assert data["pages"][0]["score"]["grade"] == "A"


def test_list_summary_omits_pages_but_default_keeps_them(env):
    client, collection, _ = env
    finished_scan(collection)

    summary = client.get("/scans?summary=true").json()["scans"][0]
    assert "pages" not in summary and summary["page_count"] == 1

    full = client.get("/scans").json()["scans"][0]
    assert len(full["pages"]) == 1


def test_invalid_and_missing_ids(env):
    client, _, _ = env
    assert client.get("/scans/not-an-id").status_code == 400
    assert client.get("/scans/" + "a" * 24).status_code == 404
    assert client.get("/scans/" + "a" * 24 + "/status").status_code == 404


def test_status_endpoint_reports_progress_and_error(env):
    client, collection, _ = env
    sid = str(collection.insert_one({
        "status": "failed", "error": "boom", "scanned_at": datetime.now(timezone.utc),
        "progress": {"phase": "done"}}).inserted_id)
    data = client.get(f"/scans/{sid}/status").json()
    assert data["status"] == "failed" and data["error"] == "boom"


# ---------- rerun / delete ----------

def test_rerun_ai_launches_worker_and_marks_phase(env):
    client, collection, launched = env
    sid = finished_scan(collection)
    assert client.post(f"/scans/{sid}/rerun-ai").status_code == 202
    assert launched == [("rerun_ai.py", sid)]
    assert collection.find_one({})["progress"]["phase"] == "ai"


def test_rerun_ai_rejected_if_already_running_or_unfinished(env):
    client, collection, launched = env
    running = str(collection.insert_one({"status": "running",
              "scanned_at": datetime.now(timezone.utc)}).inserted_id)
    assert client.post(f"/scans/{running}/rerun-ai").status_code == 409
    assert launched == []


def test_delete_removes_document_and_screenshots(env, tmp_path):
    client, collection, _ = env
    sid = finished_scan(collection)
    folder = tmp_path / sid
    folder.mkdir()
    (folder / "page_1.png").write_bytes(b"x")

    assert client.delete(f"/scans/{sid}").status_code == 200
    assert collection.count_documents({}) == 0
    assert not folder.exists()


# ---------- dashboard / health ----------

def test_dashboard_summary(env):
    client, collection, _ = env
    finished_scan(collection)
    collection.insert_one({"status": "failed", "scanned_at": datetime.now(timezone.utc)})

    data = client.get("/dashboard/summary").json()
    assert data["total_scans"] == 2
    assert data["total_violations"] == 1
    assert data["severity_counts"]["Critical"] == 1
    assert data["average_score"] == 90
    assert data["scans_by_status"] == {"completed": 1, "failed": 1}


def test_dashboard_summary_with_no_scans(env):
    client, _, _ = env
    assert client.get("/dashboard/summary").json()["average_score"] is None


def test_health_reports_database(env, monkeypatch):
    client, _, _ = env
    monkeypatch.setattr(database, "ping", lambda: True)
    assert client.get("/health").json()["database"] == "ok"
    def down():
        raise RuntimeError
    monkeypatch.setattr(database, "ping", down)
    assert client.get("/health").json()["database"] == "unreachable"


def test_timestamps_are_sent_as_utc_with_offset(env):
    client, collection, _ = env
    # MongoDB hands back naive datetimes; the API must label them as UTC.
    sid = str(collection.insert_one({
        "status": "completed", "scanned_at": datetime(2026, 12, 7, 13, 0, 0),
        "pages": []}).inserted_id)
    stamp = client.get(f"/scans/{sid}").json()["scanned_at"]
    assert stamp.endswith("+00:00")


# ---------- public-deployment protection ----------

def finish_all(collection):
    collection.update_many({}, {"$set": {"status": "completed"}})


def test_per_ip_rate_limit(env, monkeypatch):
    client, collection, launched = env
    monkeypatch.setenv("SCANS_PER_HOUR_PER_IP", "2")

    for _ in range(2):
        assert client.post("/scans", json={"url": "http://a.test"}).status_code == 202
        finish_all(collection)

    blocked = client.post("/scans", json={"url": "http://a.test"})
    assert blocked.status_code == 429 and "Too many scans" in blocked.json()["detail"]
    assert len(launched) == 2


def test_rate_limit_is_per_address_when_behind_a_trusted_proxy(env, monkeypatch):
    client, collection, _ = env
    monkeypatch.setenv("SCANS_PER_HOUR_PER_IP", "1")
    monkeypatch.setenv("TRUST_PROXY", "true")

    one = {"X-Forwarded-For": "203.0.113.5, 10.0.0.1"}
    two = {"X-Forwarded-For": "198.51.100.7"}

    assert client.post("/scans", json={"url": "http://a.test"}, headers=one).status_code == 202
    finish_all(collection)
    assert client.post("/scans", json={"url": "http://a.test"}, headers=one).status_code == 429
    assert client.post("/scans", json={"url": "http://a.test"}, headers=two).status_code == 202


def test_forwarded_header_is_ignored_unless_the_proxy_is_trusted(env, monkeypatch):
    client, collection, _ = env
    monkeypatch.setenv("SCANS_PER_HOUR_PER_IP", "1")

    for address in ("1.1.1.1", "2.2.2.2"):
        status = client.post("/scans", json={"url": "http://a.test"},
                             headers={"X-Forwarded-For": address}).status_code
        finish_all(collection)
    assert status == 429      # spoofing the header does not dodge the limit


def test_rate_limit_can_be_disabled(env, monkeypatch):
    client, collection, _ = env
    monkeypatch.setenv("SCANS_PER_HOUR_PER_IP", "0")
    for _ in range(3):
        assert client.post("/scans", json={"url": "http://a.test"}).status_code == 202
        finish_all(collection)


def test_daily_cap(env, monkeypatch):
    client, collection, launched = env
    monkeypatch.setenv("MAX_SCANS_PER_DAY", "2")
    monkeypatch.setenv("SCANS_PER_HOUR_PER_IP", "0")

    for _ in range(2):
        assert client.post("/scans", json={"url": "http://a.test"}).status_code == 202
        finish_all(collection)

    blocked = client.post("/scans", json={"url": "http://a.test"})
    assert blocked.status_code == 429 and "daily" in blocked.json()["detail"]


def test_old_scans_do_not_count_toward_the_daily_cap(env, monkeypatch):
    client, collection, _ = env
    monkeypatch.setenv("MAX_SCANS_PER_DAY", "1")
    collection.insert_one({"status": "completed",
                           "scanned_at": datetime.now(timezone.utc) - timedelta(hours=30)})
    assert client.post("/scans", json={"url": "http://a.test"}).status_code == 202


def test_failed_requests_do_not_use_up_the_rate_limit(env, monkeypatch):
    client, _, _ = env
    monkeypatch.setenv("SCANS_PER_HOUR_PER_IP", "1")
    assert client.post("/scans", json={"url": "ftp://bad"}).status_code == 400
    assert client.post("/scans", json={"url": "http://a.test"}).status_code == 202


def test_admin_key_protects_delete_and_rerun_only_when_configured(env, monkeypatch):
    client, collection, launched = env
    sid = finished_scan(collection)

    assert client.post(f"/scans/{sid}/rerun-ai").status_code == 202       # open locally
    monkeypatch.setenv("ADMIN_API_KEY", "s3cret")
    collection.update_many({}, {"$set": {"progress": {"phase": "done"}}})

    assert client.delete(f"/scans/{sid}").status_code == 401
    assert client.delete(f"/scans/{sid}", headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.post(f"/scans/{sid}/rerun-ai").status_code == 401
    assert client.post(f"/scans/{sid}/rerun-ai", headers={"X-API-Key": "s3cret"}).status_code == 202
    assert client.delete(f"/scans/{sid}", headers={"X-API-Key": "s3cret"}).status_code == 200


def test_reading_and_starting_scans_never_need_the_admin_key(env, monkeypatch):
    client, collection, _ = env
    monkeypatch.setenv("ADMIN_API_KEY", "s3cret")
    finished_scan(collection)
    assert client.get("/scans").status_code == 200
    assert client.get("/dashboard/summary").status_code == 200
    assert client.post("/scans", json={"url": "http://a.test"}).status_code == 202


def test_ai_can_be_disabled_for_everyone(env, monkeypatch):
    client, collection, _ = env
    monkeypatch.setenv("DISABLE_AI", "true")
    client.post("/scans", json={"url": "http://a.test", "skip_ai": False})
    assert collection.find_one({})["options"]["skip_ai"] is True
