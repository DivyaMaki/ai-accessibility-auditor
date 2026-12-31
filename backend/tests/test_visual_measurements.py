import pytest

from services.visual_measurements import collect_measurements, contrast_ratio, verify_observation


def test_contrast_ratio_and_unsupported_colors():
    assert contrast_ratio("rgb(0, 0, 0)", "rgb(255, 255, 255)") == pytest.approx(21)
    assert contrast_ratio("rgb(255, 255, 255)", "rgb(255, 255, 255)") == pytest.approx(1)
    assert contrast_ratio("rgba(0, 0, 0, 0.5)", "rgb(255, 255, 255)") is None
    assert contrast_ratio("rgb(0, 0, 0)", None) is None


def test_measurement_status_respects_text_size_and_missing_evidence():
    item = {"id": "m1", "selector": "p", "font_size": 16, "font_weight": "400",
            "contrast_ratio": 3.5}
    assert verify_observation("contrast", "m1", [item])["status"] == "measurement_supports"
    item["font_size"] = 24
    assert verify_observation("contrast", "m1", [item])["status"] == "measurement_does_not_support"
    assert verify_observation("contrast", "missing", [item])["status"] == "needs_review"


def test_target_size_is_advisory_and_font_size_needs_review():
    item = {"id": "m1", "selector": "button", "interactive": True,
            "width": 14, "height": 14, "font_size": 10}
    result = verify_observation("target_size", "m1", [item])
    assert result["status"] == "measurement_supports"
    assert "exceptions" in result["detail"]
    assert verify_observation("font_size", "m1", [item])["status"] == "needs_review"


def test_collection_failure_does_not_break_scan():
    class Page:
        def evaluate(self, script):
            raise RuntimeError("page unavailable")
    assert collect_measurements(Page()) == []
