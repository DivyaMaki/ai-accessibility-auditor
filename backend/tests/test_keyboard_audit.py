from services.keyboard_audit import audit_keyboard


class FakePage:
    def __init__(self, observations):
        self.observations = iter(observations)
        self.keyboard = self
        self.presses = 0

    def press(self, key):
        assert key == "Tab"
        self.presses += 1

    def evaluate(self, script):
        value = next(self.observations)
        if isinstance(value, Exception):
            raise value
        return value


def focus(selector, outline=False, shadow=False):
    return {"selector": selector, "tag": "button", "label": selector,
            "outline": outline, "shadow": shadow}


def test_records_focus_and_flags_only_missing_indicators():
    page = FakePage([focus("a", outline=True), focus("b"), focus("c", shadow=True), None])
    result = audit_keyboard(page)
    assert result["stop_reason"] == "document_or_browser"
    assert [s["needs_indicator_review"] for s in result["steps"]] == [False, True, False]
    assert page.presses == 4


def test_repeated_focus_and_step_limit_are_bounded():
    result = audit_keyboard(FakePage([focus("a"), focus("a")]))
    assert result["stop_reason"] == "repeated_focus"
    assert len(result["steps"]) == 1
    result = audit_keyboard(FakePage([focus("a"), focus("b")]), max_steps=2)
    assert result["stop_reason"] == "step_limit"


def test_failure_preserves_observations():
    result = audit_keyboard(FakePage([focus("a"), RuntimeError("page changed")]))
    assert result["status"] == "partial"
    assert result["stop_reason"] == "check_error"
    assert len(result["steps"]) == 1
