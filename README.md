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

Demo-header authentication (`X-User-Id`) is disabled by default. Keep `ALLOW_DEMO_HEADER=false` outside isolated local testing. Unknown token subjects are not provisioned as profiles. In production, set `APP_ENV=production`, keep demo-header authentication disabled, and supply a strong, unique `AUTH_SECRET` through the deployment's secret manager. Startup rejects the built-in development key, known placeholder, short secrets, or enabled demo-header authentication. Render configuration generates the secret and marks the service as production.

The API does not include a shared rate-limit store. Before exposing it publicly, apply a source-IP rate limit at the trusted ingress/WAF for both `POST /api/auth/login` and `POST /api/auth/register` (for example, 10 requests/minute with a small burst, returning HTTP 429). A reverse-proxy operator can apply this Nginx policy:

```nginx
# Define in the http context. Trust forwarded client IPs only from known proxies.
limit_req_zone $binary_remote_addr zone=claimpilot_auth:10m rate=10r/m;
limit_req_status 429;

# Define in the API server context.
location ~ ^/api/auth/(login|register)$ {
    limit_req zone=claimpilot_auth burst=5 nodelay;
    proxy_pass http://claimpilot_backend;
}
```

Configure client-IP forwarding only for known proxy hops; otherwise clients may spoof the rate-limit key. Verify the rule is active at the production edge before public launch. No production service or database is changed by this repository configuration.

Passwords use Argon2id for new registrations. Existing PBKDF2 hashes remain verifiable and are upgraded on successful login. Uploads are size-capped while streaming and format-checked, but the application does not scan files for malware; deploy malware scanning/quarantine before relying on uploaded content in a high-risk environment.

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
