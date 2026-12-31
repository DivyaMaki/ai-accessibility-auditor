
import os
import re
import json
import time
import threading
import mimetypes
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from services.visual_measurements import verify_observation


# Load environment variables from backend/.env
load_dotenv()

MODEL_NAME = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")


def analyze_screenshot(
    screenshot_path,
    page_url=None,
    dom_context=None,
    axe_findings=None
):
    """
    Analyze a website screenshot using Gemini Vision AI.

    Args:
        screenshot_path: Path to the screenshot.
        page_url: URL of the scanned page.
        dom_context: Relevant HTML/DOM information.
        axe_findings: Existing axe-core violations.

    Returns:
        AI-generated accessibility analysis.
    """

    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise ValueError("GEMINI_API_KEY is missing from .env")

    image_path = Path(screenshot_path)

    if not image_path.is_file():
        raise FileNotFoundError(
            f"Screenshot not found: {image_path}"
        )

    mime_type, _ = mimetypes.guess_type(str(image_path))

    if not mime_type or not mime_type.startswith("image/"):
        raise ValueError("The supplied file is not a supported image.")

    client = genai.Client(api_key=api_key)

    # Upload screenshot to Gemini
    uploaded_image = client.files.upload(
        file=str(image_path)
    )

    # Prepare analysis prompt
    prompt = """
You are an accessibility analysis assistant.

Analyze the supplied website screenshot for potential
visual and contextual accessibility problems.

Look for:

1. Text that may be difficult to read.
2. Potentially insufficient visual contrast.
3. Unclear visual hierarchy and navigation.
4. Buttons or interactive elements whose purpose
   may be visually unclear.
5. Potentially confusing form layouts.
6. Visual accessibility problems that require
   further investigation.

Important rules:

- Do not invent accessibility violations.
- Distinguish confirmed visual observations from
  potential problems.
- A screenshot alone cannot establish whether
  an image has meaningful alternative text.
- Do not claim that a website fully complies with WCAG.
- Explain when additional DOM information or
  human verification is necessary.

For every finding, provide:

- Issue title
- Description
- Evidence from the screenshot
- Potential impact on users
- Suggested improvement
- Confidence (High, Medium or Low)

If no issues are apparent, say so.
"""

    if page_url:
        prompt += f"\n\nPAGE URL:\n{page_url}"

    if dom_context:
        prompt += f"\n\nDOM CONTEXT:\n{dom_context}"

    if axe_findings:
        prompt += (
            "\n\nEXISTING AXE-CORE FINDINGS:\n"
            + json.dumps(axe_findings, indent=2, ensure_ascii=False)
        )

    # Send screenshot and context to Gemini
    response = client.interactions.create(
        model=MODEL_NAME,
        input=[
            {
                "type": "text",
                "text": prompt
            },
            {
                "type": "image",
                "uri": uploaded_image.uri,
                "mime_type": uploaded_image.mime_type,
                "resolution": "high"
            }
        ]
    )

    if not response.output_text:
        raise RuntimeError("Gemini returned an empty response.")

    return response.output_text

# -------------------------------
# BATCH ANALYSIS (one Gemini request for all pages)
# -------------------------------

MAX_ATTEMPTS = 3
RETRY_DELAY_SECONDS = 5


def _is_retryable(error):
    """Retry transient failures only (overload, timeouts, per-minute limits)."""
    if isinstance(error, GeminiTimeout):
        return False

    message = str(error).lower()

    # A daily quota will not recover within seconds, so fail fast.
    if "per day" in message or "perday" in message:
        return False

    markers = (
        "503", "500", "unavailable", "overloaded",
        "timed out", "timeout", "429", "resource_exhausted",
    )
    return any(marker in message for marker in markers)


def _with_retry(function, attempts=MAX_ATTEMPTS):
    for attempt in range(1, attempts + 1):
        try:
            return function()
        except Exception as error:
            if attempt == attempts or not _is_retryable(error):
                raise
            delay = RETRY_DELAY_SECONDS * attempt
            print(f"Gemini request failed ({error}). Retrying in {delay}s...")
            time.sleep(delay)


def _compact_axe_findings(findings, max_targets=3):
    """Shrink axe findings so the batch request stays within token limits."""
    compact = []

    for finding in findings or []:
        elements = finding.get("affectedElements", [])
        compact.append({
            "id": finding.get("id"),
            "impact": finding.get("impact"),
            "help": finding.get("help"),
            "affected_count": len(elements),
            "example_targets": [
                element.get("target") for element in elements[:max_targets]
            ],
        })

    return compact


def _extract_json(text):
    """Parse JSON even if the model wrapped it in Markdown or extra prose."""
    text = text.strip()

    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text).strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise
        return json.loads(text[start:end + 1])


def _normalize_url(url):
    return (url or "").strip().rstrip("/")


ATTEMPTS_PER_MODEL = 2

