// The auditor should pass its own audit: run axe-core on the dashboard pages.
// (jsdom has no layout engine, so colour contrast is checked separately by design.)
import axe from "axe-core";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import Dashboard from "./Dashboard";
import ScanReport from "./ScanReport";
import * as api from "./api";

vi.mock("./api", () => ({
  getSummary: vi.fn(),
  listScans: vi.fn(),
  startScan: vi.fn(),
  deleteScan: vi.fn(),
  getScan: vi.fn(),
  rerunAI: vi.fn(),
  screenshotSrc: (path) => `http://api.test${path}`,
}));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

async function audit(container) {
  const results = await axe.run(container, {
    rules: { "color-contrast": { enabled: false } },
  });
  return results.violations.map(
    (violation) => `${violation.id}: ${violation.nodes.map((n) => n.target).join(" | ")}`
  );
}

const rec = {
  rule_id: "image-alt", title: "Missing alternative text", severity: "critical",
  description: "d", recommendation: "r", wcag: "WCAG 1.1.1",
  affected_selectors: ["img.hero"], help_url: "https://example.test",
};

const report = {
  _id: "abc", website_url: "http://localhost:5173/sample",
  scanned_at: "2026-12-07T13:00:00+00:00", status: "completed", ai_status: "completed",
  progress: { phase: "done" }, total_pages: 2, total_violations: 2, total_passed: 20,
  score: { value: 72, grade: "C" },
  pages: ["home", "about"].map((name) => ({
    url: `http://localhost:5173/sample/${name}`,
    screenshot_url: `/screenshots/abc/${name}.png`,
    score: { value: 72, grade: "C" },
    recommendations: { recommendations: [rec] },
    vision_ai: { status: "completed", analysis: "### Issue\n- **A**: b" },
  })),
};

describe("dashboard accessibility (axe-core)", () => {
  it("overview page has no violations", async () => {
    api.getSummary.mockResolvedValue({
      total_scans: 1, total_pages: 2, total_violations: 2, total_passed: 20,
      average_score: 72, severity_counts: { Critical: 1, High: 1, Medium: 0, Low: 0 },
    });
    api.listScans.mockResolvedValue({
      scans: [{ _id: "abc", website_url: "http://localhost:5173/sample",
        scanned_at: "2026-12-07T13:00:00+00:00", status: "completed",
        ai_status: "completed", total_pages: 2, total_violations: 2,
        score: { value: 72, grade: "C" } }],
    });

    const { container } = render(<Dashboard onNavigate={() => {}} />);
    await screen.findByText("Scan history");

    expect(await audit(container)).toEqual([]);
  });

  it("scan report has no violations", async () => {
    api.getScan.mockResolvedValue(report);

    const { container } = render(<ScanReport scanId="abc" pollMs={10} />);
    await screen.findByText("Missing alternative text");

    expect(await audit(container)).toEqual([]);
  });

  it("running and failed states have no violations", async () => {
    api.getScan.mockResolvedValue({
      _id: "abc", website_url: "http://x.test", status: "running",
      progress: { phase: "crawling", pages_scanned: 1 }, pages: [],
    });
    const running = render(<ScanReport scanId="abc" pollMs={1000} />);
    await screen.findByText("Scan in progress");
    expect(await audit(running.container)).toEqual([]);
    running.unmount();

    api.getScan.mockResolvedValue({
      _id: "abc", website_url: "http://x.test", status: "failed", error: "boom", pages: [],
    });
    const failed = render(<ScanReport scanId="abc" pollMs={1000} />);
    await screen.findByText("This scan failed");
    expect(await audit(failed.container)).toEqual([]);
  });

  it("the audit helper really detects problems (not vacuous)", async () => {
    const { container } = render(
      <div>
        <img src="x.png" />
        <input type="text" />
      </div>
    );

    const found = (await audit(container)).join(" ");
    expect(found).toContain("image-alt");
    expect(found).toContain("label");
  });
});
