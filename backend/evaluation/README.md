# Evaluation

Measures axe-core and Gemini against 14 planted accessibility defects on 16 pages
(`frontend/public/eval`, answer key in `ground_truth.json`, currently version 2).

| Condition | What it is |
|---|---|
| A | axe-core |
| B | Gemini, screenshot only |
| C | Gemini, screenshot + original HTML context + axe-core findings |
| C2 | Same prompt as C, with a richer HTML context (buttons and their ARIA names, page language, landmarks, field labels) |
| D | A and B combined |

C and C2 use the identical prompt and the same page order, so the difference between them is
the effect of the extra context alone.

## Run it (backend folder, venv active, `npm run dev` running in frontend)

```powershell
python -m evaluation.run_eval collect                            # axe-core + screenshots + HTML context (Chromium)
python -m evaluation.run_eval gemini --conditions B              # small smoke test (4 requests)
python -m evaluation.run_eval gemini --conditions B,C,C2 --runs 3  # the full measurement
python -m evaluation.run_eval score                              # offline: metrics.json + REPORT.md
```

* Every Gemini answer is cached in `results/raw/`, together with the model that answered. If a run
  stops (quota, outage), run the same command again: finished batches are not repeated.
* `score` needs no network and can be re-run any time.
* Unexpected findings are counted as false alarms. Review them in `results/REPORT.md`; if one is a
  real defect, add it under `accepted` in `adjudication.json` (with a reason) and run `score` again.
* Do not "fix" the pages in `frontend/public/eval`: they are the test.
* Cost: with the default batch size of 4, one run of one condition is 4 Gemini requests.

## History (keep this honest)

* **v1**: first measurement. Defects were flagged `visible_in_screenshot`, which wrongly counted
  missing alt text, empty links and skipped headings as visible.
* **v2**: defects are labelled by `evidence` (visual / inferable / code); the HTML context was enriched
  (condition C2) after v1 showed the AI could not see button names, page language or landmarks; the
  model that answers each batch is now recorded; one genuine accidental defect (non-descriptive link
  text on the `no-focus` page, found by Gemini) is accepted in `adjudication.json`.
  The relabelling and C2 were decided after seeing v1 results on the same pages, so they may flatter
  the numbers. Keep a copy of the v1 report (`results_v1/`) next to the new one.
