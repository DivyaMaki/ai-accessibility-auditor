"""
Gemini conditions for the evaluation.

  B  screenshot only
  C  screenshot + page HTML context + axe-core findings (what the product sends)

Design choices that protect the validity of the results
  * pages are shown as "PAGE 1..n": no URLs, titles or file names reach the model
  * pages are shuffled (seeded) so clean pages are not bunched in one batch
  * the category list contains distractor categories that are never planted,
    so the list itself does not reveal what is wrong
  * every response is cached on disk: an outage or quota error costs nothing
    already completed, and a re-run resumes where it stopped
"""

import json
import os
import random
from datetime import datetime, timezone
from pathlib import Path

from services import vision_ai
from services.vision_ai import (
    _compact_axe_findings,
    _extract_json,
    _generate_with_model,
    _model_chain,
    _with_retry,
)

# category -> definition shown to the model
PLANTED_CATEGORIES = {
    "missing-alt": "An informative image has no text alternative.",
    "low-contrast": "Text is hard to read against its background (below WCAG AA 4.5:1).",
    "unlabeled-form-field": "A form field has no label (placeholder text alone is not a label).",
    "empty-link": "A link has no text or accessible name.",
    "empty-button": "A button has no text or accessible name.",
    "missing-lang": "The page does not declare its language.",
    "missing-title": "The page has no title.",
    "heading-structure": "Heading levels are skipped or illogical.",
    "missing-landmarks": "The page has no landmark regions (header, nav, main, footer).",
    "small-text": "Text is too small to read comfortably.",
    "color-only": "Meaning is conveyed by colour alone.",
    "focus-indicator": "Keyboard focus is not visibly indicated.",
    "small-target": "Interactive targets are too small to activate reliably.",
}

# Real WCAG problem types that are never planted in the suite.
DISTRACTOR_CATEGORIES = {
    "ambiguous-link-text": "Link text such as 'click here' does not describe its purpose.",
    "missing-table-headers": "A data table has no header cells.",
    "missing-error-messages": "Form errors are not explained in text.",
    "autoplay-media": "Audio or video starts playing automatically.",
    "keyboard-trap": "Keyboard focus cannot leave a component.",
    "missing-skip-link": "No way to skip repeated navigation.",
}

ALLOWED_CATEGORIES = set(PLANTED_CATEGORIES) | set(DISTRACTOR_CATEGORIES) | {"other"}

EVIDENCE_SCOPE = {
    "B": "visible in the screenshot (you cannot see the page's HTML)",
    "C": "in the screenshot, the HTML context or the automated findings provided",
    "C2": "in the screenshot, the HTML context or the automated findings provided",
}

# C and C2 share the exact same prompt; only the HTML context differs, so the
# difference between them measures the value of the extra context alone.
CONTEXT_CONDITIONS = ("C", "C2")
LEGACY_CONTEXT_KEYS = ("title", "headings", "links", "images", "formFields")
LEGACY_FIELD_KEYS = ("tag", "type", "placeholder", "id")


def context_for(condition, dom):
    """C = the context the product sent originally; C2 = the enriched context."""
    if condition == "C2":
        return dom

    legacy = {key: dom.get(key) for key in LEGACY_CONTEXT_KEYS}
    legacy["formFields"] = [
        {key: field.get(key) for key in LEGACY_FIELD_KEYS}
        for field in dom.get("formFields", [])
    ]
    return legacy

PROMPT = """You are an accessibility reviewer. You will be shown {count} webpages.
Review EACH page independently and report accessibility problems that you can
support with evidence {scope}.

For every problem, choose the single best category from this list
(use "other" only if none fits):
{categories}

Rules:
- Report a problem only if you can point to specific evidence.
- Do not report a category merely because it is in the list. Many pages have
  one problem or none; reporting nothing for a page is correct when you see no
  problem.
- Do not guess and do not invent problems.
- Treat every page independently and never mix findings between pages.

Return ONLY valid JSON, with no Markdown fences, in exactly this shape:
{{"pages": [{{"page_index": 1, "findings": [
  {{"category": "<category from the list>", "title": "short title",
    "evidence": "what you saw", "confidence": "High|Medium|Low"}}
]}}]}}
Include exactly one entry per page. Use an empty findings list when you see no
problems on a page.
"""


class GeminiEvalError(RuntimeError):
    pass


# ---------- planning ----------

def batch_plan(page_ids, batch_size, seed):
    """Seeded shuffle, then fixed-size batches covering every page once."""
    order = list(page_ids)
    random.Random(seed).shuffle(order)
    return [order[i:i + batch_size] for i in range(0, len(order), batch_size)]


def build_prompt(condition, count):
    categories = "\n".join(
        f"- {name}: {definition}"
        for name, definition in {**PLANTED_CATEGORIES, **DISTRACTOR_CATEGORIES}.items()
    )
    return PROMPT.format(count=count, scope=EVIDENCE_SCOPE[condition], categories=categories)


