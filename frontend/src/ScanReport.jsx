import { useEffect, useRef, useState } from "react";
import "./Dashboard.css";
import { getScan, rerunAI, screenshotSrc } from "./api";
import { formatDate, pagePath } from "./format";
import {
  AiBadge,
  Markdown,
  ScoreRing,
  Shell,
  SeverityPill,
  StatusBadge,
} from "./ui";

const ACTIVE = ["queued", "running"];
const STEPS = ["Queued", "Crawling pages", "AI analysis", "Complete"];

function stepIndex(scan) {
  const phase = scan.progress?.phase;
  if (scan.status === "queued") return 0;
  if (phase === "ai") return 2;
  return 1;
}

function ProgressView({ scan }) {
  const current = stepIndex(scan);
  const crawled = scan.progress?.pages_scanned || 0;

  return (
    <section className="panel" aria-labelledby="progress-heading">
      <h2 id="progress-heading">Scan in progress</h2>

      <ol className="steps">
        {STEPS.map((label, index) => (
          <li
            key={label}
            className={index < current ? "done" : index === current ? "current" : ""}
            aria-current={index === current ? "step" : undefined}
          >
            {label}
          </li>
        ))}
      </ol>

      <p role="status" aria-live="polite">
        {current === 0 && "Waiting for the scanner to start…"}
        {current === 1 && `Crawled ${crawled} page${crawled === 1 ? "" : "s"} so far…`}
        {current === 2 && "Gemini is reviewing the screenshots. This can take a few minutes."}
      </p>
    </section>
  );
}

function Finding({ rec, selected, canHighlight, onHighlight }) {
  const selectors = rec.affected_selectors || [];

  return (
    <article className="finding" id={`axe-${rec.rule_id}`}>
      <header className="finding-header">
        <SeverityPill impact={rec.severity} />
        <h4>{rec.title}</h4>
      </header>

      <p className="finding-meta">
        {rec.rule_id} · {rec.wcag}
        {rec.source === "generic" ? " · generic guidance" : ""}
      </p>

      <p>{rec.description}</p>
      <p>
        <strong>How to fix:</strong> {rec.recommendation}
      </p>

      {canHighlight && (
        <button type="button" className="secondary-button" aria-pressed={selected} onClick={onHighlight}>
          {selected ? "Clear screenshot highlight" : "Highlight on screenshot"}
        </button>
      )}

      {selectors.length > 0 && (
        <details>
          <summary>Affected elements ({selectors.length})</summary>
          <ul className="selector-list">
            {selectors.slice(0, 10).map((selector) => (
              <li key={selector}>
                <code>{selector}</code>
              </li>
            ))}
          </ul>
        </details>
      )}

      {rec.help_url && (
        <a href={rec.help_url} target="_blank" rel="noreferrer">
          Learn more (opens in a new tab)
        </a>
      )}
    </article>
  );
}

function screenshotHighlights(rec, metadata) {
  if (!metadata?.width || !metadata?.height) return [];
  const origin = metadata.origin || { x: 0, y: 0 };
  return (rec?.affected_elements || []).flatMap((element) => {
    const rect = element.screenshot_bounds;
    if (!rect) return [];
    const left = Math.max(0, rect.x - origin.x);
    const top = Math.max(0, rect.y - origin.y);
    const right = Math.min(metadata.width, rect.x - origin.x + rect.width);
    const bottom = Math.min(metadata.height, rect.y - origin.y + rect.height);
    if (right <= left || bottom <= top) return [];
    return [{
      left: `${left / metadata.width * 100}%`,
      top: `${top / metadata.height * 100}%`,
      width: `${(right - left) / metadata.width * 100}%`,
      height: `${(bottom - top) / metadata.height * 100}%`,
    }];
  });
}

function scrollToHighlight(shot) {
  const first = shot?.querySelector(".shot-highlight");
  if (first) shot.scrollTop = Math.max(0, first.offsetTop - 24);
}

const KEYBOARD_STOP = {
  step_limit: "Stopped at the Tab limit.",
  document_or_browser: "Focus returned to the document or browser.",
  repeated_focus: "A previously visited element received focus again.",
  check_error: "The check could not finish.",
};

