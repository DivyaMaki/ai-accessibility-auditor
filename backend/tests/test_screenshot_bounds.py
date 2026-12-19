import struct

from scan import capture_screenshot, collect_screenshot_bounds


def test_bounds_are_attached_to_matching_simple_targets():
    class Page:
        def evaluate(self, script, selectors):
            assert selectors == ["img.hero", "#missing"]
            return [{"x": 12, "y": 34, "width": 80, "height": 40}, None]

    elements = [{"target": ["img.hero"]}, {"target": ["#missing"]},
                {"target": ["iframe", "button"]}]
    collect_screenshot_bounds(Page(), [{"affectedElements": elements}])
    assert elements[0]["screenshot_bounds"]["y"] == 34
    assert "screenshot_bounds" not in elements[1]
    assert "screenshot_bounds" not in elements[2]


def test_capture_records_actual_png_dimensions(tmp_path):
    class Page:
        def evaluate(self, script):
            return 900

        def screenshot(self, path, **options):
            with open(path, "wb") as image:
                image.write(b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + struct.pack(">II", 1440, 900))

    metadata = {}
    assert capture_screenshot(Page(), tmp_path / "page.png", metadata)
    assert metadata == {"width": 1440, "height": 900, "origin": {"x": 0, "y": 0}}
