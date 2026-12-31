"""Build the frozen synthetic holdout. Keep it separate from prompt tuning."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "frontend" / "public" / "holdout"
TRUTH = Path(__file__).with_name("holdout_truth.json")

CASES = {
    "missing-alt": ('<img width="120" height="60" src="data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 width=%27120%27 height=%2760%27%3E%3Crect width=%27120%27 height=%2760%27 fill=%27teal%27/%3E%3C/svg%3E">', ["image-alt"], "detect", "code"),
    "low-contrast": ('<p style="color:#bcbcbc;background:#fff">Important opening hours</p>', ["color-contrast"], "detect", "visual"),
    "unlabeled-form-field": ('<input type="email">', ["label"], "detect", "inferable"),
    "empty-link": ('<a href="#details" style="display:inline-block;width:30px;height:30px"></a>', ["link-name"], "detect", "code"),
    "empty-button": ('<button style="width:32px;height:32px"></button>', ["button-name"], "detect", "inferable"),
    "missing-lang": ("", ["html-has-lang"], "detect", "code"),
    "missing-title": ("", ["document-title"], "detect", "code"),
    "heading-structure": ("<h3>Details</h3>", ["heading-order"], "detect", "code"),
    "missing-landmarks": ("", ["landmark-one-main", "region"], "detect", "code"),
    "small-text": ('<p style="font-size:10px">Additional collection notes</p>', [], "none", "visual"),
    "color-only": ('<p>Availability</p><span style="display:inline-block;width:14px;height:14px;background:green"></span> / <span style="display:inline-block;width:14px;height:14px;background:red"></span><p>Green means available, red means unavailable.</p>', [], "none", "visual"),
    "focus-indicator": ('<button style="outline:none;box-shadow:none">Continue</button>', [], "none", "code"),
    "small-target": ('<button style="width:14px;height:14px;padding:0;font-size:8px" aria-label="Next">›</button><button style="width:14px;height:14px;padding:0;font-size:8px" aria-label="Previous">‹</button>', ["target-size"], "uncertain", "visual"),
}


def build():
    OUT.mkdir(parents=True, exist_ok=True)
    names = list(CASES)
    pages = []
    themes = ["Harbour library", "Garden centre", "Museum archive", "Community studio",
              "Rail timetable", "Learning hub", "Local market", "Visitor centre"]
    for index in range(40):
        categories = ([names[index % len(names)]] if index < 26 else
                      [names[(index - 26) % len(names)], names[(index - 21) % len(names)]]
                      if index < 34 else [])
        theme = themes[index % len(themes)]
        lang = "" if "missing-lang" in categories else ' lang="en"'
        title = "" if "missing-title" in categories else f"<title>{theme} {index + 1}</title>"
        content = "".join(CASES[c][0] for c in categories)
        main_open, main_close = ("", "") if "missing-landmarks" in categories else ("<main>", "</main>")
        html = (f'<!doctype html><html{lang}><head><meta charset="utf-8">{title}'
                '<meta name="viewport" content="width=device-width, initial-scale=1">'
                '<style>body{font:16px/1.5 Arial,sans-serif;color:#17231d;background:white;'
                'max-width:760px;margin:32px auto;padding:16px}button,input{font:inherit}'
                'a{color:#174a35}</style></head><body>'
                f'{main_open}<h1>{theme}</h1><p>Explore the latest information and services.</p>'
                f'{content}<p id="details">Visit during opening hours.</p>{main_close}</body></html>')
        page_id = f"page-{index + 1:02}"
        (OUT / f"{page_id}.html").write_text(html, encoding="utf-8")
        defects = []
        for category in categories:
            _, rules, expectation, evidence = CASES[category]
            defects.append({"id": f"{page_id}-{category}", "category": category,
                            "wcag": "review", "axe_rules": rules,
                            "axe_expectation": expectation, "evidence": evidence})
        pages.append({"id": page_id, "path": f"/holdout/{page_id}.html", "defects": defects})
    truth = {"version": 1, "description": "Synthetic holdout; freeze before prompt tuning.", "pages": pages}
    TRUTH.write_text(json.dumps(truth, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    build()
