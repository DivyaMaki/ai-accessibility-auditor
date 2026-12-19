// Backend API client. Set VITE_API_URL in frontend/.env for deployment.
export const API_URL = import.meta.env.VITE_API_URL || "http://127.0.0.1:8000";

async function request(path, options) {
  let response;

  try {
    response = await fetch(`${API_URL}${path}`, options);
  } catch {
    throw new Error(
      `Cannot reach the backend at ${API_URL}. Is the API running?`
    );
  }

  if (!response.ok) {
    let message = `Request failed (${response.status})`;

    try {
      const body = await response.json();

      if (typeof body.detail === "string") {
        message = body.detail;
      } else if (Array.isArray(body.detail)) {
        message = body.detail.map((item) => item.msg).join(", ");
      }
    } catch {
      // The error response had no JSON body; keep the generic message.
    }

    throw new Error(message);
  }

  return response.json();
}

export const getSummary = () => request("/dashboard/summary");
export const listScans = () => request("/scans?summary=true");
export const getScan = (id) => request(`/scans/${id}`);

export const startScan = (body) =>
  request("/scans", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

// A public deployment protects deleting scans and re-running AI with an admin
// key. The key lives only in the owner's browser (never in the public bundle):
//   localStorage.setItem("adminKey", "<your key>")
export function adminHeaders() {
  try {
    const key = window.localStorage.getItem("adminKey");
    return key ? { "X-API-Key": key } : {};
  } catch {
    return {};
  }
}

export const rerunAI = (id) =>
  request(`/scans/${id}/rerun-ai`, { method: "POST", headers: adminHeaders() });

export const deleteScan = (id) =>
  request(`/scans/${id}`, { method: "DELETE", headers: adminHeaders() });

export const screenshotSrc = (path) => `${API_URL}${path}`;
