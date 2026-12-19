import { useEffect, useState } from "react";
import "./Dashboard.css";
import { deleteScan, getSummary, listScans, startScan } from "./api";
import { formatDate } from "./format";
import { AiBadge, ScoreRing, Shell, StatusBadge } from "./ui";

const SAMPLE_URL = "http://localhost:5173/sample";
const REFRESH_MS = 4000;

const goTo = (path) => window.location.assign(path);

function NewScanForm({ onNavigate }) {
  const [url, setUrl] = useState("");
  const [maxPages, setMaxPages] = useState(5);
  const [skipAi, setSkipAi] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setSubmitting(true);

    try {
      const result = await startScan({
        url: url.trim(),
        max_pages: Number(maxPages),
        skip_ai: skipAi,
      });
      onNavigate(`/dashboard/scans/${result.scan_id}`);
    } catch (err) {
      setError(err.message);
      setSubmitting(false);
    }
  }

  return (
    <section className="panel scan-form-panel" aria-labelledby="new-scan-heading">
      <h2 id="new-scan-heading">Scan a website</h2>

      <form onSubmit={handleSubmit} className="scan-form">
        <div className="field field-grow">
          <label htmlFor="scan-url">Website URL</label>
          <input
            id="scan-url"
            type="url"
            required
            placeholder="https://example.com"
            value={url}
            onChange={(event) => setUrl(event.target.value)}
            aria-describedby={error ? "scan-error" : undefined}
          />
        </div>

        <div className="field">
          <label htmlFor="scan-pages">Max pages</label>
          <select
            id="scan-pages"
            value={maxPages}
            onChange={(event) => setMaxPages(event.target.value)}
          >
            {[1, 3, 5, 10].map((count) => (
              <option key={count} value={count}>
                {count}
              </option>
            ))}
          </select>
        </div>

        <button type="submit" className="dashboard-button" disabled={submitting}>
          {submitting ? "Starting…" : "Start scan"}
        </button>
      </form>

      <div className="form-options">
        <label className="checkbox">
          <input
            type="checkbox"
            checked={skipAi}
            onChange={(event) => setSkipAi(event.target.checked)}
          />
          Skip AI analysis (faster)
        </label>

        <button type="button" className="link-button" onClick={() => setUrl(SAMPLE_URL)}>
          Use the sample website
        </button>
      </div>

      {error && (
        <p id="scan-error" className="form-error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}

function Dashboard({ onNavigate = goTo }) {
  const [summary, setSummary] = useState(null);
  const [scans, setScans] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    let cancelled = false;

    async function load() {
      try {
        const [summaryData, scansData] = await Promise.all([
          getSummary(),
          listScans(),
        ]);
        if (cancelled) return;
        setSummary(summaryData);
        setScans(scansData.scans || []);
        setError("");
      } catch (err) {
        if (!cancelled) setError(err.message);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    load();

    return () => {
      cancelled = true;
    };
  }, [refreshKey]);

  const hasActiveScan = scans.some((scan) =>
    ["queued", "running"].includes(scan.status)
  );

  useEffect(() => {
    if (!hasActiveScan) return undefined;
    const timer = setInterval(() => setRefreshKey((key) => key + 1), REFRESH_MS);
    return () => clearInterval(timer);
  }, [hasActiveScan]);

  async function handleDelete(scan) {
    if (!window.confirm(`Delete the scan of ${scan.website_url}?`)) return;

    try {
      await deleteScan(scan._id);
      setRefreshKey((key) => key + 1);
    } catch (err) {
      setError(err.message);
    }
  }

  if (loading) {
    return (
      <Shell active="overview">
        <p className="dashboard-loading" role="status">Loading dashboard…</p>
      </Shell>
    );
  }

  const severityCounts = summary?.severity_counts || {};
  const totalViolations = summary?.total_violations || 0;

  return (
    <Shell active="overview">
      <header className="dashboard-header">
        <div>
          <p className="dashboard-eyebrow">WORKSPACE / OVERVIEW</p>
          <h1>Accessibility Overview</h1>
          <p>Scan websites, track issues and review AI-assisted findings.</p>
        </div>
      </header>

      {error && (
        <p className="dashboard-error" role="alert">
          {error}
        </p>
      )}

      <NewScanForm onNavigate={onNavigate} />

      {summary && (
        <>
          <section className="stats-grid" aria-label="Summary statistics">
            <article className="stat-card">
              <p>Total scans</p>
              <h2>{summary.total_scans}</h2>
              <span>Saved scan records</span>
            </article>

            <article className="stat-card">
              <p>Pages scanned</p>
              <h2>{summary.total_pages}</h2>
              <span>Across all scans</span>
            </article>

            <article className="stat-card">
              <p>Violations</p>
              <h2>{totalViolations}</h2>
              <span>Rules flagged by axe-core</span>
            </article>

            <article className="stat-card">
              <p>Average score</p>
              <h2>{summary.average_score ?? "—"}</h2>
              <span>Out of 100, completed scans</span>
            </article>
          </section>

          <section className="dashboard-content">
            <article className="panel severity-panel">
              <div className="panel-heading">
                <div>
                  <h2>Violation severity</h2>
                  <p>Distribution across saved scans</p>
                </div>
              </div>

              {Object.entries(severityCounts).map(([severity, count]) => (
                <div className="severity-row" key={severity}>
                  <div className="severity-info">
                    <span>{severity}</span>
                    <strong>{count}</strong>
                  </div>

                  <div className="severity-track" aria-hidden="true">
                    <div
                      className={`severity-fill ${severity.toLowerCase()}`}
                      style={{
                        width: `${totalViolations ? (count / totalViolations) * 100 : 0}%`,
                      }}
                    />
                  </div>
                </div>
              ))}
            </article>

            <article className="panel scan-panel" id="scans">
              <div className="panel-heading">
                <div>
                  <h2>Scan history</h2>
                  <p>Open a scan to see its full report</p>
                </div>
              </div>

              {scans.length === 0 ? (
                <p>No scans yet. Start one above.</p>
              ) : (
                <ul className="scan-list">
                  {scans.map((scan) => (
                    <li className="scan-item" key={scan._id}>
                      <ScoreRing score={scan.score} size={48} />

                      <div className="scan-details">
                        <a href={`/dashboard/scans/${scan._id}`}>
                          {scan.website_url}
                        </a>
                        <span>
                          {formatDate(scan.scanned_at)} · {scan.total_pages} pages ·{" "}
                          {scan.total_violations} violations
                        </span>
                      </div>

                      <div className="scan-badges">
                        <StatusBadge status={scan.status} />
                        <AiBadge status={scan.ai_status} />
                      </div>

                      <button
                        type="button"
                        className="icon-button"
                        onClick={() => handleDelete(scan)}
                        aria-label={`Delete scan of ${scan.website_url}`}
                      >
                        Delete
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </article>
          </section>
        </>
      )}
    </Shell>
  );
}

export default Dashboard;
