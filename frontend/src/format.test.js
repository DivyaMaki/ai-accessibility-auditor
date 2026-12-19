import { describe, expect, it } from "vitest";
import { formatDate, pagePath, severityLabel } from "./format";

describe("formatDate", () => {
  it("treats timestamps without a timezone as UTC", () => {
    const naive = formatDate("2026-12-07T13:00:00");
    const explicit = formatDate("2026-12-07T13:00:00+00:00");
    expect(naive).toBe(explicit);
    expect(naive).not.toBe("");
  });

  it("returns an empty string for missing or invalid values", () => {
    expect(formatDate(undefined)).toBe("");
    expect(formatDate("not a date")).toBe("");
  });
});

describe("pagePath", () => {
  it("shows the path of a URL", () => {
    expect(pagePath("http://localhost:5173/sample/about")).toBe("/sample/about");
    expect(pagePath("https://example.com/")).toBe("/ (home)");
  });

  it("falls back to the raw text for invalid URLs", () => {
    expect(pagePath("nonsense")).toBe("nonsense");
  });
});

describe("severityLabel", () => {
  it("maps axe impacts to project severities", () => {
    expect(severityLabel("critical")).toBe("Critical");
    expect(severityLabel("serious")).toBe("High");
    expect(severityLabel("moderate")).toBe("Medium");
    expect(severityLabel("minor")).toBe("Low");
    expect(severityLabel("Critical")).toBe("Critical");
    expect(severityLabel(undefined)).toBe("Unknown");
  });
});
