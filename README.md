# ClaimPilot
AI consumer-resolution agent. Backend: FastAPI + SQLAlchemy (+ Gemini). Frontend: React + TypeScript + Vite.

## Prerequisites
- Python 3.11+
- Node.js 20+ (with `npm`)
- A Google Gemini API key (`GEMINI_API_KEY`) for live AI extraction, policy analysis, and agent orchestration.

## 1. Run Backend (FastAPI)

**Windows (PowerShell):**
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
# Add your GEMINI_API_KEY in backend\.env
.\.venv\Scripts\uvicorn.exe app.main:app --reload
```

**macOS / Linux:**
```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Add your GEMINI_API_KEY in backend/.env
uvicorn app.main:app --reload
```

Backend API: http://127.0.0.1:8000  
API Docs: http://127.0.0.1:8000/docs

## Authentication and production security

The browser app provides registration and sign-in. Access tokens stay in memory only; reloading the page signs the user out. Protected JSON requests, uploads, and downloads use the same bearer token. Do not put access tokens in local storage, session storage, URLs, or logs.

Demo-header authentication (`X-User-Id`) is disabled by default. Keep `ALLOW_DEMO_HEADER=false` outside isolated local testing. Unknown token subjects are not provisioned as profiles. In production, set `APP_ENV=production`, keep demo-header authentication disabled, and supply a strong, unique `AUTH_SECRET` through the deployment's secret manager. Startup rejects the built-in development key, known placeholder, short secrets, enabled demo-header authentication, and SQLite as the production database.

Login and registration use atomic, database-backed fixed-window limits shared across workers and instances that use the same PostgreSQL database. Login is limited to 5 attempts per email and 60 per client IP per 15 minutes; registration is limited to 3 attempts per email and 20 per client IP per hour. Exceeding a limit returns HTTP 429 with `Retry-After`. Rate-limit keys are HMACed with `AUTH_SECRET`; the table stores no raw email addresses or IPs. Registration always returns the same generic 202 response for new and existing addresses; users sign in after submitting registration.

Every production instance must use the same shared PostgreSQL `DATABASE_URL` and the same `AUTH_SECRET`. Production startup requires an explicit `FORWARDED_ALLOW_IPS` allowlist, which Uvicorn uses to accept forwarded client IPs only from trusted proxies; wildcard `*` is rejected. Configure the actual proxy addresses and keep ingress/WAF rate limits enabled as defense in depth. Production CORS uses the explicit Vercel origin in `render.yaml`; update it only when the trusted frontend origin changes.

Passwords must be at least 12 characters for new registrations and use Argon2id. Existing PBKDF2 hashes remain verifiable and are upgraded on successful login. Uploads default to a 10 MiB file limit (`MAX_UPLOAD_BYTES`). An ASGI limit buffers and checks the complete upload request before multipart parsing, including requests with missing or misleading `Content-Length`; its cap allows 64 KiB for multipart framing and fields and spills request bodies above 64 KiB from memory to a temporary file. The storage layer also enforces the file limit while streaming and validates file signatures. Uploads are held in private quarantine while a configured ClamAV `clamd` service scans them. PDF/image parsers, extraction, OCR, AI, approval attachment selection, and downloads are gated until ClamAV returns a clean verdict and post-scan format validation succeeds. Infected, unsupported, failed, and unavailable scans remain quarantined; failed/unavailable scans can be retried by the case owner. No scanner result is assumed clean.

Production `AUTH_SECRET` must be a URL-safe encoding of at least 32 cryptographically random bytes. Generate and store it with a trusted secrets manager; do not use a human-created phrase, reuse a development value, commit it, or put it in logs. The startup check rejects non-URL-safe, short, repetitive, and low-entropy values, but cannot prove how a supplied secret was generated.

Configure `MALWARE_SCANNER_HOST` to a private, reachable `clamd` service, with `MALWARE_SCANNER_PORT` and `MALWARE_SCANNER_TIMEOUT_SECONDS` as needed. Production startup fails without a scanner host. Do not expose ClamAV's unauthenticated daemon port publicly. `render.yaml` intentionally leaves the host unsynchronized so the operator must provide the private scanner endpoint in the deployment environment.

### Production frontend and durable document storage

The frontend API base URL is embedded at build time. Set the Vercel build environment variable `VITE_API_URL` to the actual API URL (currently `https://claimpilot-22ot.onrender.com`) and redeploy the frontend after changing it. The API's `CORS_ORIGINS` must explicitly include `https://frontend-wheat-three-9uzn8ad5cx.vercel.app`; production startup rejects a missing frontend origin, wildcard origins, or non-HTTPS origins. Render dashboard values can override `render.yaml`. After updating the service environment, redeploy and verify an `OPTIONS` request from the exact Vercel origin with `Access-Control-Request-Method: POST` and `Access-Control-Request-Headers: authorization,content-type` returns 200 with the matching `Access-Control-Allow-Origin`. Do not enable credentialed CORS.

Production document storage must use a private Supabase Storage bucket. Set `STORAGE_BACKEND=supabase`, `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, and `SUPABASE_BUCKET` in the backend's secret/environment manager; keep the service key server-side and never expose it to Vite or the browser. The bucket must be created as private before startup. The service stores pending files under `quarantine/` and only moves a file to `clean/` after the scanner and format checks approve it. The backend downloads objects to temporary local files for scanning and processing, removes those copies after use, and does not issue public or signed download URLs. Production startup rejects local filesystem storage rather than silently using an ephemeral instance disk.

This code does not migrate existing filesystem documents or configure production services. Before a production cutover, preserve and back up the existing database and uploads, provision the private bucket and scanner, and plan a separately reviewed migration that copies and verifies each legacy object before changing the service environment. Back up the database and the object bucket together; restore both from a consistent recovery point. Upload, scan, and retrieval failures fail closed. Deletion stages the object and restores it if the database transaction fails; if remote cleanup fails after the row is deleted, the inaccessible quarantine tombstone requires operator cleanup. The live CORS preflight must be checked after deployment; a source manifest alone does not prove that the active Render service has the current environment.

Before deploying this application version to an existing PostgreSQL database, apply `backend/migrations/002_security_workflow_closure.sql`. Existing documents become pending and must pass a scan before use; existing pending/approved actions are invalidated because their reviewed payloads did not bind exact selected attachments. The migration is not run automatically, and this repository does not change any deployed service or database.

## 2. Run Frontend (React + Vite)

Open a second terminal:
```bash
cd frontend
npm install
npm run dev
```

Frontend App: http://localhost:5173/

## 3. Run Backend Tests and Isolated End-to-End Journey
The tests use a unique temporary SQLite database and temporary upload directory per test process. They do not connect to a running API, production services, or a persistent project database. The end-to-end journey uses the local no-Gemini fallback and a mocked clean malware verdict; it is not proof of live AI or malware-scanner integration.

From the repository root:
```powershell
python -m unittest discover -s backend\tests -p "test_*.py"
python backend\tests\test_e2e_journey.py
```

The isolated end-to-end script can also be run from the backend directory:
```powershell
cd backend
python -m unittest discover -s tests -p "test_*.py"
python tests\test_e2e_journey.py
```

The script asserts that its database and upload paths are inside the test process's unique temporary root before creating or cleaning database tables. Do not change it to target a running service or persistent database.

Complaint approval prepares the reviewed message and selected evidence for the user; ClaimPilot does not transmit a complaint to a seller or portal. The user must submit it through the chosen external channel and then explicitly record that submission. “Submission recorded” therefore means user-reported completion, not a delivery receipt verified by ClaimPilot.
