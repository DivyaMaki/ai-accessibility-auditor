import json
from types import SimpleNamespace

import pytest

from evaluation import gemini_eval as ge
from services import vision_ai


def make_pages(tmp_path, count=4):
    pages = []
    for i in range(count):
        shot = tmp_path / f"s{i}.png"
        shot.write_bytes(b"png")
        pages.append({
            "id": f"zz-secret-{i}",
            "screenshot_path": shot,
            "dom_context": {"title": "Sample page", "headings": [], "links": [],
                            "images": [], "formFields": []},
            "axe_findings": [{"id": "image-alt", "impact": "critical", "help": "h",
                              "affectedElements": [{"target": ["img"]}]}],
        })
    return pages


class FakeClient:
    def __init__(self, behaviours):
        self.behaviours = list(behaviours)
        self.calls = 0
        self.files = SimpleNamespace(upload=lambda file: SimpleNamespace(uri="u", mime_type="image/png"))
        self.interactions = SimpleNamespace(create=self._create)

    def _create(self, model, input):
        self.calls += 1
        behaviour = self.behaviours.pop(0)
        if isinstance(behaviour, Exception):
            raise behaviour
        images = sum(1 for part in input if part["type"] == "image")
        return SimpleNamespace(output_text=json.dumps({"pages": [
            {"page_index": i, "findings": behaviour} for i in range(1, images + 1)]}))


# ---------- planning ----------

def test_batch_plan_covers_every_page_once_and_is_seeded():
    ids = [f"p{i}" for i in range(10)]
    plan = ge.batch_plan(ids, 4, seed=1)
    assert sorted(x for batch in plan for x in batch) == sorted(ids)
    assert [len(b) for b in plan] == [4, 4, 2]
    assert plan == ge.batch_plan(ids, 4, seed=1)
    assert plan != ge.batch_plan(ids, 4, seed=2)


# ---------- prompts must not leak ----------

def test_prompt_lists_planted_and_distractor_categories():
    text = ge.build_prompt("B", 4)
    for name in list(ge.PLANTED_CATEGORIES) + list(ge.DISTRACTOR_CATEGORIES):
        assert name in text
    assert not set(ge.PLANTED_CATEGORIES) & set(ge.DISTRACTOR_CATEGORIES)


def test_condition_b_sends_only_screenshots(tmp_path):
    parts = ge.request_parts("B", make_pages(tmp_path))
    text = " ".join(p["text"] for p in parts if p["type"] == "text")
    assert sum(p["type"] == "image" for p in parts) == 4
    assert "dom_context" not in text and "axe_findings" not in text
    assert "cannot see the page's HTML" in text


def test_condition_c_adds_context_but_never_names_or_urls(tmp_path):
    parts = ge.request_parts("C", make_pages(tmp_path))
    text = " ".join(p["text"] for p in parts if p["type"] == "text")
    assert "dom_context" in text and "axe_findings_summary" in text and "image-alt" in text
    for secret in ("zz-secret", "/eval/", "localhost"):
        assert secret not in text


def test_condition_b_never_names_or_urls(tmp_path):
    text = " ".join(p["text"] for p in ge.request_parts("B", make_pages(tmp_path)) if p["type"] == "text")
    for secret in ("zz-secret", "/eval/", "localhost"):
        assert secret not in text


# ---------- parsing ----------

def batch_of(n=3):
    return [{"id": f"p{i}"} for i in range(1, n + 1)]


def test_parse_valid_response():
    text = json.dumps({"pages": [
        {"page_index": 1, "findings": [{"category": "missing-alt", "title": "t", "evidence": "e", "confidence": "high"}]},
        {"page_index": 2, "findings": []},
        {"page_index": 3, "findings": []}]})
    parsed, missing = ge.parse_response(text, batch_of())
    assert parsed["p1"][0] == {"category": "missing-alt", "title": "t", "evidence": "e", "confidence": "High"}
    assert parsed["p2"] == [] and missing == []