# Google's SDK retries overloaded models internally and can block for many
# minutes. Give each model a hard limit, then move on to the next one.
MODEL_TIMEOUT_SECONDS = float(os.getenv("GEMINI_TIMEOUT_SECONDS", "90"))


class GeminiTimeout(RuntimeError):
    """The model did not answer within MODEL_TIMEOUT_SECONDS."""


def _call_with_timeout(function, seconds):
    """Run function in a worker thread; give up after `seconds`."""
    outcome = {}

    def runner():
        try:
            outcome["value"] = function()
        except BaseException as error:
            outcome["error"] = error

    thread = threading.Thread(target=runner, daemon=True)
    thread.start()

    deadline = time.monotonic() + seconds
    # Short joins keep Ctrl+C responsive on Windows.
    while thread.is_alive() and time.monotonic() < deadline:
        thread.join(0.25)

    if thread.is_alive():
        raise GeminiTimeout(f"no response after {seconds:g}s")

    if "error" in outcome:
        raise outcome["error"]

    return outcome["value"]


def _is_request_error(error):
    """Errors that would fail on every model, so trying another is pointless."""
    message = str(error).lower()
    markers = ("400", "invalid_argument", "401", "403",
               "unauthenticated", "permission_denied", "api key")
    return any(marker in message for marker in markers)


def _model_chain():
    """Primary model first, then fallbacks from .env (comma-separated)."""
    chain = [MODEL_NAME]

    raw = (os.getenv("GEMINI_FALLBACK_MODELS", "") + ","
           + os.getenv("GEMINI_FALLBACK_MODEL", ""))

    for name in raw.split(","):
        name = name.strip()
        if name and name not in chain:
            chain.append(name)

    return chain


def _generate_with_model(client, input_content, page_count=0):
    """Try each Gemini model in turn; raise only if all of them fail."""
    last_error = None

    for model in _model_chain():
        print(f"Sending {page_count} screenshot(s) to {model} "
              "(Ctrl+C skips AI and keeps axe-core results)...")
        try:
            response = _with_retry(
                lambda m=model: _call_with_timeout(
                    lambda: client.interactions.create(
                        model=m, input=input_content
                    ),
                    MODEL_TIMEOUT_SECONDS,
                ),
                attempts=ATTEMPTS_PER_MODEL,
            )
            return response, model
        except Exception as error:
            last_error = error
            print(f"{model} failed: {error}")

            if _is_request_error(error):
                raise

    raise last_error


def _generate_with_fallback(client, input_content, page_count=0):
    """Same as _generate_with_model, returning only the response."""
    return _generate_with_model(client, input_content, page_count)[0]


def _structured_findings(raw_findings, axe_findings, measurements=()):
    """Keep only usable fields and references to rules actually reported on this page."""
    rule_ids = {item.get("id") for item in axe_findings if item.get("id")}
    findings = []
    for raw in raw_findings[:30]:
        if not isinstance(raw, dict) or not isinstance(raw.get("title"), str):
            continue
        title = raw["title"].strip()[:200]
        if not title:
            continue
        def field(name, limit=1200):
            value = raw.get(name)
            return value.strip()[:limit] if isinstance(value, str) else ""
        confidence = field("confidence", 20).capitalize()
        related = raw.get("related_axe_rule_ids", [])
        findings.append({
            "title": title, "description": field("description"),
            "evidence": field("evidence"), "impact": field("impact"),
            "suggested_fix": field("suggested_fix"),
            "confidence": confidence if confidence in ("High", "Medium", "Low") else "Unknown",
            "related_axe_rule_ids": list(dict.fromkeys(
                rule for rule in (related if isinstance(related, list) else [])
                if isinstance(rule, str) and rule in rule_ids
            )),
            "verification_required": True,
            "verification": verify_observation(
                field("measurement_type", 30), field("measurement_id", 20), measurements
            ),
        })
    return findings


