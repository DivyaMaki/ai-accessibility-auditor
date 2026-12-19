// Small shared UI pieces used by the dashboard pages.
import { GRADE_COLORS, severityLabel } from "./format";

export function ScoreRing({ score, size = 96 }) {
  const value = score?.value;

  if (typeof value !== "number") {
    return (
      <span className="score-none" aria-label="No score yet">
        —
      </span>
    );
  }

  const radius = 42;
  const circumference = 2 * Math.PI * radius;
  const color = GRADE_COLORS[score.grade] || GRADE_COLORS.F;

  return (
    <svg
      role="img"
      aria-label={`Accessibility score ${value} out of 100, grade ${score.grade}`}
      viewBox="0 0 100 100"
      width={size}
      height={size}
      className="score-ring"
    >
      <circle cx="50" cy="50" r={radius} fill="none" stroke="#dfe5e0" strokeWidth="9" />
      <circle
        cx="50"
        cy="50"
        r={radius}
        fill="none"
        stroke={color}
        strokeWidth="9"
        strokeLinecap="round"
        strokeDasharray={circumference}
        strokeDashoffset={circumference * (1 - value / 100)}
        transform="rotate(-90 50 50)"
      />
      <text x="50" y="47" textAnchor="middle" dominantBaseline="central"
        fontSize="28" fontWeight="700" fill="#202b25">
        {value}
      </text>
      <text x="50" y="69" textAnchor="middle" fontSize="13" fontWeight="700" fill={color}>
        {score.grade}
      </text>
    </svg>
  );
}

const STATUS_LABELS = {
  queued: "Queued",
  running: "Running",
  completed: "Completed",
  failed: "Failed",
};

export function StatusBadge({ status }) {
  return (
    <span className={`badge badge-${status}`}>
      {STATUS_LABELS[status] || status}
    </span>
  );
}

const AI_LABELS = {
  completed: "AI analysis complete",
  partial: "AI partly complete",
  failed: "AI analysis failed",
  skipped: "AI skipped",
};

export function AiBadge({ status }) {
  if (!AI_LABELS[status]) return null;

  return <span className={`badge badge-ai-${status}`}>{AI_LABELS[status]}</span>;
}

export function SeverityPill({ impact }) {
  const label = severityLabel(impact);

  return <span className={`pill pill-${label.toLowerCase()}`}>{label}</span>;
}

// ---------- minimal, safe Markdown (headings, bullets, **bold**, `code`) ----------

function renderInline(text) {
  return text
    .split(/(\*\*[^*]+\*\*|`[^`]+`)/g)
    .filter(Boolean)
    .map((part, index) => {
      if (part.length > 4 && part.startsWith("**") && part.endsWith("**")) {
        return <strong key={index}>{part.slice(2, -2)}</strong>;
      }
      if (part.length > 2 && part.startsWith("`") && part.endsWith("`")) {
        return <code key={index}>{part.slice(1, -1)}</code>;
      }
      return part;
    });
}

export function Markdown({ text }) {
  const blocks = [];
  let items = [];

  const flushList = () => {
    if (items.length) {
      blocks.push(<ul key={`list-${blocks.length}`}>{items}</ul>);
      items = [];
    }
  };

  (text || "").split("\n").forEach((raw, index) => {
    const line = raw.trimEnd();
    const heading = line.match(/^#{1,6}\s+(.*)$/);
    const bullet = line.match(/^\s*(?:[-*]|\d+\.)\s+(.*)$/);

    if (heading) {
      flushList();
      blocks.push(<h4 key={index}>{renderInline(heading[1])}</h4>);
    } else if (bullet) {
      // Indented bullets are details of the bullet above them.
      const indent = line.length - line.trimStart().length;
      items.push(
        <li key={index} className={indent >= 2 ? "md-nested" : "md-top"}>
          {renderInline(bullet[1])}
        </li>
      );
    } else if (line.trim() === "") {
      flushList();
    } else {
      flushList();
      blocks.push(<p key={index}>{renderInline(line)}</p>);
    }
  });

  flushList();

  return <div className="markdown">{blocks}</div>;
}

// ---------- page frame ----------

export function Shell({ active, children }) {
  return (
    <div className="dashboard">
      <a className="skip-link" href="#main">
        Skip to main content
      </a>

      <aside className="dashboard-sidebar" aria-label="Sidebar">
        <div className="dashboard-brand">
          ACCESS<span>GUARD</span>
        </div>

        <p className="sidebar-label">WORKSPACE</p>

        <nav className="dashboard-nav" aria-label="Main">
          <a
            href="/dashboard"
            className={active === "overview" ? "active" : undefined}
            aria-current={active === "overview" ? "page" : undefined}
          >
            Overview
          </a>
          <a href="/dashboard#scans">Scan History</a>
          <a href="/sample">Sample Website</a>
        </nav>

        <div className="sidebar-footer">AI Website Accessibility Auditor</div>
      </aside>

      <main id="main" className="dashboard-main" tabIndex={-1}>
        {children}
      </main>
    </div>
  );
}
