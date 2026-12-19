# Accessibility auditor: evaluation report

Benchmark: **16 pages**, **14 planted defects** (2 clean control pages). Answer key: `backend/evaluation/ground_truth.json`.

Collected 2026-12-14 · axe-core 4.14.1 · Chromium 156.0.8078.4 · viewport 1440x900

Gemini models configured: gemini-3.5-flash, gemini-3.6-flash · batch size 4

Batches answered by: gemini-3.5-flash ×12, unknown (recorded before v2) ×24

## Overall results

| Condition | Runs | Defects found | Missed | False alarms | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|
| **A** axe-core | 1 | 9 / 14 | 5 | 0 | 100% | 64% (39–84%) | 78% |
| **B** Gemini, screenshot only | 3 | 6.3 / 14 | 7.7 | 1.7 | 79% [75%–88%] | 45% [43%–50%] | 58% [55%–64%] |
| **C** Gemini, screenshot + HTML + axe results | 3 | 12.3 / 14 | 1.7 | 0.7 | 95% [92%–100%] | 88% [86%–93%] | 91% [89%–96%] |
| **C2** Gemini, screenshot + richer HTML + axe results | 3 | 12.7 / 14 | 1.3 | 0 | 100% [100%–100%] | 90% [86%–93%] | 95% [92%–96%] |
| **D** axe-core + Gemini B (union) | 3 | 12.3 / 14 | 1.7 | 1.7 | 88% [86%–93%] | 88% [86%–93%] | 88% [86%–93%] |

Recall = planted defects found ÷ planted defects. Precision = findings that match a planted defect ÷ all findings. False alarms = findings that do not match a planted defect. Intervals are 95% Wilson intervals; with this few defects they are wide, so treat differences of one or two defects as noise. Multi-run cells show mean [min–max].

## What each kind of defect needs

**Visual**: a screenshot alone can show it (e.g. low contrast). **Inferable**: a screenshot suggests it, but an invisible ARIA name could hide the problem, so a hit is an educated guess. **Code-only**: only the page code can show it (alt text, `lang`, headings). This grouping was introduced after the first results (post hoc); see the changelog in `ground_truth.json`.

| Condition | Visually determinable (4) | Inferable from appearance (3) | Code-only (7) |
|---|---|---|---|
| **A** axe-core | 25% | 67% | 86% |
| **B** Gemini, screenshot only | 83% [75%–100%] | 100% [100%–100%] | 0% [0%–0%] |
| **C** Gemini, screenshot + HTML + axe results | 83% [75%–100%] | 100% [100%–100%] | 86% [86%–86%] |
| **C2** Gemini, screenshot + richer HTML + axe results | 92% [75%–100%] | 100% [100%–100%] | 86% [86%–86%] |
| **D** axe-core + Gemini B (union) | 83% [75%–100%] | 100% [100%–100%] | 86% [86%–86%] |

## Does richer HTML context help? (C vs C2)

Same prompt, same pages, same page order; only the HTML context differs. C2 adds buttons with their ARIA names, the page language, landmarks and field labels. That context was designed after seeing C's mistakes on this same benchmark, so the improvement is likely overstated; confirming it needs pages that were not used to design it.

| | C | C2 |
|---|---|---|
| Defects found | 12.3 | 12.7 |
| False alarms | 0.7 | 0 |
| Precision | 95% [92%–100%] | 100% [100%–100%] |
| Recall | 88% [86%–93%] | 90% [86%–93%] |

Defects whose detection changed:

- `small-text-1`: found in 3/3 runs with C, 2/3 with C2
- `tiny-targets-1`: found in 1/3 runs with C, 3/3 with C2

## False alarms on clean control pages

| Condition | Clean pages flagged | Findings on clean pages |
|---|---|---|
| **A** axe-core | 0 of 2 | 0 |
| **B** Gemini, screenshot only | 0.3 of 2 | 0.3 |
| **C** Gemini, screenshot + HTML + axe results | 0 of 2 | 0 |
| **C2** Gemini, screenshot + richer HTML + axe results | 0 of 2 | 0 |
| **D** axe-core + Gemini B (union) | 0.3 of 2 | 0.3 |

## Per-defect detection

✔ found · ✘ missed · k/n = found in k of n runs.