def test_parse_handles_fences_unknown_categories_and_bad_entries():
    text = "```json\n" + json.dumps({"pages": [
        {"page_index": 1, "findings": [{"category": "made-up", "title": "t"}]},
        {"page_index": 9, "findings": []},
        {"page_index": "x", "findings": []},
        {"page_index": 1, "findings": [{"category": "missing-alt"}]}]}) + "\n```"
    parsed, missing = ge.parse_response(text, batch_of())
    assert parsed["p1"][0]["category"] == "other" and parsed["p1"][0]["confidence"] == "Unknown"
    assert len(parsed["p1"]) == 1                       # duplicate index ignored
    assert missing == ["p2", "p3"]                      # unanswered pages are reported


def test_missing_findings_key_means_no_findings():
    parsed, _ = ge.parse_response(json.dumps({"pages": [{"page_index": 1}]}), batch_of(1))
    assert parsed["p1"] == []


# ---------- running, caching, resuming ----------

def test_results_are_cached_and_a_failed_batch_can_be_resumed(tmp_path):
    pages = make_pages(tmp_path, 4)
    raw = tmp_path / "raw"
    found = [{"category": "missing-alt", "title": "t", "evidence": "e", "confidence": "High"}]

    client = FakeClient([found, RuntimeError("boom")])
    with pytest.raises(ge.GeminiEvalError, match="batch 2"):
        ge.run_condition("B", pages, run=1, batch_size=2, raw_dir=raw, client=client, log=lambda m: None)
    assert client.calls == 2 and len(list(raw.glob("*.json"))) == 1     # batch 1 kept

    resume = FakeClient([[]])
    results = ge.run_condition("B", pages, run=1, batch_size=2, raw_dir=raw, client=resume, log=lambda m: None)
    assert resume.calls == 1 and len(results) == 2                      # only batch 2 was asked

    again = ge.run_condition("B", pages, run=1, batch_size=2, raw_dir=raw, client=None, log=lambda m: None)
    assert len(again) == 2                                              # fully cached: no client needed


def test_load_runs_merges_batches_per_condition_and_run(tmp_path):
    pages = make_pages(tmp_path, 4)
    raw = tmp_path / "raw"
    for run in (1, 2):
        ge.run_condition("B", pages, run, 2, raw, client=FakeClient([[], []]), log=lambda m: None)
    runs = ge.load_runs(raw)
    assert [r["run"] for r in runs["B"]] == [1, 2]
    assert sorted(runs["B"][0]["answered"]) == sorted(p["id"] for p in pages)
    assert "C" not in runs


def test_unanswered_pages_are_recorded_not_invented(tmp_path):
    pages = make_pages(tmp_path, 2)

    class Partial(FakeClient):
        def _create(self, model, input):
            self.calls += 1
            return SimpleNamespace(output_text=json.dumps({"pages": [{"page_index": 1, "findings": []}]}))

    ge.run_condition("B", pages, 1, 2, tmp_path / "raw", client=Partial([]), log=lambda m: None)
    record = json.loads(next((tmp_path / "raw").glob("*.json")).read_text())
    assert len(record["missing"]) == 1 and len(record["parsed"]) == 1