function AiFindings({ vision, recs }) {
  if (vision.status !== "completed") {
    return <p>{vision.error || "No AI analysis is available for this page."}</p>;
  }
  if (!Array.isArray(vision.findings)) {
    return <Markdown text={vision.analysis} />;
  }
  if (!vision.findings.length) return <p>No additional observations were reported.</p>;
  return (
    <div className="ai-findings">
      {vision.findings.map((finding, index) => {
        const related = recs.filter((rec) => finding.related_axe_rule_ids?.includes(rec.rule_id));
        return (
          <article className="finding ai-finding" key={`${finding.title}-${index}`}>
            <header className="finding-header">
              <h4>{finding.title}</h4>
              <span className="ai-confidence">{finding.confidence || "Unknown"} confidence</span>
            </header>
            {finding.description && <p>{finding.description}</p>}
            {finding.evidence && <p><strong>Evidence</strong> {finding.evidence}</p>}
            {finding.impact && <p><strong>Potential impact</strong> {finding.impact}</p>}
            {finding.suggested_fix && <p><strong>Suggested fix</strong> {finding.suggested_fix}</p>}
            {finding.verification && (
              <div className="verification">
                <strong>{{
                  measurement_supports: "Measurement supports observation",
                  measurement_does_not_support: "Measurement does not support observation",
                  needs_review: "Needs review",
                }[finding.verification.status] || "Needs review"}</strong>
                {" · "}{finding.verification.detail}
                {finding.verification.selector && (
                  <details><summary>Measured element</summary><code>{finding.verification.selector}</code></details>
                )}
              </div>
            )}
            {related.length > 0 && (
              <p>Possible overlap with axe-core{" "}
                {related.map((rec, i) => (
                  <span key={rec.rule_id}>{i > 0 ? ", " : ""}<a href={`#axe-${rec.rule_id}`}>{rec.title}</a></span>
                ))}
              </p>
            )}
            <p className="muted">Verify this observation manually.</p>
          </article>
        );
      })}
    </div>
  );
}

function KeyboardPanel({ audit }) {
  if (!audit) return null;
  const steps = audit.steps || [];
  const flagged = steps.filter((step) => step.needs_indicator_review).length;
  return (
    <details className="ai-panel keyboard-panel" open>
      <summary>Keyboard navigation</summary>
      <p className="muted">
        Advisory Tab observations. The check looks for outlines and shadows while focused.
        Other visual indicators and focus order need human review.
      </p>
      <p>Tab stops observed: {steps.length} · Indicator reviews: {flagged}</p>
      <p className="muted">{KEYBOARD_STOP[audit.stop_reason]}</p>
      {audit.error && <p>Check incomplete. {audit.error}</p>}
      {steps.length > 0 && (
        <ol className="keyboard-steps">
          {steps.map((step, index) => (
            <li key={`${step.selector}-${index}`}>
              <strong>{step.label || step.tag}</strong>{" "}
              {step.needs_indicator_review && <span>· Review focus indicator</span>}
              <br /><code>{step.selector}</code>
            </li>
          ))}
        </ol>
      )}
    </details>
  );
}

function PagePanel({ page }) {
  const recs = page.recommendations?.recommendations || [];
  const vision = page.vision_ai || {};
  const [selectedRule, setSelectedRule] = useState(null);
  const shotRef = useRef(null);
  const selectedRec = recs.find((rec) => rec.rule_id === selectedRule);
  const highlights = screenshotHighlights(selectedRec, page.screenshot_metadata);

  useEffect(() => {
    if (selectedRule) scrollToHighlight(shotRef.current);
  }, [selectedRule]);

  return (
    <section className="page-panel" aria-labelledby="page-heading">
      <div className="page-title-row">
        <h2 id="page-heading">{pagePath(page.url)}</h2>
        <ScoreRing score={page.score} size={64} />
      </div>
      <p className="muted">{page.url}</p>

      <div className="page-grid">
        <figure className="shot">
          {page.screenshot_url ? (
            <div
              ref={shotRef}
              className="shot-scroll"
              tabIndex={0}
              role="group"
              aria-label="Page screenshot (scrollable)"
            >
              <div className="shot-image">
                <img
                  src={screenshotSrc(page.screenshot_url)}
                  alt={`Screenshot of ${page.url}`}
                  loading="lazy"
                  onLoad={() => scrollToHighlight(shotRef.current)}
                />
                {highlights.map((style, index) => (
                  <span key={index} className="shot-highlight" style={style} aria-hidden="true" />
                ))}
              </div>
            </div>
          ) : (
            <p className="muted">No screenshot was captured for this page.</p>
          )}
        </figure>

        <div className="findings">
          <h3>
            Accessibility findings <span className="count">{recs.length}</span>
          </h3>

          {recs.length === 0 ? (
            <p>axe-core found no violations on this page.</p>
          ) : (
            recs.map((rec) => (
              <Finding
                key={rec.rule_id}
                rec={rec}
                selected={selectedRule === rec.rule_id}
                canHighlight={Boolean(page.screenshot_url && screenshotHighlights(rec, page.screenshot_metadata).length)}
                onHighlight={() => setSelectedRule((rule) => rule === rec.rule_id ? null : rec.rule_id)}
              />
            ))
          )}

          <KeyboardPanel audit={page.keyboard_audit} />

          <details className="ai-panel" open>
            <summary>
              AI visual analysis{" "}
              <AiBadge status={vision.status === "completed" ? "completed" : "failed"} />
            </summary>

            {vision.status === "completed" && (
              <p className="muted">
                Advisory observations from Gemini. They are not confirmed WCAG
                violations and should be verified.
              </p>
            )}
            <AiFindings vision={vision} recs={recs} />
          </details>
        </div>
      </div>
    </section>
  );
}

