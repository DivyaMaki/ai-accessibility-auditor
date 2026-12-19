from rerun_ai import build_vision_pages


def stored_page(name, status):
    return {
        "url": f"http://x/{name}",
        "title": name,
        "screenshot": f"{name}.png",
        "accessibility": {"violations": [{"id": "image-alt"}]},
        "vision_ai": {"status": status},
    }


def test_only_incomplete_pages_are_rebuilt(tmp_path):
    pages = [stored_page("a", "completed"), stored_page("b", "failed"),
             stored_page("c", "failed")]
    rebuilt = build_vision_pages(pages, screenshot_dir=tmp_path)
    assert [p["page_url"] for p in rebuilt] == ["http://x/b", "http://x/c"]
    assert rebuilt[0]["screenshot_path"] == tmp_path / "b.png"
    assert rebuilt[0]["axe_findings"] == [{"id": "image-alt"}]


def test_page_without_vision_key_counts_as_incomplete(tmp_path):
    page = stored_page("a", "x")
    del page["vision_ai"]
    assert len(build_vision_pages([page], screenshot_dir=tmp_path)) == 1


def test_nothing_to_rerun_when_all_completed(tmp_path):
    assert build_vision_pages([stored_page("a", "completed")], tmp_path) == []
