
# Accessibility recommendations based on axe-core rule IDs
import re

RECOMMENDATION_RULES = {

    "image-alt": {
        "title": "Missing alternative text",
        "explanation": (
            "Images may not have alternative text to "
            "communicate their meaning to screen reader users."
        ),
        "recommendation": (
            "Add meaningful alt text to informative images. "
            "Use an empty alt attribute for decorative images."
        ),
        "wcag": "WCAG 1.1.1"
    },

    "color-contrast": {
        "title": "Insufficient color contrast",
        "explanation": (
            "Some text may not have enough contrast against "
            "its background, making it difficult to read."
        ),
        "recommendation": (
            "Adjust foreground and background colors to meet "
            "WCAG contrast requirements."
        ),
        "wcag": "WCAG 1.4.3"
    },

    "landmark-one-main": {
        "title": "Missing main landmark",
        "explanation": (
            "The page does not contain a main landmark "
            "to identify its primary content."
        ),
        "recommendation": (
            "Wrap the primary page content inside a semantic "
            "<main> element."
        ),
        "wcag": "WCAG 1.3.1"
    },

    "region": {
        "title": "Content outside landmarks",
        "explanation": (
            "Some page content is not contained within "
            "appropriate landmark regions."
        ),
        "recommendation": (
            "Organize page content using semantic landmarks "
            "such as header, nav, main and footer."
        ),
        "wcag": "WCAG 1.3.1"
    },

    "label": {
        "title": "Form field without a label",
        "explanation": (
            "Form fields need a programmatically associated label so "
            "screen reader users know what to enter."
        ),
        "recommendation": (
            "Add a <label for=\"id\"> for each field, or use aria-label / "
            "aria-labelledby. Placeholders alone are not a reliable label."
        ),
        "wcag": "WCAG 1.3.1 / 3.3.2"
    },

    "link-name": {
        "title": "Link without discernible text",
        "explanation": (
            "Links with no readable name are announced as just 'link' "
            "by screen readers."
        ),
        "recommendation": (
            "Give every link visible text, or an aria-label that "
            "describes its destination."
        ),
        "wcag": "WCAG 2.4.4 / 4.1.2"
    },

    "button-name": {
        "title": "Button without discernible text",
        "explanation": (
            "Buttons with no accessible name cannot be understood by "
            "assistive technology users."
        ),
        "recommendation": (
            "Add visible text or an aria-label that describes the "
            "button's action."
        ),
        "wcag": "WCAG 4.1.2"
    },

    "html-has-lang": {
        "title": "Page language not declared",
        "explanation": (
            "Without a lang attribute, screen readers may pronounce "
            "content using the wrong language."
        ),
        "recommendation": "Add a lang attribute, e.g. <html lang=\"en\">.",
        "wcag": "WCAG 3.1.1"
    },

    "document-title": {
        "title": "Page has no title",
        "explanation": (
            "The page title is the first thing a screen reader announces "
            "and identifies the page in browser tabs."
        ),
        "recommendation": "Add a unique, descriptive <title> to the page.",
        "wcag": "WCAG 2.4.2"
    },

    "page-has-heading-one": {
        "title": "Page has no level-one heading",
        "explanation": (
            "A single h1 gives assistive technology users a clear "
            "starting point for the page."
        ),
        "recommendation": "Add one <h1> that describes the page's main topic.",
        "wcag": "Best practice"
    },

    "heading-order": {
        "title": "Heading levels skipped",
        "explanation": (
            "Skipped heading levels make the page outline confusing "
            "for screen reader users."
        ),
        "recommendation": (
            "Use headings in order (h1, h2, h3...) without skipping levels."
        ),
        "wcag": "Best practice"
    }
}

def wcag_from_tags(tags):
    """Convert axe tags such as 'wcag143' into readable WCAG references."""

    references = []

    for tag in tags or []:
        match = re.fullmatch(r"wcag(\d)(\d)(\d{1,2})", tag)
        if match:
            references.append("WCAG " + ".".join(match.groups()))

    return " / ".join(references)


def generate_recommendation(violation):

    rule_id = violation.get("id")

    affected_selectors = [
        selector
        for element in violation.get("affectedElements", [])
        for selector in element.get("target", [])
    ]

    # Curated template if we have one; otherwise build a generic
    # recommendation from axe-core's own guidance so no rule is dropped.
    rule = RECOMMENDATION_RULES.get(rule_id)

    if rule:
        source = "curated"
        title = rule["title"]
        explanation = rule["explanation"]
        advice = rule["recommendation"]
        wcag = rule["wcag"]
    else:
        source = "generic"
        title = violation.get("help") or rule_id or "Accessibility issue"
        explanation = violation.get("description") or title
        help_url = violation.get("helpUrl")
        advice = (
            "Review the affected elements and fix them as described in "
            "the axe-core guidance"
            + (f": {help_url}" if help_url else ".")
        )
        wcag = wcag_from_tags(violation.get("tags")) or "Not mapped"

    return {
        "rule_id": rule_id,
        "title": title,
        "severity": violation.get("impact", "unknown"),
        "description": explanation,
        "recommendation": advice,
        "wcag": wcag,
        "source": source,
        "help_url": violation.get("helpUrl"),
        "affected_elements": violation.get("affectedElements", []),
        "affected_selectors": affected_selectors
    }

def generate_recommendations(violations):

    recommendations = []

    for violation in violations:

        recommendation = generate_recommendation(violation)

        if recommendation:
            recommendations.append(recommendation)

    return recommendations

def generate_page_recommendations(page):

    accessibility = page.get("accessibility", {})

    violations = accessibility.get("violations", [])

    recommendations = generate_recommendations(violations)

    return {
        "page_url": page.get("url"),
        "total_recommendations": len(recommendations),
        "recommendations": recommendations,
        "vision_ai_analysis": page.get("vision_ai", {})
    }
