import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import Dashboard from "./Dashboard";
import * as api from "./api";

vi.mock("./api", () => ({
  getSummary: vi.fn(),
  listScans: vi.fn(),
  startScan: vi.fn(),
  deleteScan: vi.fn(),
}));

const summary = {
  total_scans: 2,
  total_pages: 6,
  total_violations: 20,
  total_passed: 150,
  average_score: 68,
  severity_counts: { Critical: 2, High: 10, Medium: 6, Low: 2 },
};

const scans = [
  {
    _id: "abc123",
    website_url: "http://localhost:5173/sample",
    scanned_at: "2026-12-07T13:00:00+00:00",
    status: "completed",
    ai_status: "completed",
    total_pages: 3,
    total_violations: 10,
    score: { value: 72, grade: "C" },
  },
];

beforeEach(() => {
  api.getSummary.mockResolvedValue(summary);
  api.listScans.mockResolvedValue({ scans });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("Dashboard", () => {
  it("shows summary numbers and the scan history", async () => {
    render(<Dashboard onNavigate={() => {}} />);

    expect(await screen.findByRole("heading", { name: "Accessibility Overview" })).toBeTruthy();
    expect(screen.getByText("20")).toBeTruthy();   // violations
    expect(screen.getByText("68")).toBeTruthy();   // average score

    const link = screen.getByRole("link", { name: "http://localhost:5173/sample" });
    expect(link.getAttribute("href")).toBe("/dashboard/scans/abc123");
    expect(screen.getByText("AI analysis complete")).toBeTruthy();
  });

  it("starts a scan with the chosen options and opens its report", async () => {
    api.startScan.mockResolvedValue({ scan_id: "new42", status: "queued" });
    const navigate = vi.fn();
    render(<Dashboard onNavigate={navigate} />);
    await screen.findByLabelText("Website URL");

    fireEvent.change(screen.getByLabelText("Website URL"), {
      target: { value: " https://example.com " },
    });
    fireEvent.change(screen.getByLabelText("Max pages"), { target: { value: "3" } });
    fireEvent.click(screen.getByLabelText("Skip AI analysis (faster)"));
    fireEvent.click(screen.getByRole("button", { name: "Start scan" }));

    await waitFor(() => expect(navigate).toHaveBeenCalledWith("/dashboard/scans/new42"));
    expect(api.startScan).toHaveBeenCalledWith({
      url: "https://example.com",
      max_pages: 3,
      skip_ai: true,
    });
  });

  it("shows the server's message when a scan is refused", async () => {
    api.startScan.mockRejectedValue(new Error("A scan is already running."));
    const navigate = vi.fn();
    render(<Dashboard onNavigate={navigate} />);
    await screen.findByLabelText("Website URL");

    fireEvent.change(screen.getByLabelText("Website URL"), {
      target: { value: "https://example.com" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Start scan" }));

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe("A scan is already running.");
    expect(navigate).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Start scan" }).disabled).toBe(false);
  });

  it("fills in the sample website URL", async () => {
    render(<Dashboard onNavigate={() => {}} />);
    await screen.findByLabelText("Website URL");

    fireEvent.click(screen.getByRole("button", { name: "Use the sample website" }));
    expect(screen.getByLabelText("Website URL").value).toBe("http://localhost:5173/sample");
  });

  it("deletes a scan only after confirmation", async () => {
    api.deleteScan.mockResolvedValue({});
    const confirm = vi.spyOn(window, "confirm");
    render(<Dashboard onNavigate={() => {}} />);
    await screen.findByLabelText("Website URL");

    const button = screen.getByRole("button", {
      name: "Delete scan of http://localhost:5173/sample",
    });

    confirm.mockReturnValueOnce(false);
    fireEvent.click(button);
    expect(api.deleteScan).not.toHaveBeenCalled();

    confirm.mockReturnValueOnce(true);
    fireEvent.click(button);
    await waitFor(() => expect(api.deleteScan).toHaveBeenCalledWith("abc123"));
  });

  it("reports a backend that cannot be reached", async () => {
    api.getSummary.mockRejectedValue(new Error("Cannot reach the backend"));
    render(<Dashboard onNavigate={() => {}} />);

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Cannot reach the backend");
  });
});
