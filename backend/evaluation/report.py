"""Turn evaluation results into a Markdown report."""

from evaluation.metrics import CONDITION_NAMES


def pct(value):
    return "n/a" if value is None else f"{value * 100:.0f}%"


def interval(ci):
    return "" if not ci else f" ({ci[0] * 100:.0f}–{ci[1] * 100:.0f}%)"


def spread(summary, field):
    value = summary[field]
    if value is None:
        return "n/a"
    if summary["runs"] > 1 and summary[f"{field}_min"] is not None:
        return f"{pct(value)} [{pct(summary[f'{field}_min'])}–{pct(summary[f'{field}_max'])}]"
    return pct(value)


def _count(value):
    if value is None:
        return "n/a"
    return f"{value:.1f}".rstrip("0").rstrip(".")


def detection_cell(condition, summary, defect_id):
    entry = summary["stability"].get(defect_id)
    if entry is None:
        return "–"
    if condition == "A" or summary["runs"] == 1:
        return "✔" if entry["found_in"] else "✘"
    return f"{entry['found_in']}/{summary['runs']}"


def build_report(meta, truth, evaluation, collected_meta=None):
    order = [c for c in ("A", "B", "C", "C2", "D") if c in evaluation]
    lines = ["# Accessibility auditor: evaluation report", ""]

    pages = len(truth["pages"])
    defects = sum(len(p["defects"]) for p in truth["pages"])
    clean = sum(1 for p in truth["pages"] if not p["defects"])
    lines += [
        f"Benchmark: **{pages} pages**, **{defects} planted defects** "
        f"({clean} clean control pages). Answer key: `backend/evaluation/ground_truth.json`.",
        "",
    ]

    if collected_meta:
        lines += [
            f"Collected {collected_meta['collected_at'][:10]} · axe-core {collected_meta['axe_core_version']} · "
            f"Chromium {collected_meta['chromium_version']} · viewport {collected_meta['viewport']}",
            "",
        ]
    if meta.get("models"):
        lines += [f"Gemini models configured: {', '.join(meta['models'])} · batch size {meta['batch_size']}", ""]
    if meta.get("models_used"):
        answered = ", ".join(f"{name} ×{count}" for name, count in sorted(meta["models_used"].items()))
        lines += [f"Batches answered by: {answered}", ""]

    # --- overall table
    lines += ["## Overall results", "",
              "| Condition | Runs | Defects found | Missed | False alarms | Precision | Recall | F1 |",
              "|---|---|---|---|---|---|---|---|"]
    for c in order:
        s = evaluation[c]["summary"]
        lines.append(
            f"| **{c}** {CONDITION_NAMES[c]} | {s['runs']} | {_count(s['tp'])} / {defects} | {_count(s['fn'])} | "
            f"{_count(s['fp'])} | {spread(s, 'precision')} | "
            f"{spread(s, 'recall')}{interval(s['recall_ci'])} | {spread(s, 'f1')} |"
        )
    lines += ["",
              "Recall = planted defects found ÷ planted defects. Precision = findings that match a planted "
              "defect ÷ all findings. False alarms = findings that do not match a planted defect. "
              "Intervals are 95% Wilson intervals; with this few defects they are wide, so treat "
              "differences of one or two defects as noise. Multi-run cells show mean [min–max].", ""]

    # --- what each kind of defect needs
    evidence_types = [("visual", "Visually determinable"),
                      ("inferable", "Inferable from appearance"),
                      ("code", "Code-only")]
    counts = {key: sum(1 for p in truth["pages"] for d in p["defects"] if d.get("evidence") == key)
              for key, _ in evidence_types}
    lines += ["## What each kind of defect needs", "",
              "**Visual**: a screenshot alone can show it (e.g. low contrast). **Inferable**: a screenshot "
              "suggests it, but an invisible ARIA name could hide the problem, so a hit is an educated guess. "
              "**Code-only**: only the page code can show it (alt text, `lang`, headings). This grouping was "
              "introduced after the first results (post hoc); see the changelog in `ground_truth.json`.", "",
              "| Condition | " + " | ".join(f"{label} ({counts[key]})" for key, label in evidence_types) + " |",
              "|---|---|---|---|"]
    for c in order:
        s_ = evaluation[c]["summary"]
        lines.append(f"| **{c}** {CONDITION_NAMES[c]} | " +
                     " | ".join(spread(s_, f"recall_{key}") for key, _ in evidence_types) + " |")
    lines.append("")

    # --- does richer context help?
    if "C" in evaluation and "C2" in evaluation:
        c, c2 = evaluation["C"]["summary"], evaluation["C2"]["summary"]
        lines += ["## Does richer HTML context help? (C vs C2)", "",
                  "Same prompt, same pages, same page order; only the HTML context differs. C2 adds buttons with "
                  "their ARIA names, the page language, landmarks and field labels. That context was designed after "
                  "seeing C's mistakes on this same benchmark, so the improvement is likely overstated; confirming "
                  "it needs pages that were not used to design it.", "",
                  "| | C | C2 |", "|---|---|---|",
                  f"| Defects found | {_count(c['tp'])} | {_count(c2['tp'])} |",
                  f"| False alarms | {_count(c['fp'])} | {_count(c2['fp'])} |",
                  f"| Precision | {spread(c, 'precision')} | {spread(c2, 'precision')} |",
                  f"| Recall | {spread(c, 'recall')} | {spread(c2, 'recall')} |", ""]
        changed = [(k, c["stability"][k]["found_in"], c2["stability"][k]["found_in"])
                   for k in c["stability"]
                   if k in c2["stability"] and c["stability"][k]["found_in"] != c2["stability"][k]["found_in"]]
        if changed:
            lines += ["Defects whose detection changed:", ""]
            lines += [f"- `{k}`: found in {x}/{c['runs']} runs with C, {y}/{c2['runs']} with C2"
                      for k, x, y in changed]
        else:
            lines += ["No defect's detection changed."]
        lines.append("")

    # --- clean pages
    lines += ["## False alarms on clean control pages", "",
              "| Condition | Clean pages flagged | Findings on clean pages |", "|---|---|---|"]
    for c in order:
        s = evaluation[c]["summary"]
        lines.append(f"| **{c}** {CONDITION_NAMES[c]} | {_count(s['clean_pages_flagged'])} of {s['clean_pages']} | {_count(s['clean_findings'])} |")
    lines.append("")

    # --- per defect matrix
    lines += ["## Per-defect detection", "",
              "✔ found · ✘ missed · k/n = found in k of n runs.", "",
              "| Page | Category | Evidence | " + " | ".join(f"**{c}**" for c in order) + " |",
              "|---|---|---|" + "---|" * len(order)]
    for page in truth["pages"]:
        for d in page["defects"]:
            cells = [detection_cell(c, evaluation[c]["summary"], d["id"]) for c in order]
            lines.append(f"| {page['id']} | {d['category']} | {d['evidence']} | " + " | ".join(cells) + " |")
    lines.append("")

    # --- what the AI adds
    if "A" in evaluation and "B" in evaluation:
        a = evaluation["A"]["summary"]["stability"]
        b = evaluation["B"]["summary"]["stability"]
        runs = evaluation["B"]["summary"]["runs"]
        only_ai = [k for k in b if b[k]["found_in"] * 2 > runs and not a[k]["found_in"]]
        only_axe = [k for k in a if a[k]["found_in"] and b.get(k, {"found_in": 0})["found_in"] * 2 <= runs]
        lines += ["## What each tool uniquely finds", "",
                  f"- **Gemini (screenshot only) found, axe-core missed** (found in more than half of runs): "
                  f"{', '.join(f'`{k}`' for k in only_ai) or 'none'}",
                  f"- **axe-core found, Gemini (screenshot only) missed:** "
                  f"{', '.join(f'`{k}`' for k in only_axe) or 'none'}", ""]

    # --- findings to adjudicate
    lines += ["## Unplanted findings to review", "",
              "Each one is counted as a false alarm. If one is a genuine defect that the page really has, add "
              "`{\"page\": ..., \"key\": ...}` to `adjudication.json` under `accepted` and re-run `score`; "
              "it is then excluded from the false-alarm count.", ""]
    shown = False
    for c in order:
        seen = set()
        rows = []
        for run in evaluation[c]["runs"]:
            for u in run["unplanted"]:
                marker = (u["page"], u["key"], u["label"])
                if marker not in seen:
                    seen.add(marker)
                    rows.append(u)
        if rows:
            shown = True
            lines += [f"**{c} {CONDITION_NAMES[c]}**", "", "| Page | Category | Detail |", "|---|---|---|"]
            lines += [f"| {u['page']} | {u['key']} | {u['label']} |" for u in rows]
            lines.append("")
    if not shown:
        lines += ["None.", ""]

    # --- limitations
    lines += ["## Method and limitations", "",
              "- Small benchmark: 14 defects on 16 synthetic pages. It shows which defect types each tool "
              "handles, not how it performs on the open web.",
              "- Page names, URLs and titles are hidden from Gemini; page copy is neutral; pages are shuffled "
              "between batches.",
              "- Gemini must pick from a fixed category list (which includes categories never planted) so that "
              "scoring is automatic. This is a structured variant of the product's free-text prompt, and the list "
              "may still nudge the model slightly.",
              "- Conditions C and C2 are given axe-core's own findings, so they are not independent of A.",
              "- The evidence grouping and the C2 context were both decided after seeing the first results on "
              "this same benchmark, so they may flatter the numbers; a fair confirmation needs fresh pages.",
              "- A strict category match is used: noticing an icon-only link but calling it a button counts as "
              "a miss plus a false alarm.",
              "- Gemini is not deterministic; results can change between runs and model versions.",
              "- A finding is a false alarm unless it matches a planted defect on that page or has been "
              "accepted in `adjudication.json`.", ""]

    return "\n".join(lines)
