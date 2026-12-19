// @vitest-environment node
//
// Verifies the evaluation suite's answer key (backend/evaluation/ground_truth.json)
// against the real pages in public/eval: every planted defect is really there,
// the clean control pages are really clean, and nothing unplanted slipped in.
// jsdom has no layout engine, so colour-contrast and target-size are not run here;
// the live evaluation (Playwright + Chromium) covers those.

import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { JSDOM } from "jsdom";
import { describe, expect, it } from "vitest";

const here = path.dirname(fileURLToPath(import.meta.url));
const evalDir = path.resolve(here, "../public/eval");
const truth = JSON.parse(
  fs.readFileSync(path.resolve(here, "../../backend/evaluation/ground_truth.json"), "utf8")
);
const axeSource = fs.readFileSync(
  createRequire(import.meta.url).resolve("axe-core/axe.min.js"),
  "utf8"
);

function load(id) {
  return fs.readFileSync(path.join(evalDir, `${id}.html`), "utf8");
}

async function violatedRules(html) {
  const dom = new JSDOM(html, { runScripts: "outside-only", pretendToBeVisual: true });
  dom.window.eval(axeSource);
  const results = await dom.window.axe.run(dom.window.document, {
    rules: { "color-contrast": { enabled: false }, "target-size": { enabled: false } },
  });
  return new Set(results.violations.map((violation) => violation.id));
}

describe("ground truth file", () => {
  it("has one page file per entry and no unlisted pages", () => {
    const listed = truth.pages.map((page) => `${page.id}.html`).sort();
    const onDisk = fs
      .readdirSync(evalDir)
      .filter((name) => name.endsWith(".html") && name !== "index.html")
      .sort();
    expect(onDisk).toEqual(listed);
  });

  it("describes every defect completely", () => {
    for (const page of truth.pages) {
      for (const defect of page.defects) {
        expect(truth.categories).toContain(defect.category);
        expect(["detect", "uncertain", "none"]).toContain(defect.axe_expectation);
        expect(["visual", "inferable", "code"]).toContain(defect.evidence);
        expect(defect.description.length).toBeGreaterThan(10);
      }
    }
  });

  it("includes clean control pages and every kind of evidence", () => {
    expect(truth.pages.filter((page) => page.defects.length === 0).length).toBeGreaterThanOrEqual(2);
    const defects = truth.pages.flatMap((page) => page.defects);
    expect(new Set(defects.map((d) => d.evidence))).toEqual(new Set(["visual", "inferable", "code"]));
  });

  it("never labels something a screenshot cannot show as visual", () => {
    const codeOnly = ["missing-alt", "missing-lang", "missing-title", "heading-structure", "empty-link"];
    for (const defect of truth.pages.flatMap((page) => page.defects)) {
      if (codeOnly.includes(defect.category)) expect(defect.evidence).toBe("code");
    }
  });
});

describe.each(truth.pages)("page $id", (page) => {
  it("shows only the planted axe-core findings", async () => {
    const found = await violatedRules(load(page.id));
    const planted = new Set(page.defects.flatMap((d) => d.axe_rules));

    // nothing unplanted (accidental defects would corrupt the scores)
    for (const rule of found) expect(planted.has(rule)).toBe(true);

    // axe-core should catch what we expect it to (where jsdom can check)
    for (const defect of page.defects) {
      if (defect.axe_expectation === "detect" && defect.jsdom_checkable) {
        expect(defect.axe_rules.some((rule) => found.has(rule))).toBe(true);
      }
    }

    // clean controls must be spotless
    if (page.defects.length === 0) expect(found.size).toBe(0);
  });
});

describe("planted defects are really in the HTML", () => {
  const doc = (id) => new JSDOM(load(id)).window.document;

  it("missing-alt: an image without an alt attribute", () => {
    expect(doc("missing-alt").querySelector("img:not([alt])")).not.toBeNull();
  });

  it("missing-lang and missing-title", () => {
    expect(doc("missing-lang").documentElement.hasAttribute("lang")).toBe(false);
    expect(doc("missing-title").querySelector("title")).toBeNull();
  });

  it("heading-skip: h1 followed directly by h4", () => {
    const levels = [...doc("heading-skip").querySelectorAll("h1,h2,h3,h4,h5,h6")].map((h) => h.tagName);
    expect(levels.slice(0, 2)).toEqual(["H1", "H4"]);
  });

  it("no-landmarks: no header, nav, main or footer", () => {
    expect(doc("no-landmarks").querySelector("header,nav,main,footer,[role]")).toBeNull();
  });

  it("placeholder-only: inputs have placeholders but no labels", () => {
    const d = doc("placeholder-only");
    expect(d.querySelectorAll("input[placeholder]").length).toBeGreaterThanOrEqual(2);
    expect(d.querySelector("label")).toBeNull();
  });

  it("small-text, color-only, no-focus and tiny-targets", () => {
    expect(load("small-text")).toContain("font-size:9px");
    expect(load("color-only")).toContain("border-color:#d32f2f");
    expect(load("no-focus")).toContain("outline:none");
    expect(load("tiny-targets")).toContain("width:14px");
  });

  it("documents a known axe-core blind spot: placeholder-only fields pass", async () => {
    expect((await violatedRules(load("placeholder-only"))).has("label")).toBe(false);
  });
});

describe("the page inspector script in scan.py (context given to the AI)", () => {
  const scanSource = fs.readFileSync(path.resolve(here, "../../backend/scan.py"), "utf8");
  const script = scanSource.match(/PAGE_INFO_SCRIPT = """\n([\s\S]*?)\n"""/)[1];

  function inspect(id) {
    const dom = new JSDOM(load(id), { runScripts: "outside-only" });
    // jsdom has no layout engine, so innerText is missing: use textContent for this check only.
    Object.defineProperty(dom.window.HTMLElement.prototype, "innerText", {
      get() { return this.textContent; },
    });
    return dom.window.eval(`(${script})()`);
  }

  it("reports button names (ARIA labels) that the original context lacked", () => {
    const buttons = inspect("tiny-targets").buttons;
    expect(buttons).toHaveLength(8);
    expect(buttons[0]).toMatchObject({ text: "", ariaLabel: "Action 1" });
    expect(inspect("empty-button").buttons[0]).toMatchObject({ text: "", ariaLabel: null });
  });

  it("reports the page language and landmarks", () => {
    expect(inspect("missing-lang").lang).toBeNull();
    expect(inspect("clean-article").lang).toBe("en");
    expect(inspect("no-landmarks").landmarks).toEqual([]);
    expect(inspect("clean-article").landmarks.map((l) => l.tag)).toEqual(["header", "nav", "main", "footer"]);
  });

  it("reports field labels and keeps the original field properties", () => {
    const [field] = inspect("placeholder-only").formFields;
    expect(field).toMatchObject({ tag: "INPUT", type: "text", placeholder: "Your name", labels: [], ariaLabel: null });
    expect(inspect("clean-form").formFields[0].labels).toEqual(["Full name (required)"]);
  });

  it("still reports the original context fields", () => {
    const info = inspect("clean-article");
    expect(Object.keys(info)).toEqual(expect.arrayContaining(["title", "headings", "links", "images", "formFields"]));
  });
});
