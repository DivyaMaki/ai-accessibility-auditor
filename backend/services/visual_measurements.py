"""Limited DOM measurements for reviewing AI accessibility observations."""

import re

MEASUREMENT_SCRIPT = """() => {
    const controls = Array.from(document.querySelectorAll(
        'a[href], button, input:not([type=hidden]), select, textarea, [role=button]'
    ));
    const text = Array.from(document.querySelectorAll(
        'p, h1, h2, h3, h4, h5, h6, li, label, span, div, a, button'
    )).filter(el => Array.from(el.childNodes).some(
        n => n.nodeType === Node.TEXT_NODE && n.textContent.trim()
    ));
    const result = [];
    for (const el of new Set([...controls, ...text])) {
        if (result.length >= 80) break;
        const rect = el.getBoundingClientRect();
        const style = getComputedStyle(el);
        if (!rect.width || !rect.height || style.visibility !== 'visible') continue;
        let background = null;
        let simple = true;
        for (let parent = el; parent; parent = parent.parentElement) {
            const s = getComputedStyle(parent);
            if (s.opacity !== '1' || s.filter !== 'none' ||
                s.mixBlendMode !== 'normal' || s.backgroundImage !== 'none') simple = false;
            if (background === null && s.backgroundColor !== 'rgba(0, 0, 0, 0)' &&
                s.backgroundColor !== 'transparent') background = s.backgroundColor;
        }
        const parts = [];
        for (let node = el; node && parts.length < 20; node = node.parentElement) {
            const siblings = node.parentElement ? Array.from(node.parentElement.children)
                .filter(s => s.tagName === node.tagName) : [node];
            parts.unshift(node.tagName.toLowerCase() + ':nth-of-type(' +
                (siblings.indexOf(node) + 1) + ')');
        }
        result.push({selector: parts.join(' > '), tag: el.tagName.toLowerCase(),
            width: rect.width, height: rect.height, font_size: parseFloat(style.fontSize),
            font_weight: style.fontWeight, foreground: style.color,
            background: simple ? background : null, interactive: controls.includes(el)});
    }
    return result;
}"""


def _rgb(value):
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r"rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*([\d.]+))?\s*\)", value)
    if not match or (match[4] is not None and float(match[4]) != 1):
        return None
    channels = tuple(float(match[i]) for i in (1, 2, 3))
    return channels if all(0 <= c <= 255 for c in channels) else None


def contrast_ratio(foreground, background):
    colors = [_rgb(foreground), _rgb(background)]
    if any(color is None for color in colors):
        return None

    def luminance(rgb):
        values = [c / 255 for c in rgb]
        linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in values]
        return sum(c * weight for c, weight in zip(linear, (0.2126, 0.7152, 0.0722)))

    a, b = sorted(luminance(color) for color in colors)
    return (b + 0.05) / (a + 0.05)


def collect_measurements(page):
    """Measurement failures leave the accessibility scan usable."""
    try:
        items = page.evaluate(MEASUREMENT_SCRIPT)
        for index, item in enumerate(items, 1):
            item["id"] = f"m{index}"
            ratio = contrast_ratio(item.get("foreground"), item.get("background"))
            item["contrast_ratio"] = ratio
        return items
    except Exception:
        return []


def verify_observation(kind, measurement_id, measurements):
    """Report measured support for a claim, with limitations kept explicit."""
    item = next((m for m in measurements if m.get("id") == measurement_id), None)
    review = {"status": "needs_review", "detail": "No matching reliable measurement was supplied."}
    if not item:
        return review
    selector = item.get("selector")
    if kind == "contrast" and item.get("contrast_ratio") is not None:
        size = item.get("font_size") or 0
        try:
            bold = float(item.get("font_weight", 0)) >= 700
        except (ValueError, TypeError):
            bold = False
        threshold = 3 if size >= 24 or (size >= 18.667 and bold) else 4.5
        ratio = item["contrast_ratio"]
        status = "measurement_supports" if ratio < threshold else "measurement_does_not_support"
        return {"status": status, "selector": selector,
                "detail": f"Estimated contrast {ratio:.2f}:1; text threshold {threshold}:1. Verify rendered context."}
    if kind == "target_size" and item.get("interactive"):
        width, height = item.get("width", 0), item.get("height", 0)
        status = "measurement_supports" if min(width, height) < 24 else "measurement_does_not_support"
        return {"status": status, "selector": selector,
                "detail": f"Target bounds {width:.1f} × {height:.1f} CSS px. Spacing and exceptions need review."}
    if kind == "font_size" and item.get("font_size"):
        return {"status": "needs_review", "selector": selector,
                "detail": f"Font size {item['font_size']:.1f} CSS px. Readability needs human review."}
    return review
