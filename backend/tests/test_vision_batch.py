import json
import threading
from types import SimpleNamespace

import pytest

from services import vision_ai


class FakeClient:
    """Stands in for genai.Client; records how often Gemini is called."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.uploads = 0
        self.interaction_calls = 0
        self.models = []
        self.files = SimpleNamespace(upload=self._upload)
        self.interactions = SimpleNamespace(create=self._create)

    def _upload(self, file):
        self.uploads += 1
        return SimpleNamespace(uri=f"files/{self.uploads}", mime_type="image/png")

    def _create(self, model, input):
        self.interaction_calls += 1
        self.models.append(model)
        reply = self.replies.pop(0)
        if reply == "HANG":
            threading.Event().wait(5)   # simulate the SDK retrying forever
            return SimpleNamespace(output_text="")
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(output_text=reply)


@pytest.fixture
def pages(tmp_path):
    items = []
    for i in range(1, 4):
        shot = tmp_path / f"page_{i}.png"
        shot.write_bytes(b"\x89PNG fake")
        items.append({
            "screenshot_path": shot,
            "page_url": f"http://localhost:5173/sample/p{i}",
            "dom_context": "{}",
            "axe_findings": [],
        })
    return items


@pytest.fixture
def install(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(vision_ai.time, "sleep", lambda s: None)

    def _install(*replies):
        client = FakeClient(replies)
        monkeypatch.setattr(vision_ai.genai, "Client", lambda api_key: client)
        return client

    return _install


def reply(*items):
    return json.dumps({"pages": list(items)})


def test_structured_findings_keep_only_reported_axe_rules(pages, install):
    pages[0]["axe_findings"] = [{"id": "image-alt"}]
    install(reply({"page_index": 1, "findings": [{
        "title": "Image needs a description", "evidence": "Hero image",
        "suggested_fix": "Describe the image", "confidence": "high",
        "related_axe_rule_ids": ["image-alt", "invented", "image-alt"],
    }]}))
    result = vision_ai.analyze_screenshots(pages)
    finding = result[pages[0]["page_url"]]["findings"][0]
    assert finding["related_axe_rule_ids"] == ["image-alt"]
    assert finding["confidence"] == "High"
    assert finding["verification_required"] is True
    reports = [{"url": pages[0]["page_url"]}]
    vision_ai.attach_vision_results(reports, result)
    assert reports[0]["vision_ai"]["findings"][0] == finding


def test_empty_and_invalid_structured_results(pages, install):
    install(reply({"page_index": 1, "findings": []},
                  {"page_index": 2, "findings": [{"title": ""}]}))
    result = vision_ai.analyze_screenshots(pages)
    assert result[pages[0]["page_url"]] == {"findings": []}
    assert pages[1]["page_url"] not in result


def test_single_request_for_all_pages_and_index_matching(pages, install):
    client = install(reply(
        {"page_index": 1, "page_url": "wrong-url", "analysis": "A"},
        {"page_index": 2, "page_url": "", "analysis": "B"},
        {"page_index": 3, "analysis": "C"},
    ))
    result = vision_ai.analyze_screenshots(pages)

    assert client.interaction_calls == 1           # the whole point of batching
    assert client.uploads == 3
    assert result == {
        pages[0]["page_url"]: "A",
        pages[1]["page_url"]: "B",
        pages[2]["page_url"]: "C",
    }


def test_falls_back_to_url_matching_with_trailing_slash(pages, install):
    install(reply({"page_url": pages[0]["page_url"] + "/", "analysis": "A"}))
    assert vision_ai.analyze_screenshots(pages) == {pages[0]["page_url"]: "A"}


def test_markdown_fenced_json_is_accepted(pages, install):
    fenced = "```json\n" + reply({"page_index": 1, "analysis": "A"}) + "\n```"
    install(fenced)
    assert vision_ai.analyze_screenshots(pages)[pages[0]["page_url"]] == "A"


def test_json_with_surrounding_prose_is_accepted(pages, install):
    install("Here you go:\n" + reply({"page_index": 2, "analysis": "B"}) + "\nDone.")
    assert vision_ai.analyze_screenshots(pages)[pages[1]["page_url"]] == "B"


def test_partial_result_does_not_raise(pages, install):
    install(reply({"page_index": 1, "analysis": "A"}))
    result = vision_ai.analyze_screenshots(pages)
    assert list(result) == [pages[0]["page_url"]]


def test_duplicate_index_keeps_first(pages, install):
    install(reply({"page_index": 1, "analysis": "first"},
                  {"page_index": 1, "analysis": "second"}))
    assert vision_ai.analyze_screenshots(pages)[pages[0]["page_url"]] == "first"


def test_transient_503_is_retried_then_succeeds(pages, install):
    client = install(
        RuntimeError("503 UNAVAILABLE: high demand"),
        reply({"page_index": 1, "analysis": "A"}),
    )
    assert vision_ai.analyze_screenshots(pages)[pages[0]["page_url"]] == "A"
    assert client.interaction_calls == 2


def test_daily_quota_is_not_retried(pages, install):
    client = install(
        RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded, limit per day"),
    )
    with pytest.raises(RuntimeError):
        vision_ai.analyze_screenshots(pages)
    assert client.interaction_calls == 1


def test_invalid_json_raises(pages, install):
    install("this is not json at all")
    with pytest.raises(RuntimeError, match="invalid JSON"):
        vision_ai.analyze_screenshots(pages)


def test_missing_api_key(pages, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(ValueError):
        vision_ai.analyze_screenshots(pages)


def test_missing_screenshot(pages, install):
    install(reply())
    pages[1]["screenshot_path"] = pages[1]["screenshot_path"].with_name("nope.png")
    with pytest.raises(FileNotFoundError):
        vision_ai.analyze_screenshots(pages)


def test_empty_batch_makes_no_request(install):
    client = install()
    assert vision_ai.analyze_screenshots([]) == {}
    assert client.interaction_calls == 0


def test_attach_keeps_axe_results_when_gemini_fails():
    reports = [{"url": "u1", "accessibility": {"violationCount": 4}}]
    vision_ai.attach_vision_results(reports, {}, "503 UNAVAILABLE")
    assert reports[0]["vision_ai"] == {"status": "failed", "error": "503 UNAVAILABLE"}
    assert reports[0]["accessibility"]["violationCount"] == 4


def test_attach_marks_only_missing_pages_failed():
    reports = [{"url": "u1"}, {"url": "u2"}]
    vision_ai.attach_vision_results(reports, {"u1": "A"})
    assert reports[0]["vision_ai"]["status"] == "completed"
    assert reports[1]["vision_ai"]["status"] == "failed"
    assert "no analysis" in reports[1]["vision_ai"]["error"]


def test_fallback_model_used_when_primary_overloaded(pages, install, monkeypatch):
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "backup-model")
    monkeypatch.setattr(vision_ai, "MAX_ATTEMPTS", 1)
    used = []

    client = install(
        RuntimeError("503 UNAVAILABLE"),
        reply({"page_index": 1, "analysis": "A"}),
    )
    original = client._create
    client.interactions.create = lambda model, input: (used.append(model), original(model, input))[1]
    monkeypatch.setattr(vision_ai, "_with_retry", lambda fn, attempts=1: fn())

    result = vision_ai.analyze_screenshots(pages)
    assert used == [vision_ai.MODEL_NAME, "backup-model"]
    assert result[pages[0]["page_url"]] == "A"


def test_non_retryable_error_skips_fallback(pages, install, monkeypatch):
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "backup-model")
    client = install(RuntimeError("400 INVALID_ARGUMENT bad request"))
    with pytest.raises(RuntimeError):
        vision_ai.analyze_screenshots(pages)
    assert client.interaction_calls == 1


def test_falls_back_to_next_model_when_primary_overloaded(pages, install, monkeypatch):
    monkeypatch.setattr(vision_ai, "MODEL_NAME", "primary-model")
    monkeypatch.setenv("GEMINI_FALLBACK_MODELS", "backup-model")
    client = install(
        RuntimeError("503 UNAVAILABLE"),
        RuntimeError("503 UNAVAILABLE"),
        reply({"page_index": 1, "analysis": "A"}),
    )
    result = vision_ai.analyze_screenshots(pages)
    assert result[pages[0]["page_url"]] == "A"
    assert client.models == ["primary-model", "primary-model", "backup-model"]


def test_raises_when_every_model_fails(pages, install, monkeypatch):
    monkeypatch.setattr(vision_ai, "MODEL_NAME", "m1")
    monkeypatch.setenv("GEMINI_FALLBACK_MODELS", "m2")
    install(*[RuntimeError("503 UNAVAILABLE")] * 4)
    with pytest.raises(RuntimeError, match="503"):
        vision_ai.analyze_screenshots(pages)


def test_hanging_model_times_out_and_next_model_is_used(pages, install, monkeypatch):
    monkeypatch.setattr(vision_ai, "MODEL_NAME", "primary-model")
    monkeypatch.setattr(vision_ai, "MODEL_TIMEOUT_SECONDS", 0.3)
    monkeypatch.setenv("GEMINI_FALLBACK_MODELS", "backup-model")
    client = install("HANG", reply({"page_index": 1, "analysis": "A"}))

    result = vision_ai.analyze_screenshots(pages)

    assert result[pages[0]["page_url"]] == "A"
    # timeout is not retried on the same model
    assert client.models == ["primary-model", "backup-model"]


def test_all_models_hanging_raises_timeout(pages, install, monkeypatch):
    monkeypatch.setattr(vision_ai, "MODEL_NAME", "m1")
    monkeypatch.setattr(vision_ai, "MODEL_TIMEOUT_SECONDS", 0.2)
    monkeypatch.delenv("GEMINI_FALLBACK_MODELS", raising=False)
    monkeypatch.delenv("GEMINI_FALLBACK_MODEL", raising=False)
    install("HANG")
    with pytest.raises(vision_ai.GeminiTimeout):
        vision_ai.analyze_screenshots(pages)
