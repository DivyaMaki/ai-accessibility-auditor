// Plain helpers shared by the dashboard pages.

export const GRADE_COLORS = {
  A: "#1b6b45",
  B: "#3f7a24",
  C: "#8a5a00",
  D: "#b04a12",
  F: "#a8201a",
};

const IMPACT_LABELS = {
  critical: "Critical",
  serious: "High",
  moderate: "Medium",
  minor: "Low",
};

export function severityLabel(value) {
  const text = String(value || "").trim();
  return IMPACT_LABELS[text.toLowerCase()] || text || "Unknown";
}

export function formatDate(value) {
  if (!value) return "";

  // The API sends UTC timestamps; make sure a missing "Z" is not read as local time.
  const text = /(Z|[+-]\d\d:?\d\d)$/.test(value) ? value : `${value}Z`;
  const date = new Date(text);

  if (Number.isNaN(date.getTime())) return "";

  return date.toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

export function pagePath(url) {
  try {
    const { pathname } = new URL(url);
    return pathname === "/" ? "/ (home)" : pathname;
  } catch {
    return url;
  }
}
