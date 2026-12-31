from evaluation.holdout import ROOT, TRUTH, load_json


def test_holdout_pages_and_defect_ids_are_unique():
    truth = load_json(TRUTH)
    pages = truth["pages"]
    assert len(pages) == 40
    assert len({p["id"] for p in pages}) == len(pages)
    assert sum(not p["defects"] for p in pages) == 6
    ids = [d["id"] for p in pages for d in p["defects"]]
    assert len(ids) == len(set(ids))
    for page in pages:
        assert (ROOT / "frontend" / "public" / page["path"].lstrip("/")).is_file()
        assert len({d["category"] for d in page["defects"]}) == len(page["defects"])
