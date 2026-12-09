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

Every production instance must use the same shared PostgreSQL `DATABASE_URL` and the same `AUTH_SECRET`. Production startup requires an explicit `FORWARDED_ALLOW_IPS` allowlist, which Uvicorn uses to accept forwarded client IPs only from trusted proxies; wildcard `*` is rejected. Configure the actual proxy addresses and keep ingress/WAF rate limits enabled as defense in depth. The repository does not change any deployed service or database.

Passwords use Argon2id for new registrations. Existing PBKDF2 hashes remain verifiable and are upgraded on successful login. Uploads are size-capped while streaming and format-checked, but the application does not scan uploaded files for malware and does not quarantine them pending a scan. Before accepting real user documents in production, implement malware scanning and quarantine: keep files unavailable to extraction, AI processing, workflows, and downloads until a scanner marks them clean; retain/quarantine or reject files on a malicious result, scanner error, or timeout. This is a deployment prerequisite, not an existing control.

## 2. Run Frontend (React + Vite)

Open a second terminal:
```bash
cd frontend
npm install
npm run dev
```

Frontend App: http://localhost:5173/

## 3. Run End-to-End Test
With the backend running:
```powershell
cd backend
.\.venv\Scripts\python.exe tests\test_e2e_journey.py
```
