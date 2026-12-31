# AI Website Accessibility Auditor

[![CI](https://github.com/DivyaMaki/ai-accessibility-auditor/actions/workflows/ci.yml/badge.svg)](https://github.com/DivyaMaki/ai-accessibility-auditor/actions/workflows/ci.yml)

Scan a website, find accessibility problems, and get plain-language fixes. It combines a rule engine
([axe-core](https://github.com/dequelabs/axe-core)) with a vision model (Google Gemini), and **measures
how much each one actually contributes** on a benchmark of planted defects.

![Accessibility report for the W3C before demo](docs/screenshots/w3c-report.png)

## What it does

- Crawls up to 10 pages of a site with **Playwright**, takes screenshots, runs **axe-core**.
- Sends the screenshots (plus page context) to **Gemini** for visual problems axe cannot see.
- Turns findings into structured recommendations with WCAG references and affected selectors.
- Highlights affected elements on screenshots and records up to 30 Tab stops per page.
- Displays structured AI observations with evidence, suggested fixes, possible axe-core overlap,
  and limited DOM measurements for contrast and target size.
- Scores every page and scan (0-100), stores history in **MongoDB**, serves it through a **FastAPI** API.
- **React** dashboard: start a scan from a URL, watch live progress, review findings next to the screenshot,
  retry the AI step if the model is overloaded, export JSON.
- The dashboard itself passes an automated axe-core audit.

## Architecture

```mermaid
flowchart LR
    U([User]) --> FE[React dashboard]
    FE -- "POST /scans" --> API[FastAPI]
    API -- spawns --> W[Scan worker process]
    W --> PW[Playwright + Chromium]
    PW --> AX[axe-core findings]
    PW --> SS[Screenshots]
    SS --> G[Gemini vision]
    AX --> REC[Recommendation engine]
    G --> REC
    REC --> DB[(MongoDB)]
    API <--> DB
    FE -- "GET /scans, /status" --> API
```

Design decisions worth knowing about:

| Decision | Why |
|---|---|
| Scans run in a **separate process** | Keeps Playwright away from the web server's event loop (a known problem on Windows) and means a crashing scan cannot take the API down. |
| axe-core and Gemini results are kept **separate** | Gemini's observations are advisory, not confirmed WCAG violations. |
| Every Gemini call has **model fallback, a hard timeout and retries** | During development the primary model returned 503s and hung for minutes; a scan now always ends as `completed` or `failed`, and `rerun_ai.py` retries only the AI step. |
| **SSRF protection**, one-scan-at-a-time, per-IP and daily limits | A public "scan any URL" endpoint is an attack surface and a cost risk. |
| Evaluation results are **cached on disk** | An API outage or quota error never wastes finished Gemini calls. |

## Does the AI actually help? (the benchmark)

`backend/evaluation` holds 16 pages (14 with one planted defect each, 2 clean controls) and an answer key.
Each configuration was scored on how many defects it found and how many false alarms it raised
(Gemini rows: mean of 3 runs; `gemini-3.5-flash` was the primary model with a fallback configured, and the answering model was recorded only for the richer-context runs).

| Configuration | Defects found (of 14) | False alarms | Precision | Recall |
|---|---|---|---|---|
| axe-core alone | 9 | 0 | 100% | 64% |
| Gemini, screenshot only | 6.3 | 1.7 | 79% | 45% |
| Gemini + page code + axe results | 12.3 | 0.7 | 95% | 88% |
| Gemini + richer page code + axe results | **12.7** | **0** | 100% | **90%** |

The two tools are **complementary**. Grouping defects by what is needed to establish them:

| Defect type | axe-core | Gemini, screenshot only |
|---|---|---|
| Visual (4): low contrast, tiny text, colour-only meaning, tiny click targets | 25% | 83% |
| Inferable from appearance (3): unlabelled fields, icon-only button | 67% | 100% |
| Code-only (7): alt text, link/page names, `lang`, headings, landmarks, focus outline | 86% | 0% |

What this means: axe-core is excellent at code-level problems and blind to appearance; a screenshot model is the
reverse. Giving the model the page code *and* the screenshot gets most of both, and adding button names, page
language and landmarks to that context removed the false alarms the earlier version produced.

**Read the numbers honestly.** It is a small, synthetic benchmark (14 defects), so the confidence intervals are wide
(axe-core recall 39-84%). The evidence grouping and the richer context were chosen *after* seeing the first results
on the same pages, which can flatter them; this is documented in the report and the answer key's changelog. No
configuration found the removed keyboard-focus outline. The full report, with a per-defect table and every
false alarm, is in [`backend/evaluation/results/REPORT.md`](backend/evaluation/results/REPORT.md).

CI re-runs the deterministic part of this benchmark (axe-core against the answer key, no API key needed) on every push.

### Separate holdout and real-page comparison

The [synthetic holdout](backend/evaluation/holdout_results/REPORT.md) contains 40 pages,
42 planted defects and six clean controls. axe-core found 30 of 42 defects
(71.4% recall, 100% precision). Gemini has not been measured on this holdout.
The pages share templates and do not establish real-world accuracy.
See the [evaluation guide](backend/evaluation/README.md) for commands.

In a manual demo of the W3C Before and After pages, the auditor scored the
inaccessible homepage 0/100 and the accessible homepage 86/100, with 7 and 2
flagged rules respectively. These are project-specific scores. The crawler also
included W3C navigation pages, which affected the overall scan scores.

## Quick start (local)

Requirements: Python 3.11+, Node 22+, MongoDB running on `localhost:27017`.

```powershell
# backend
cd backend
python -m venv .venv ; .\.venv\Scripts\Activate.ps1      # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
python -m playwright install chromium
copy .env.example .env                                   # then add your GEMINI_API_KEY
python -m uvicorn main:app --reload

# frontend (second terminal)
cd frontend
npm install
npm run dev
```

Open <http://localhost:5173/dashboard>, click **Use the sample website**, and start a scan. Without a Gemini key,
tick **Skip AI analysis**.

## Run with Docker

```bash
cp .env.example .env          # add GEMINI_API_KEY (optional)
docker compose up --build
```

Dashboard: <http://localhost:8080/dashboard>. To scan the bundled sample from inside the stack use
`http://frontend/sample`. See [DEPLOYMENT.md](DEPLOYMENT.md) for a public deployment.

## Tests

```powershell
cd backend ; python -m pytest          # ~155 tests (Gemini and MongoDB are mocked)
cd frontend ; npm test                 # ~65 tests, including an axe-core audit of the dashboard
```

Run the benchmark yourself (frontend dev server running):

```powershell
cd backend
python -m evaluation.run_eval collect
python -m evaluation.run_eval gemini --conditions B,C,C2 --runs 3     # uses your Gemini quota
python -m evaluation.run_eval score
```

## API

| Endpoint | Purpose |
|---|---|
| `POST /scans` | Queue a scan `{url, max_pages, skip_ai}` |
| `GET /scans/{id}/status` | Progress: queued, crawling, AI analysis, done |
| `GET /scans`, `GET /scans/{id}` | History and the full report (with scores and screenshot URLs) |
| `POST /scans/{id}/rerun-ai` | Retry only the Gemini step |
| `DELETE /scans/{id}` | Delete a scan and its screenshots |
| `GET /dashboard/summary` | Totals, severity counts, average score |

Interactive docs at `/docs`. Scoring: `100 - sum(severity weight x (1 + ln(affected elements)))` per page,
weights Critical 10, High 6, Medium 3, Low 1. It is a transparent heuristic, not a WCAG conformance level.

## Configuration

| Variable | Purpose |
|---|---|
| `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_FALLBACK_MODELS`, `GEMINI_TIMEOUT_SECONDS` | Vision model, fallbacks, per-model time limit |
| `MONGO_URI`, `MONGO_DB` | Database |
| `ALLOWED_ORIGINS` | CORS origins for the frontend |
| `ALLOW_PRIVATE_URLS` | `false` on a public server (blocks scanning internal addresses) |
| `ADMIN_API_KEY` | When set, deleting scans and re-running AI require the `X-API-Key` header |
| `TRUST_PROXY` | `true` behind a reverse proxy, so rate limits use `X-Forwarded-For` |
| `SCANS_PER_HOUR_PER_IP`, `MAX_SCANS_PER_DAY` | Rate limits (0 disables) |
| `DISABLE_AI` | `true` = never call Gemini |
| `AXE_SCRIPT_PATH`, `CHROMIUM_NO_SANDBOX` | Used by the Docker image |
| `VITE_API_URL` (frontend) | API address baked into the build |

## Project layout

```
backend/    FastAPI app, scanner (scan.py), Gemini + recommendation services, evaluation/, tests/
frontend/   React + Vite dashboard, the sample site, and the benchmark pages (public/eval)
.github/    CI: tests, lint, build, benchmark gate, Docker builds
```

## Limitations and next steps

- Both benchmarks are synthetic. Independently labelled real pages are needed to assess generalisation.
- Tab checks look for outlines and shadows. Other indicators, focus order and keyboard traps need human review.
- AI measurements cover simple rendered colors and target dimensions. Complex backgrounds, target-size exceptions
  and readability judgments need review.
- The richer-context result needs Gemini evaluation on the separate holdout.
- Screenshots live on the server's disk; a production setup would use object storage.
- Gemini output is non-deterministic and model-dependent; treat its findings as advice to verify.
