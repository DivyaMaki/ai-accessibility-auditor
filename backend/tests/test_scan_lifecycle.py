import mongomock
import pytest

import database
import scan


@pytest.fixture
def collection(monkeypatch):
    col = mongomock.MongoClient().db.scans
    monkeypatch.setattr(database, "scans_collection", col)
    return col


def pages():
    return [{
        "url": "u", "accessibility": {"violations": [], "violationCount": 0, "passedCount": 5},
        "vision_ai": {"status": "completed"},
    }]


def test_lifecycle_queued_running_completed(collection):
    sid = database.create_scan("http://x", {"max_pages": 3})
    assert collection.find_one({"_id": sid})["status"] == "queued"

    database.set_progress(sid, "crawling", 2)
    doc = collection.find_one({"_id": sid})
    assert doc["status"] == "running" and doc["progress"]["pages_scanned"] == 2

    database.complete_scan(sid, pages())
    doc = collection.find_one({"_id": sid})
    assert doc["status"] == "completed"
    assert doc["total_passed"] == 5 and doc["score"]["value"] == 100
    assert doc["ai_status"] == "completed"
    assert doc["pages"][0]["score"]["grade"] == "A"


def test_fail_scan_records_error(collection):
    sid = database.create_scan("http://x")
    database.fail_scan(sid, "x" * 900)
    doc = collection.find_one({"_id": sid})
    assert doc["status"] == "failed" and len(doc["error"]) == 500


def test_scan_website_always_ends_in_a_final_state(collection, monkeypatch):
    monkeypatch.setattr(scan, "create_scan", database.create_scan)
    monkeypatch.setattr(scan, "fail_scan", database.fail_scan)

    def crash(*args):
        raise RuntimeError("browser exploded")

    monkeypatch.setattr(scan, "_scan", crash)

    with pytest.raises(RuntimeError):
        scan.scan_website("http://x")

    doc = collection.find_one({})
    assert doc["status"] == "failed" and "exploded" in doc["error"]


def test_ctrl_c_also_marks_scan_failed(collection, monkeypatch):
    monkeypatch.setattr(scan, "create_scan", database.create_scan)
    monkeypatch.setattr(scan, "fail_scan", database.fail_scan)

    def interrupted(*args):
        raise KeyboardInterrupt

    monkeypatch.setattr(scan, "_scan", interrupted)

    with pytest.raises(KeyboardInterrupt):
        scan.scan_website("http://x")

    assert collection.find_one({})["status"] == "failed"


def test_existing_scan_id_is_reused(collection, monkeypatch):
    sid = database.create_scan("http://x")
    seen = {}
    monkeypatch.setattr(scan, "_scan", lambda *a: seen.update(args=a) or "done")

    scan.scan_website("http://x", max_pages=4, scan_id=sid)

    assert seen["args"][2] == 4 and seen["args"][3] == sid
    assert collection.count_documents({}) == 1
