import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import ScanReport from "./ScanReport";
import * as api from "./api";

vi.mock("./api", () => ({
  getScan: vi.fn(),
  rerunAI: vi.fn(),
  screenshotSrc: (path) => `http://api.test${path}`,
}));

const rec = {
  rule_id: "image-alt",
  title: "Missing alternative text",
  severity: "critical",
  description: "Images need alt text.",
  recommendation: "Add an alt attribute.",
  wcag: "WCAG 1.1.1",
  affected_selectors: ["img.hero"],
  help_url: "https://example.test/image-alt",
};

function page(name, vision) {
  return {
    url: `http://localhost:5173/sample/${name}`,
    screenshot_url: `/screenshots/abc/${name}.png`,
    score: { value: 90, grade: "A" },
    recommendations: { recommendations: [rec] },
    vision_ai: vision,
  };
}

function completed(overrides = {}) {
  return {
    _id: "abc",
    website_url: "http://localhost:5173/sample",
    scanned_at: "2026-12-07T13:00:00+00:00",
    status: "completed",
    ai_status: "completed",
    progress: { phase: "done" },
    total_pages: 2,
    total_violations: 2,
    total_passed: 20,
    score: { value: 90, grade: "A" },
    pages: [
      page("home", { status: "completed", analysis: "### Issue 1\n- **Title**: Low contrast" }),
      page("about", { status: "completed", analysis: "About page analysis" }),
    ],
    ...overrides,
  };
}

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("ScanReport", () => {
  it("renders actionable AI cards with links to matching axe findings", async () => {
    const report = completed();
    report.pages[0].vision_ai = { status: "completed", findings: [{
      title: "Hero image description", description: "Description may be missing.",
      evidence: "Hero image", impact: "Screen reader users may miss context.",
      suggested_fix: "Add descriptive alt text.", confidence: "High",
      related_axe_rule_ids: ["image-alt"],
    }] };
    api.getScan.mockResolvedValue(report);
    render(<ScanReport scanId="abc" />);
    expect(await screen.findByText("Hero image description")).toBeTruthy();
    expect(screen.getByText("Add descriptive alt text.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Missing alternative text" }).getAttribute("href"))
      .toBe("#axe-image-alt");
    expect(screen.getByText("High confidence")).toBeTruthy();
  });

  it("handles an empty structured AI result", async () => {
    const report = completed();
    report.pages[0].vision_ai = { status: "completed", findings: [] };
    api.getScan.mockResolvedValue(report);
    render(<ScanReport scanId="abc" />);
    expect(await screen.findByText("No additional observations were reported.")).toBeTruthy();
  });

  it("shows advisory keyboard observations for new reports", async () => {
    const report = completed();
    report.pages[0].keyboard_audit = {
      status: "completed", stop_reason: "step_limit", steps: [
        { selector: "button:nth-of-type(1)", label: "Submit", needs_indicator_review: true },
      ],
    };
    api.getScan.mockResolvedValue(report);
    render(<ScanReport scanId="abc" />);
    expect(await screen.findByText("Keyboard navigation")).toBeTruthy();
    expect(screen.getByText(/Tab stops observed: 1 · Indicator reviews: 1/)).toBeTruthy();
    expect(screen.getByText(/Review focus indicator/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /\/sample\/about/ }));
    expect(screen.queryByText("Keyboard navigation")).toBeNull();
  });
  it("highlights saved element bounds and clears them when changing pages", async () => {
    const report = completed();
    report.pages[0].screenshot_metadata = { width: 1000, height: 2000, origin: { x: 0, y: 0 } };
    report.pages[0].recommendations = { recommendations: [{ ...rec, affected_elements: [
      { screenshot_bounds: { x: 100, y: 400, width: 200, height: 100 } },
    ] }] };
    api.getScan.mockResolvedValue(report);
    render(<ScanReport scanId="abc" />);
    fireEvent.click(await screen.findByRole("button", { name: "Highlight on screenshot" }));
    const highlight = document.querySelector(".shot-highlight");
    expect(highlight.style.left).toBe("10%");
    expect(highlight.style.top).toBe("20%");
    expect(highlight.style.width).toBe("20%");
    fireEvent.click(screen.getByRole("button", { name: "Clear screenshot highlight" }));
    expect(document.querySelector(".shot-highlight")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Highlight on screenshot" }));
    fireEvent.click(screen.getByRole("button", { name: /\/sample\/about/ }));
    expect(document.querySelector(".shot-highlight")).toBeNull();
  });
  it("shows the score, findings, screenshot and AI analysis", async () => {
    api.getScan.mockResolvedValue(completed());
    render(<ScanReport scanId="abc" pollMs={10} />);

    expect(await screen.findByText("Missing alternative text")).toBeTruthy();
    expect(screen.getByText("Critical")).toBeTruthy();
    expect(screen.getByText("How to fix:", { exact: false })).toBeTruthy();

    const shot = screen.getByAltText("Screenshot of http://localhost:5173/sample/home");
    expect(shot.getAttribute("src")).toBe("http://api.test/screenshots/abc/home.png");

    expect(screen.getByText(/Low contrast/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /AI analysis/ })).toBeNull();
  });

  it("switches between pages without mixing their analysis", async () => {
    api.getScan.mockResolvedValue(completed());
    render(<ScanReport scanId="abc" pollMs={10} />);
    await screen.findByText(/Low contrast/);

    fireEvent.click(screen.getByRole("button", { name: /\/sample\/about/ }));

    expect(await screen.findByText("About page analysis")).toBeTruthy();
    expect(screen.queryByText(/Low contrast/)).toBeNull();
  });

  it("polls while running, then shows the finished report", async () => {
    api.getScan
      .mockResolvedValueOnce({
        _id: "abc", website_url: "http://x.test", status: "queued",
        progress: { phase: "queued" }, pages: [],
      })
      .mockResolvedValueOnce({
        _id: "abc", website_url: "http://x.test", status: "running",
        progress: { phase: "crawling", pages_scanned: 2 }, pages: [],
      })
      .mockResolvedValue(completed());

    render(<ScanReport scanId="abc" pollMs={10} />);

    expect(await screen.findByText("Waiting for the scanner to start…")).toBeTruthy();
    expect(await screen.findByText("Crawled 2 pages so far…")).toBeTruthy();
    expect(await screen.findByText("Missing alternative text")).toBeTruthy();

    const callsWhenDone = api.getScan.mock.calls.length;
    await new Promise((resolve) => setTimeout(resolve, 60));
    expect(api.getScan.mock.calls.length).toBe(callsWhenDone);   // polling stopped
  });

  it("explains a failed scan", async () => {
    api.getScan.mockResolvedValue({
      _id: "abc", website_url: "http://x.test", status: "failed",
      error: "No pages could be scanned.", pages: [],
    });
    render(<ScanReport scanId="abc" pollMs={10} />);

    expect(await screen.findByText("This scan failed")).toBeTruthy();
    expect(screen.getByText("No pages could be scanned.")).toBeTruthy();
  });

  it("offers to retry a failed AI analysis and polls until it finishes", async () => {
    const failedAi = completed({
      ai_status: "failed",
      pages: [page("home", { status: "failed", error: "503 overloaded" })],
      total_pages: 1,
    });
    api.getScan
      .mockResolvedValueOnce(failedAi)
      .mockResolvedValueOnce({ ...failedAi, progress: { phase: "ai" } })
      .mockResolvedValue(completed({
        pages: [page("home", { status: "completed", analysis: "Fresh analysis" })],
        total_pages: 1,
      }));
    api.rerunAI.mockResolvedValue({ status: "ai_started" });

    render(<ScanReport scanId="abc" pollMs={10} />);

    expect(await screen.findByText("503 overloaded")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Retry AI analysis" }));

    expect(api.rerunAI).toHaveBeenCalledWith("abc");
    expect(await screen.findByText("Fresh analysis")).toBeTruthy();
  });

  it("offers to run AI when it was skipped", async () => {
    api.getScan.mockResolvedValue(completed({
      ai_status: "skipped",
      pages: [page("home", { status: "failed", error: "Skipped (run with --no-ai)." })],
      total_pages: 1,
    }));
    render(<ScanReport scanId="abc" pollMs={10} />);

    expect(await screen.findByRole("button", { name: "Run AI analysis" })).toBeTruthy();
  });

  it("shows an error for a scan that does not exist", async () => {
    api.getScan.mockRejectedValue(new Error("Scan not found"));
    render(<ScanReport scanId="nope" pollMs={10} />);

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe("Scan not found");
    await waitFor(() => expect(api.getScan).toHaveBeenCalledTimes(1));   // no retry loop
  });

  it("handles pages that have no screenshot", async () => {
    const noShot = completed({
      pages: [{ ...page("home", { status: "completed", analysis: "x" }), screenshot_url: undefined }],
      total_pages: 1,
    });
    api.getScan.mockResolvedValue(noShot);
    render(<ScanReport scanId="abc" pollMs={10} />);

    expect(await screen.findByText("No screenshot was captured for this page.")).toBeTruthy();
  });
});