function downloadJson(scan) {
  const blob = new Blob([JSON.stringify(scan, null, 2)], {
    type: "application/json",
  });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = `accessibility-scan-${scan._id}.json`;
  link.click();
  URL.revokeObjectURL(link.href);
}

function ScanReport({ scanId, pollMs = 2500 }) {
  const [scan, setScan] = useState(null);
  const [error, setError] = useState("");
  const [actionError, setActionError] = useState("");
  const [selected, setSelected] = useState(0);
  const [pollKey, setPollKey] = useState(0);
  const hasData = useRef(false);

  useEffect(() => {
    let cancelled = false;
    let timer;

    async function load() {
      try {
        const data = await getScan(scanId);
        if (cancelled) return;

        hasData.current = true;
        setScan(data);
        setError("");

        const working =
          ACTIVE.includes(data.status) || data.progress?.phase === "ai";
        if (working) timer = setTimeout(load, pollMs);
      } catch (err) {
        if (cancelled) return;
        setError(err.message);
        // Keep trying after a hiccup, but not when the scan does not exist.
        if (hasData.current) timer = setTimeout(load, pollMs * 2);
      }
    }

    load();

    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [scanId, pollMs, pollKey]);

  async function handleRerun() {
    setActionError("");
    try {
      await rerunAI(scanId);
      setPollKey((key) => key + 1);
    } catch (err) {
      setActionError(err.message);
    }
  }

  if (!scan && !error) {
    return (
      <Shell>
        <p className="dashboard-loading" role="status">Loading scan…</p>
      </Shell>
    );
  }

  if (!scan) {
    return (
      <Shell>
        <p className="dashboard-error" role="alert">{error}</p>
        <a href="/dashboard">← Back to overview</a>
      </Shell>
    );
  }

  const pages = scan.pages || [];
  const page = pages[Math.min(selected, Math.max(pages.length - 1, 0))];
  const aiRunning = scan.progress?.phase === "ai" && scan.status === "completed";
  const canRetryAi = ["failed", "partial", "skipped"].includes(scan.ai_status);

  return (
    <Shell>
      <a href="/dashboard" className="back-link">← Back to overview</a>

      <header className="dashboard-header">
        <div>
          <p className="dashboard-eyebrow">WORKSPACE / SCAN REPORT</p>
          <h1>Scan report</h1>
          <p className="report-url">{scan.website_url}</p>
          <p className="muted">
            {formatDate(scan.scanned_at)} · <StatusBadge status={scan.status} />{" "}
            <AiBadge status={scan.ai_status} />
          </p>
        </div>

        {scan.status === "completed" && (
          <div className="header-actions">
            <button type="button" className="secondary-button" onClick={() => downloadJson(scan)}>
              Export JSON
            </button>
            {canRetryAi && !aiRunning && (
              <button type="button" className="dashboard-button" onClick={handleRerun}>
                {scan.ai_status === "skipped" ? "Run AI analysis" : "Retry AI analysis"}
              </button>
            )}
          </div>
        )}
      </header>

      {actionError && <p className="dashboard-error" role="alert">{actionError}</p>}
      {error && <p className="dashboard-error" role="alert">{error}</p>}

      {ACTIVE.includes(scan.status) && <ProgressView scan={scan} />}

      {scan.status === "failed" && (
        <section className="panel" role="alert">
          <h2>This scan failed</h2>
          <p>{scan.error || "The scan could not be completed."}</p>
        </section>
      )}

      {aiRunning && (
        <p className="notice" role="status" aria-live="polite">
          AI analysis is running. This page updates automatically.
        </p>
      )}

      {scan.status === "completed" && (
        <>
          <section className="report-summary" aria-label="Scan summary">
            <div className="score-card">
              <ScoreRing score={scan.score} size={120} />
              <p>Overall score</p>
            </div>

            <div className="stats-grid">
              <article className="stat-card">
                <p>Pages</p>
                <h2>{scan.total_pages}</h2>
                <span>Scanned</span>
              </article>
              <article className="stat-card">
                <p>Violations</p>
                <h2>{scan.total_violations}</h2>
                <span>Rules flagged</span>
              </article>
              <article className="stat-card">
                <p>Passed</p>
                <h2>{scan.total_passed}</h2>
                <span>Rule checks</span>
              </article>
            </div>
          </section>

          {pages.length > 1 && (
            <nav className="page-tabs" aria-label="Pages in this scan">
              {pages.map((item, index) => (
                <button
                  type="button"
                  key={item.url}
                  aria-pressed={index === selected}
                  className={index === selected ? "tab selected" : "tab"}
                  onClick={() => setSelected(index)}
                >
                  {pagePath(item.url)}
                  <span className="tab-score">{item.score?.value ?? "—"}</span>
                </button>
              ))}
            </nav>
          )}

          {page && <PagePanel key={page.url} page={page} />}
        </>
      )}
    </Shell>
  );
}

export default ScanReport;
