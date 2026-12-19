import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { Markdown, ScoreRing } from "./ui";

afterEach(cleanup);

describe("Markdown", () => {
  it("renders headings, bullets, bold and code", () => {
    const { container } = render(
      <Markdown text={"### Issue 1\n- **Title**: Low contrast\n- Uses `color`\n\nPlain text"} />
    );

    expect(container.querySelector("h4").textContent).toBe("Issue 1");
    expect(container.querySelectorAll("li")).toHaveLength(2);
    expect(container.querySelector("strong").textContent).toBe("Title");
    expect(container.querySelector("code").textContent).toBe("color");
    expect(container.querySelector("p").textContent).toBe("Plain text");
  });

  it("keeps indented bullets as details of the bullet above", () => {
    const { container } = render(
      <Markdown text={"* **Low contrast**\n    * **Description**: too light\n* **Missing alt**"} />
    );
    const items = [...container.querySelectorAll("li")];
    expect(items.map((li) => li.className)).toEqual(["md-top", "md-nested", "md-top"]);
  });

  it("never turns model output into real HTML", () => {
    const { container } = render(
      <Markdown text={'<script>alert(1)</script> <img src=x onerror=alert(1)>'} />
    );

    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toContain("<script>");
  });

  it("handles empty input", () => {
    const { container } = render(<Markdown text="" />);
    expect(container.querySelector(".markdown").children).toHaveLength(0);
  });
});

describe("ScoreRing", () => {
  it("describes the score for screen readers", () => {
    render(<ScoreRing score={{ value: 72, grade: "C" }} />);
    expect(
      screen.getByRole("img", { name: "Accessibility score 72 out of 100, grade C" })
    ).toBeTruthy();
  });

  it("shows a placeholder when there is no score", () => {
    render(<ScoreRing score={null} />);
    expect(screen.getByLabelText("No score yet")).toBeTruthy();
  });
});