def request_parts(condition, batch):
    """
    The request as plain data (no API objects) so it can be inspected in tests.
    batch: list of {"id", "screenshot_path", "dom_context", "axe_findings"}.
    """
    parts = [{"type": "text", "text": build_prompt(condition, len(batch))}]

    for index, page in enumerate(batch, start=1):
        if condition in CONTEXT_CONDITIONS:
            context = {
                "page_index": index,
                "dom_context": context_for(condition, page["dom_context"]),
                "axe_findings_summary": _compact_axe_findings(page["axe_findings"]),
            }
            text = f"\n\nPAGE {index} CONTEXT:\n" + json.dumps(context, indent=2, ensure_ascii=False)
        else:
            text = f"\n\nPAGE {index}:"

        parts.append({"type": "text", "text": text})
        parts.append({"type": "image", "path": str(page["screenshot_path"])})

    return parts


# ---------- parsing ----------

def parse_response(text, batch):
    """-> (parsed {page_id: [findings]}, missing [page_id])"""
    result = _extract_json(text)
    parsed = {}

    for item in result.get("pages", []):
        index = item.get("page_index")

        if not isinstance(index, int) or not 1 <= index <= len(batch):
            continue

        page_id = batch[index - 1]["id"]

        if page_id in parsed:
            continue

        findings = []
        for raw in item.get("findings") or []:
            category = raw.get("category")
            confidence = str(raw.get("confidence", "")).capitalize()
            findings.append({
                "category": category if category in ALLOWED_CATEGORIES else "other",
                "title": str(raw.get("title", ""))[:200],
                "evidence": str(raw.get("evidence", ""))[:600],
                "confidence": confidence if confidence in ("High", "Medium", "Low") else "Unknown",
            })

        parsed[page_id] = findings

    missing = [page["id"] for page in batch if page["id"] not in parsed]
    return parsed, missing


# ---------- running (with an on-disk cache) ----------

def cache_path(raw_dir, condition, run, batch_index):
    return Path(raw_dir) / f"gemini_{condition}_run{run}_batch{batch_index}.json"


def _send(client, condition, batch):
    content = []

    for part in request_parts(condition, batch):
        if part["type"] == "text":
            content.append(part)
        else:
            uploaded = _with_retry(lambda p=part["path"]: client.files.upload(file=p))
            content.append({
                "type": "image",
                "uri": uploaded.uri,
                "mime_type": uploaded.mime_type,
                "resolution": "high",
            })

    response, model = _generate_with_model(client, content, len(batch))

    if not response.output_text:
        raise GeminiEvalError("Gemini returned an empty response.")

    return response.output_text, model


def run_condition(condition, pages, run, batch_size, raw_dir, client=None, log=print):
    """
    Run one condition once. Completed batches are read from the cache.
    Raises GeminiEvalError if a batch cannot be completed (already-finished
    batches stay cached, so a re-run resumes).
    """
    if condition not in EVIDENCE_SCOPE:
        raise GeminiEvalError(f"Unknown condition {condition!r}; use B, C or C2")

    Path(raw_dir).mkdir(parents=True, exist_ok=True)
    by_id = {page["id"]: page for page in pages}
    plan = batch_plan(by_id, batch_size, seed=run)
    results = []

    for index, ids in enumerate(plan, start=1):
        path = cache_path(raw_dir, condition, run, index)

        if path.exists():
            log(f"  condition {condition} run {run} batch {index}/{len(plan)}: cached")
            results.append(json.loads(path.read_text(encoding="utf-8")))
            continue

        if client is None:
            api_key = os.getenv("GEMINI_API_KEY")
            if not api_key:
                raise GeminiEvalError("GEMINI_API_KEY is missing from .env")
            client = vision_ai.genai.Client(api_key=api_key)

        batch = [by_id[page_id] for page_id in ids]
        log(f"  condition {condition} run {run} batch {index}/{len(plan)}: asking Gemini ({len(batch)} pages)...")

        try:
            text, model_used = _send(client, condition, batch)
            parsed, missing = parse_response(text, batch)
        except (Exception, KeyboardInterrupt) as error:
            raise GeminiEvalError(
                f"batch {index} of condition {condition} run {run} failed: "
                f"{str(error) or type(error).__name__}"
            ) from error

        record = {
            "condition": condition,
            "run": run,
            "batch": index,
            "page_order": ids,
            "models_configured": _model_chain(),
            "model_used": model_used,
            "created": datetime.now(timezone.utc).isoformat(),
            "raw_text": text,
            "parsed": parsed,
            "missing": missing,
        }
        path.write_text(json.dumps(record, indent=2), encoding="utf-8")
        results.append(record)

        if missing:
            log(f"    warning: no answer for {len(missing)} page(s); they are left out of scoring")

    return results


def load_runs(raw_dir):
    """Merge cached batches into {condition: [{"run", "parsed", "answered"}]}."""
    runs = {}

    for path in sorted(Path(raw_dir).glob("gemini_*_run*_batch*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        entry = runs.setdefault(record["condition"], {}).setdefault(
            record["run"], {"run": record["run"], "parsed": {}, "answered": []}
        )
        entry["parsed"].update(record["parsed"])
        entry["answered"].extend(record["parsed"].keys())

    return {
        condition: [by_run[number] for number in sorted(by_run)]
        for condition, by_run in runs.items()
    }


def models_used(raw_dir):
    """How many batches each model actually answered (older files: unknown)."""
    counts = {}

    for path in Path(raw_dir).glob("gemini_*_run*_batch*.json"):
        record = json.loads(path.read_text(encoding="utf-8"))
        name = record.get("model_used") or "unknown (recorded before v2)"
        counts[name] = counts.get(name, 0) + 1

    return counts