def analyze_screenshots(pages):
    """
    Analyze multiple website screenshots using ONE Gemini request.

    Args:
        pages: List of dictionaries containing:
            screenshot_path, page_url, dom_context, axe_findings

    Returns:
        Dictionary mapping each page URL to its AI analysis. Pages Gemini
        did not return are simply absent, so the caller can mark them
        failed without losing the pages that succeeded.
    """

    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise ValueError("GEMINI_API_KEY is missing from .env")

    if not pages:
        return {}

    client = genai.Client(api_key=api_key)

    prompt = """
You are an accessibility analysis assistant.

You will receive screenshots of multiple webpages. Each screenshot is
preceded by a block containing its page index, URL, DOM context and a
summary of existing axe-core findings.

Analyze EACH webpage independently.

For every page, look for:

1. Text that may be difficult to read.
2. Potentially insufficient visual contrast.
3. Unclear visual hierarchy and navigation.
4. Buttons or interactive elements whose purpose may be visually unclear.
5. Potentially confusing form layouts.
6. Visual accessibility problems requiring further investigation.

Important rules:

- Analyze every page separately and never mix findings between pages.
- Do not invent accessibility violations.
- Distinguish confirmed visual observations from potential problems.
- A screenshot alone cannot establish whether an image has meaningful
  alternative text.
- Do not claim that a website fully complies with WCAG.
- Explain when additional DOM information or human verification is needed.

For each issue provide a short title, description, specific evidence, potential
impact on users, an actionable suggested_fix, and confidence (High, Medium or Low).
If an observation appears to match an existing axe finding, include its exact
rule ID in related_axe_rule_ids. Only include IDs supplied for this page and
only when the observation appears to describe the same issue. Use [] if unsure.
For contrast, font size or target size observations, use the matching
measurement_id from visual_measurements and measurement_type (contrast,
font_size or target_size). Use empty strings when no measurement matches.
Use an empty findings array when no issues are apparent.

Return ONLY valid JSON in exactly this structure:

{
    "pages": [
        {
            "page_index": 1,
            "page_url": "the exact supplied page URL",
            "findings": [{
                "title": "Short issue title",
                "description": "What may be wrong",
                "evidence": "Specific visible or DOM evidence",
                "impact": "Who may be affected and how",
                "suggested_fix": "A concrete improvement to verify",
                "confidence": "High|Medium|Low",
                "related_axe_rule_ids": [],
                "measurement_type": "",
                "measurement_id": ""
            }]
        }
    ]
}

Include exactly one result for every supplied page.
Do not wrap the JSON in Markdown code fences.
"""

    input_content = [{"type": "text", "text": prompt}]

    for index, page in enumerate(pages, start=1):

        image_path = Path(page["screenshot_path"])

        if not image_path.is_file():
            raise FileNotFoundError(f"Screenshot not found: {image_path}")

        mime_type, _ = mimetypes.guess_type(str(image_path))

        if not mime_type or not mime_type.startswith("image/"):
            raise ValueError(f"Unsupported image format: {image_path}")

        uploaded_image = _with_retry(
            lambda path=image_path: client.files.upload(file=str(path))
        )

        page_context = {
            "page_index": index,
            "page_url": page["page_url"],
            "dom_context": page.get("dom_context", ""),
            "visual_measurements": page.get("visual_measurements", []),
            "axe_findings_summary": _compact_axe_findings(
                page.get("axe_findings", [])
            ),
        }

        input_content.append({
            "type": "text",
            "text": (
                f"\n\nPAGE {index} CONTEXT:\n"
                + json.dumps(page_context, indent=2, ensure_ascii=False)
            )
        })

        input_content.append({
            "type": "image",
            "uri": uploaded_image.uri,
            "mime_type": uploaded_image.mime_type,
            "resolution": "high"
        })

    # ONE Gemini analysis request for all screenshots (with model fallback)
    response = _generate_with_fallback(client, input_content, len(pages))

    if not response.output_text:
        raise RuntimeError("Gemini returned an empty response.")

    try:
        result = _extract_json(response.output_text)
    except json.JSONDecodeError as error:
        raise RuntimeError(
            f"Gemini returned invalid JSON: {error}\n"
            f"Response: {response.output_text[:500]}"
        )

    # Match each analysis to its page: by index first, then by URL.
    by_url = {_normalize_url(page["page_url"]): page["page_url"] for page in pages}
    analyses = {}

    for item in result.get("pages", []):

        matched_url = None
        index = item.get("page_index")

        if isinstance(index, int) and 1 <= index <= len(pages):
            matched_url = pages[index - 1]["page_url"]
        else:
            matched_url = by_url.get(_normalize_url(item.get("page_url")))

        if not matched_url or matched_url in analyses:
            continue
        raw_findings = item.get("findings")
        if isinstance(raw_findings, list):
            page = next(p for p in pages if p["page_url"] == matched_url)
            findings = _structured_findings(raw_findings, page.get("axe_findings", []),
                                            page.get("visual_measurements", []))
            if findings or not raw_findings:
                analyses[matched_url] = {"findings": findings}
        elif isinstance(item.get("analysis"), str) and item["analysis"].strip():
            analyses[matched_url] = item["analysis"]  # Older model response format.

    return analyses


def attach_vision_results(page_reports, analyses, batch_error=None):
    """
    Attach each page's Gemini result to its report. A page without an
    analysis is marked failed; its axe-core results are never touched.
    """

    for report in page_reports:

        analysis = analyses.get(report.get("url"))

        if isinstance(analysis, dict) and "findings" in analysis:
            report["vision_ai"] = {"status": "completed", "findings": analysis["findings"]}
        elif analysis:
            report["vision_ai"] = {
                "status": "completed",
                "analysis": analysis
            }
        elif "screenshot" in report and not report["screenshot"]:
            report["vision_ai"] = {
                "status": "failed",
                "error": "No screenshot could be captured for this page."
            }
        else:
            report["vision_ai"] = {
                "status": "failed",
                "error": batch_error
                or "Gemini returned no analysis for this page."
            }

    return page_reports