| Page | Category | Evidence | **A** | **B** | **C** | **C2** | **D** |
|---|---|---|---|---|---|---|---|
| missing-alt | missing-alt | code | ✔ | 0/3 | 3/3 | 3/3 | 3/3 |
| low-contrast | low-contrast | visual | ✔ | 3/3 | 3/3 | 3/3 | 3/3 |
| placeholder-only | unlabeled-form-field | inferable | ✘ | 3/3 | 3/3 | 3/3 | 3/3 |
| no-label | unlabeled-form-field | inferable | ✔ | 3/3 | 3/3 | 3/3 | 3/3 |
| empty-link | empty-link | code | ✔ | 0/3 | 3/3 | 3/3 | 3/3 |
| empty-button | empty-button | inferable | ✔ | 3/3 | 3/3 | 3/3 | 3/3 |
| missing-lang | missing-lang | code | ✔ | 0/3 | 3/3 | 3/3 | 3/3 |
| missing-title | missing-title | code | ✔ | 0/3 | 3/3 | 3/3 | 3/3 |
| heading-skip | heading-structure | code | ✔ | 0/3 | 3/3 | 3/3 | 3/3 |
| no-landmarks | missing-landmarks | code | ✔ | 0/3 | 3/3 | 3/3 | 3/3 |
| small-text | small-text | visual | ✘ | 3/3 | 3/3 | 2/3 | 3/3 |
| color-only | color-only | visual | ✘ | 3/3 | 3/3 | 3/3 | 3/3 |
| no-focus | focus-indicator | code | ✘ | 0/3 | 0/3 | 0/3 | 0/3 |
| tiny-targets | small-target | visual | ✘ | 1/3 | 1/3 | 3/3 | 1/3 |

## What each tool uniquely finds

- **Gemini (screenshot only) found, axe-core missed** (found in more than half of runs): `placeholder-only-1`, `small-text-1`, `color-only-1`
- **axe-core found, Gemini (screenshot only) missed:** `missing-alt-1`, `empty-link-1`, `missing-lang-1`, `missing-title-1`, `heading-skip-1`, `no-landmarks-1`

## Unplanted findings to review

Each one is counted as a false alarm. If one is a genuine defect that the page really has, add `{"page": ..., "key": ...}` to `adjudication.json` under `accepted` and re-run `score`; it is then excluded from the false-alarm count.

**B Gemini, screenshot only**

| Page | Category | Detail |
|---|---|---|
| tiny-targets | empty-button | Buttons without text or accessible labels |
| clean-article | low-contrast | Link text has low contrast |
| empty-link | empty-button | Button missing visible text label |
| tiny-targets | empty-button | Buttons have no visible text or icons |
| empty-link | empty-button | Button lacks text label |

**C Gemini, screenshot + HTML + axe results**

| Page | Category | Detail |
|---|---|---|
| tiny-targets | empty-button | Buttons missing text or accessible name |
| tiny-targets | empty-button | Buttons missing text or accessible labels |

**D axe-core + Gemini B (union)**

| Page | Category | Detail |
|---|---|---|
| tiny-targets | empty-button | Buttons without text or accessible labels |
| clean-article | low-contrast | Link text has low contrast |
| empty-link | empty-button | Button missing visible text label |
| tiny-targets | empty-button | Buttons have no visible text or icons |
| empty-link | empty-button | Button lacks text label |

## Method and limitations

- Small benchmark: 14 defects on 16 synthetic pages. It shows which defect types each tool handles, not how it performs on the open web.
- Page names, URLs and titles are hidden from Gemini; page copy is neutral; pages are shuffled between batches.
- Gemini must pick from a fixed category list (which includes categories never planted) so that scoring is automatic. This is a structured variant of the product's free-text prompt, and the list may still nudge the model slightly.
- Conditions C and C2 are given axe-core's own findings, so they are not independent of A.
- The evidence grouping and the C2 context were both decided after seeing the first results on this same benchmark, so they may flatter the numbers; a fair confirmation needs fresh pages.
- A strict category match is used: noticing an icon-only link but calling it a button counts as a miss plus a false alarm.
- Gemini is not deterministic; results can change between runs and model versions.
- A finding is a false alarm unless it matches a planted defect on that page or has been accepted in `adjudication.json`.