def test_missing_api_key(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(ge.GeminiEvalError, match="GEMINI_API_KEY"):
        ge.run_condition("B", make_pages(tmp_path, 2), 1, 2, tmp_path / "raw", log=lambda m: None)


def test_uses_the_products_model_fallback_chain(tmp_path, monkeypatch):
    monkeypatch.setattr(vision_ai, "MODEL_NAME", "m1")
    monkeypatch.setenv("GEMINI_FALLBACK_MODELS", "m2")
    monkeypatch.setattr(vision_ai.time, "sleep", lambda s: None)
    client = FakeClient([RuntimeError("503 UNAVAILABLE")] * 2 + [[]])
    ge.run_condition("B", make_pages(tmp_path, 2), 1, 2, tmp_path / "raw", client=client, log=lambda m: None)
    assert client.calls == 3


# ---------- v2: condition C2 and model recording ----------

RICH_DOM = {
    "title": "Sample page", "lang": "en",
    "headings": [], "links": [], "images": [],
    "formFields": [{"tag": "INPUT", "type": "text", "placeholder": None, "id": "n",
                    "ariaLabel": "ZZ-ARIA", "labels": ["ZZ-LABEL"]}],
    "buttons": [{"tag": "BUTTON", "text": "", "ariaLabel": "ZZ-BUTTON-NAME", "title": None}],
    "landmarks": [{"tag": "main", "role": None, "ariaLabel": None}],
}


def rich_pages(tmp_path):
    pages = make_pages(tmp_path, 2)
    for page in pages:
        page["dom_context"] = RICH_DOM
    return pages


def parts_text(condition, pages):
    return " ".join(p["text"] for p in ge.request_parts(condition, pages) if p["type"] == "text")


def test_c_keeps_the_original_context_shape(tmp_path):
    text = parts_text("C", rich_pages(tmp_path))
    for newer in ("ZZ-ARIA", "ZZ-LABEL", "ZZ-BUTTON-NAME", '"buttons"', '"landmarks"', '"lang"'):
        assert newer not in text
    assert '"placeholder"' in text and '"formFields"' in text


def test_c2_adds_buttons_lang_landmarks_and_field_labels(tmp_path):
    text = parts_text("C2", rich_pages(tmp_path))
    for newer in ("ZZ-ARIA", "ZZ-LABEL", "ZZ-BUTTON-NAME", '"buttons"', '"landmarks"', '"lang"'):
        assert newer in text


def test_c_and_c2_use_exactly_the_same_instructions(tmp_path):
    assert ge.build_prompt("C", 2) == ge.build_prompt("C2", 2)
    assert ge.EVIDENCE_SCOPE["C"] == ge.EVIDENCE_SCOPE["C2"]


def test_c2_never_leaks_names_or_urls(tmp_path):
    text = parts_text("C2", rich_pages(tmp_path))
    for secret in ("zz-secret", "/eval/", "localhost"):
        assert secret not in text


def test_unknown_condition_is_rejected(tmp_path):
    with pytest.raises(ge.GeminiEvalError, match="Unknown condition"):
        ge.run_condition("X", make_pages(tmp_path, 2), 1, 2, tmp_path / "raw", client=FakeClient([]), log=lambda m: None)


def test_the_answering_model_is_recorded(tmp_path, monkeypatch):
    monkeypatch.setattr(vision_ai, "MODEL_NAME", "model-a")
    ge.run_condition("C2", make_pages(tmp_path, 2), 1, 2, tmp_path / "raw", client=FakeClient([[]]), log=lambda m: None)
    record = json.loads(next((tmp_path / "raw").glob("*.json")).read_text())
    assert record["model_used"] == "model-a" and record["condition"] == "C2"
    assert ge.models_used(tmp_path / "raw") == {"model-a": 1}


def test_model_recorded_is_the_fallback_that_actually_answered(tmp_path, monkeypatch):
    monkeypatch.setattr(vision_ai, "MODEL_NAME", "model-a")
    monkeypatch.setenv("GEMINI_FALLBACK_MODELS", "model-b")
    monkeypatch.setattr(vision_ai.time, "sleep", lambda s: None)
    client = FakeClient([RuntimeError("503 UNAVAILABLE")] * 2 + [[]])
    ge.run_condition("B", make_pages(tmp_path, 2), 1, 2, tmp_path / "raw", client=client, log=lambda m: None)
    assert ge.models_used(tmp_path / "raw") == {"model-b": 1}


def test_older_cache_files_without_a_model_are_labelled_unknown(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "gemini_B_run1_batch1.json").write_text(json.dumps(
        {"condition": "B", "run": 1, "parsed": {}, "missing": []}))
    assert list(ge.models_used(raw)) == ["unknown (recorded before v2)"]
