import scan
from scan import capture_screenshot
from services.vision_ai import attach_vision_results
from rerun_ai import build_vision_pages


class FakePage:
    def __init__(self, failures, height=20000):
        self.failures = failures      # how many screenshot calls fail first
        self.calls = []
        self.height = height

    def evaluate(self, script):
        return self.height

    def screenshot(self, path, **options):
        self.calls.append(options)
        if len(self.calls) <= self.failures:
            raise RuntimeError("Page.screenshot: Unable to capture screenshot\nCall log:")


def test_full_page_succeeds_first_try(tmp_path):
    page = FakePage(failures=0)
    assert capture_screenshot(page, tmp_path / "a.png") is True
    assert len(page.calls) == 1


def test_falls_back_to_height_capped_clip(tmp_path):
    page = FakePage(failures=1, height=20000)
    assert capture_screenshot(page, tmp_path / "a.png") is True
    assert page.calls[1]["clip"]["height"] == 6000


def test_falls_back_to_viewport_only(tmp_path):
    page = FakePage(failures=2)
    assert capture_screenshot(page, tmp_path / "a.png") is True
    assert page.calls[2] == {"full_page": False}


def test_returns_false_when_every_attempt_fails(tmp_path):
    assert capture_screenshot(FakePage(failures=99), tmp_path / "a.png") is False


def test_page_without_screenshot_keeps_axe_and_explains():
    report = {"url": "u", "screenshot": None,
              "accessibility": {"violationCount": 4}}
    attach_vision_results([report], {}, "some gemini error")
    assert report["accessibility"]["violationCount"] == 4
    assert "No screenshot" in report["vision_ai"]["error"]


def test_rerun_skips_pages_with_no_screenshot(tmp_path):
    page = {"url": "u", "screenshot": None, "vision_ai": {"status": "failed"}}
    assert build_vision_pages([page], tmp_path) == []


def test_inspector_script_collects_the_context_the_ai_was_missing():
    for needed in ("buttons", "landmarks", "lang", "labels", "ariaLabel"):
        assert needed in scan.PAGE_INFO_SCRIPT


def test_inspect_page_runs_the_shared_script_and_adds_axe_results(monkeypatch):
    seen = {}

    class FakePage:
        def goto(self, url, wait_until=None):
            seen["url"] = url

        def wait_for_timeout(self, ms):
            pass

        def evaluate(self, script):
            seen["script"] = script
            return {"title": "T", "lang": "en"}

    monkeypatch.setattr(scan, "analyze_accessibility", lambda page: {"violations": []})
    data = scan.inspect_page(FakePage(), "http://x/a")

    assert seen["script"] == scan.PAGE_INFO_SCRIPT and seen["url"] == "http://x/a"
    assert data["url"] == "http://x/a" and data["accessibility"] == {"violations": []} and data["lang"] == "en"


def test_axe_path_and_sandbox_are_configurable(monkeypatch):
    import importlib
    monkeypatch.setenv("AXE_SCRIPT_PATH", "/app/vendor/axe.min.js")
    reloaded = importlib.reload(scan)
    assert str(reloaded.AXE_SCRIPT).replace("\\", "/") == "/app/vendor/axe.min.js"
    assert reloaded.launch_args() == []

    monkeypatch.setenv("CHROMIUM_NO_SANDBOX", "1")
    assert reloaded.launch_args() == ["--no-sandbox", "--disable-dev-shm-usage"]

    monkeypatch.delenv("AXE_SCRIPT_PATH")
    monkeypatch.delenv("CHROMIUM_NO_SANDBOX")
    importlib.reload(scan)
