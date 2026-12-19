"""Bounded keyboard observations for manual accessibility review."""

MAX_TAB_STEPS = 30

FOCUS_INFO = """() => {
    const el = document.activeElement;
    if (!el || el === document.body || el === document.documentElement) return null;
    const parts = [];
    let node = el;
    while (node && node.nodeType === 1 && parts.length < 12) {
        const tag = node.tagName.toLowerCase();
        const siblings = node.parentElement ? Array.from(node.parentElement.children)
            .filter(s => s.tagName === node.tagName) : [node];
        parts.unshift(`${tag}:nth-of-type(${siblings.indexOf(node) + 1})`);
        node = node.parentElement;
    }
    const style = getComputedStyle(el);
    const outline = style.outlineStyle !== 'none' && parseFloat(style.outlineWidth) > 0
        && style.outlineColor !== 'transparent' && style.outlineColor !== 'rgba(0, 0, 0, 0)';
    const shadow = style.boxShadow !== 'none';
    const label = el.getAttribute('aria-label') || el.getAttribute('title')
        || (el.labels && Array.from(el.labels).map(l => l.innerText).join(' '))
        || el.innerText || el.getAttribute('placeholder') || '';
    return {selector: parts.join(' > '), tag: el.tagName.toLowerCase(),
        label: label.trim().slice(0, 100), outline: Boolean(outline), shadow: Boolean(shadow)};
}"""


def audit_keyboard(page, max_steps=MAX_TAB_STEPS):
    """Tab through the current page without activating controls.

    Outline and shadow are partial indicators. Other CSS can provide visible focus.
    """
    steps = []
    seen = set()
    stop_reason = "step_limit"
    try:
        for _ in range(max_steps):
            page.keyboard.press("Tab")
            focused = page.evaluate(FOCUS_INFO)
            if not focused:
                stop_reason = "document_or_browser"
                break
            selector = focused["selector"]
            if selector in seen:
                stop_reason = "repeated_focus"
                break
            seen.add(selector)
            focused["needs_indicator_review"] = not (focused["outline"] or focused["shadow"])
            steps.append(focused)
    except Exception as error:
        return {"status": "partial" if steps else "failed", "steps": steps,
                "stop_reason": "check_error",
                "error": (str(error).splitlines() or [type(error).__name__])[0]}
    return {"status": "completed", "steps": steps, "stop_reason": stop_reason}
