# Deploying

Three parts: a static frontend, a backend container (needs a real browser), and MongoDB.
The Docker files build in CI, but they have not yet been exercised on a real hosting platform, so follow the
checklist below and verify on your own host. Free-tier limits and prices change, so check each provider's
current terms.

## 1. MongoDB

Use a managed MongoDB (for example MongoDB Atlas' free tier) and copy its connection string into `MONGO_URI`.
Restrict network access to your backend's address where the provider allows it.

## 2. Backend (Docker)

Any host that runs a Docker image works (Render, Railway, Fly.io, a VPS...). Chromium is memory-hungry:
plan for at least 1-2 GB of RAM and verify under load.

```bash
docker build -t auditor-backend ./backend
```

Set these environment variables on the host:

| Variable | Value |
|---|---|
| `MONGO_URI` | your managed MongoDB string |
| `ALLOWED_ORIGINS` | the exact origin of your frontend, e.g. `https://auditor.example.com` |
| `ALLOW_PRIVATE_URLS` | `false` |
| `ADMIN_API_KEY` | a long random string |
| `TRUST_PROXY` | `true` (only if the host puts a reverse proxy in front) |
| `SCANS_PER_HOUR_PER_IP`, `MAX_SCANS_PER_DAY` | e.g. `5` and `100` |
| `GEMINI_API_KEY` etc. | or set `DISABLE_AI=true` for an axe-core-only demo that cannot spend quota |

Verify: open `https://<backend>/health`: it should say `"database": "ok"`.

## 3. Frontend (static)

```bash
cd frontend
VITE_API_URL=https://<your-backend> npm run build      # PowerShell: $env:VITE_API_URL="..." ; npm run build
```

Upload `dist/` to any static host (Vercel, Netlify, Cloudflare Pages, GitHub Pages...) with a fallback to
`index.html` for unknown paths so `/dashboard/scans/<id>` works. Or use `frontend/Dockerfile` (nginx).

To delete scans or re-run AI from the public site, open the browser console once and run
`localStorage.setItem("adminKey", "<your ADMIN_API_KEY>")`. The key never ships in the public bundle.

## Security checklist

- [ ] `ALLOW_PRIVATE_URLS=false`. Without it, anyone can make your server fetch internal addresses (SSRF).
- [ ] `ADMIN_API_KEY` set. Otherwise anyone can delete scans.
- [ ] Rate limits set, and `DISABLE_AI=true` unless you want strangers spending your Gemini quota.
- [ ] Gemini and database secrets only in the host's secret settings, never in git. Rotate any key that was ever shared.
- [ ] **Chromium sandbox.** The image sets `CHROMIUM_NO_SANDBOX=1` because containers usually lack the kernel features
      Chromium's sandbox needs. The container runs as an unprivileged user, but a scan renders untrusted websites, so keep
      the container free of secrets other than what it needs, give it no access to internal networks or the cloud metadata
      address, and prefer a host that sandboxes containers (or add a seccomp profile and drop the flag).
- [ ] The hostname check happens once before the browser resolves it again (DNS rebinding), so also restrict the
      container's outbound network at the platform level where you can.
- [ ] Scan history is visible to every visitor. Do not scan sites you do not want listed.
- [ ] Screenshots are stored on the container's disk and are lost on redeploy unless you mount a volume.

## Updating

Push to `main`: CI runs the tests, the frontend build, the benchmark gate and the Docker builds. Deploy only when it is green.
