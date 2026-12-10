# ClaimPilot

<p align="center">
  <strong>From complaint chaos to a clear, evidence-backed next step.</strong><br />
  ClaimPilot helps consumers organize a complaint, understand their evidence, and prepare a resolution they can review and submit themselves.
</p>

<p align="center">
  <a href="https://frontend-wheat-three-9uzn8ad5cx.vercel.app/"><strong>Open ClaimPilot</strong></a>
  &nbsp;·&nbsp;
  <a href="https://claimpilot-22ot.onrender.com/docs"><strong>API documentation</strong></a>
</p>

<p align="center">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" />
  <img alt="FastAPI" src="https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white" />
  <img alt="React" src="https://img.shields.io/badge/UI-React-149ECA?logo=react&logoColor=white" />
  <img alt="TypeScript" src="https://img.shields.io/badge/Language-TypeScript-3178C6?logo=typescript&logoColor=white" />
</p>

<p align="center">
  <a href="#a-guided-tour">Tour</a> &nbsp;·&nbsp;
  <a href="#what-claimpilot-does">Features</a> &nbsp;·&nbsp;
  <a href="#try-it-locally">Run locally</a> &nbsp;·&nbsp;
  <a href="#configuration-reference">Configuration</a> &nbsp;·&nbsp;
  <a href="#tests-and-checks">Tests</a>
</p>

> **Important:** ClaimPilot prepares complaint materials; it does **not** send complaints to sellers, government portals, email, or messaging services. You review the proposal, submit it through the channel you choose, and can then record that you submitted it. Submission records are user-reported, not delivery receipts verified by ClaimPilot.

---

## A guided tour

ClaimPilot is designed to make a confusing consumer complaint easier to understand and act on. Follow the flow from your first description to the next step:

```mermaid
flowchart LR
    A[Describe the issue] --> B[Add supporting evidence]
    B --> C{Security scan}
    C -->|Approved| D[Extract facts and policy clauses]
    C -->|Not approved or unavailable| Q[Keep quarantined]
    D --> E[Review questions, evidence, and contradictions]
    E --> F[Explore resolution options]
    F --> G[Review the exact proposed message and files]
    G --> H[Approve preparation]
    H --> I[Submit it yourself]
    I --> J[Record submission and track follow-up]
```

<details>
  <summary><strong>1 · Build a clear case</strong></summary>

  Describe the product or service, the seller, what happened, and the outcome you want. ClaimPilot keeps the complaint details, evidence, and later progress together in a case workspace.
</details>

<details>
  <summary><strong>2 · Add evidence safely</strong></summary>

  Upload PDF, PNG, JPEG, WebP, or UTF-8 text files. Uploads are size-limited, signature-checked, and placed in quarantine until the configured malware scanner approves them. Unsupported, infected, failed, or unscanned files stay unavailable to processing and downloads.

  The default file limit is 10 MiB. PDF processing is capped at 100 pages, with OCR limited to 20 pages per document; additional pixel, text, and processing-time limits help bound parser work.
</details>

<details>
  <summary><strong>3 · Understand the evidence</strong></summary>

  When Gemini is configured, ClaimPilot can extract stated facts and policy clauses from clean documents, surface missing information and contradictions, and help organize the case. AI output is assistance—not a legal determination—and should be checked against the original evidence.
</details>

<details>
  <summary><strong>4 · Compare possible next steps</strong></summary>

  Review the case summary, extracted evidence, questions, policy clauses, readiness guidance, resolution options, and generated complaint package. The app is designed to show uncertainty and request missing information rather than silently inventing facts.
</details>

<details>
  <summary><strong>5 · Approve preparation—not an automatic send</strong></summary>

  Inspect the exact recipient, channel, subject, message, and selected attachments before approval. Approval binds to that reviewed payload. ClaimPilot then prepares the materials and instructions; you still submit them yourself through the seller’s channel.
</details>

<details>
  <summary><strong>6 · Keep track of what happens next</strong></summary>

  After submitting externally, you can record the channel, reference number, and notes, capture a response, and manage follow-up reminders. A recorded submission reflects what the user reported.
</details>

---

## What ClaimPilot does

| Capability | What it helps with |
|---|---|
| **Case workspace** | Keep the complaint, evidence, plan, approvals, and progress in one place. |
| **Evidence handling** | Upload common document and image formats with file-size, MIME, and signature checks. |
| **Malware quarantine** | Gate document viewing, extraction, AI analysis, and downloads until a clean scan verdict and format validation. |
| **AI-assisted analysis** | Extract document facts and policy clauses, identify gaps and contradictions, and guide investigation when Gemini is configured. |
| **Resolution guidance** | Review potential outcomes, readiness details, and a generated complaint package. |
| **Payload-bound approval** | Review the exact draft and selected attachments before approving preparation. |
| **Manual submission tracking** | Open external channels or download/copy prepared materials, submit yourself, and record the outcome. |
| **Follow-up tracking** | Manage reminders and capture company responses in the case workspace. |
| **Accessible interface** | Responsive React UI with keyboard and reduced-motion considerations. Accessibility checks are useful regression tests, not a claim of full WCAG certification. |

### Product boundaries

- ClaimPilot does not automatically email, message, or file complaints.
- The user is responsible for checking facts, choosing an appropriate channel, submitting materials, and reporting the submission accurately.
- Gemini-backed features require a configured API key. Without it, some workflows use a clearly limited demo fallback; the fallback is not equivalent to live AI analysis.
- Upload scanning requires a reachable ClamAV `clamd` service. Scanner downtime fails closed, so files remain quarantined.
- A mocked scanner or model in tests does not establish that a production scanner or AI service is available.

## Built with

| Layer | Technologies |
|---|---|
| Web application | React, TypeScript, Vite, Tailwind CSS |
| API | Python, FastAPI, Pydantic |
| Persistence | SQLAlchemy; SQLite for local development and PostgreSQL for production |
| Authentication | Signed JWT access tokens, Argon2id password hashing, legacy PBKDF2 verification and rehashing |
| AI | Google Gemini through the Google Gen AI SDK |
| File processing | PyMuPDF, Pillow, ClamAV `clamd` protocol |
| Production document storage | Private Supabase Storage bucket |
| Hosting configuration | Vercel frontend, Render API (environment configuration is operator-managed) |

## Architecture at a glance

```text
frontend/
  src/
    api.ts                 Typed API client and in-memory bearer token
    auth.tsx               Authentication context
    pages/                 Landing, sign-in, dashboard, new case, case workflow
    components/            Shared application layout
  tests/                   Frontend regression checks

backend/
  app/
    main.py                FastAPI application, CORS, lifecycle, health endpoint
    config.py              Environment and production configuration validation
    middleware.py          Pre-multipart upload request-body limit
    routers/               Authentication, cases, documents, workflow APIs
    services/              Auth, scanning, storage, extraction, AI, approvals, follow-ups
  migrations/              SQL schema migrations
  tests/                   Isolated backend security, workflow, and storage tests
```

## Try it locally

### Prerequisites

- Python 3.11 or newer
- Node.js 20 or newer and npm
- Gemini API key for live Gemini-assisted analysis
- A reachable ClamAV `clamd` service to accept and process real uploads; without it, uploads intentionally remain unavailable

### 1. Configure and run the API

From the repository root, open a terminal:

**Windows PowerShell**

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Edit `backend\.env` for your local setup. Add `GEMINI_API_KEY` for live AI features and set `MALWARE_SCANNER_HOST` to a reachable ClamAV service if you want to test real uploads. Then start the API:

```powershell
python -m uvicorn app.main:app --reload
```

**macOS / Linux**

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
test -f .env || cp .env.example .env
# Configure backend/.env, then:
uvicorn app.main:app --reload
```

The local API is at `http://127.0.0.1:8000`. Interactive OpenAPI docs are at [`http://127.0.0.1:8000/docs`](http://127.0.0.1:8000/docs), and the health endpoint is [`http://127.0.0.1:8000/api/health`](http://127.0.0.1:8000/api/health).

### 2. Run the web app

Open a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open [`http://localhost:5173`](http://localhost:5173). Vite proxies `/api` requests to `http://localhost:8000`; keep the backend running in the first terminal.

### 3. Follow the user journey

1. Register and sign in.
2. Create a case with the product, seller, issue, and requested outcome.
3. Upload supporting evidence and wait for the scan result.
4. Review the investigation, extracted evidence, questions, and recommended next steps.
5. Review and approve the exact proposed complaint materials.
6. Submit them yourself using the chosen channel.
7. Record the submission and track follow-ups or responses.

## Configuration reference

The development template is [`backend/.env.example`](backend/.env.example). Keep real credentials out of Git, frontend environment variables, browser storage, URLs, screenshots, and logs.

| Variable | Purpose | Notes |
|---|---|---|
| `APP_ENV` | Select development or production validation | Use `production` for a deployed API. |
| `DATABASE_URL` | SQLAlchemy database connection | SQLite is intended for local development; production requires shared PostgreSQL. |
| `AUTH_SECRET` | Sign access tokens and protect rate-limit identifiers | Production requires a generated URL-safe value representing at least 32 cryptographically random bytes. Store it in the platform’s secret manager. |
| `ALLOW_DEMO_HEADER` | Enable development-only `X-User-Id` authentication | Defaults to `false`; must remain `false` in production. |
| `GEMINI_API_KEY` | Enable live AI extraction and analysis | Keep it server-side. Empty means some features use limited demo fallback behavior. |
| `MAX_UPLOAD_BYTES` | Maximum uploaded file size | Defaults to 10 MiB. The request limit also allows a bounded multipart overhead. |
| `MALWARE_SCANNER_HOST` | Private ClamAV endpoint hostname | Required in production; do not expose the daemon publicly. |
| `MALWARE_SCANNER_PORT` | ClamAV port | Defaults to `3310`. |
| `MALWARE_SCANNER_TIMEOUT_SECONDS` | Scanner timeout | Defaults to `10`. Timeout or unavailability never means “clean.” |
| `CORS_ORIGINS` | Comma-separated trusted browser origins | Explicit HTTPS origins in production; no wildcard. |
| `FORWARDED_ALLOW_IPS` | Trusted reverse-proxy IPs for forwarded client addresses | Explicit allowlist required in production. |
| `STORAGE_BACKEND` | Local or Supabase object storage | Production requires `supabase`; no ephemeral local fallback. |
| `SUPABASE_URL` | Supabase project URL | Server-side only. |
| `SUPABASE_SERVICE_KEY` | Server-side storage credential | Secret; never expose to Vite or the browser. |
| `SUPABASE_BUCKET` | Private document bucket | Create the bucket as private before production use. |
| `STORAGE_REQUEST_TIMEOUT_SECONDS` | Object storage request timeout | Defaults to `30`. |

### Production deployment checklist

<details>
  <summary><strong>Expand before deploying</strong></summary>

  - Set Vercel build variable `VITE_API_URL` to the deployed API base URL, for example `https://claimpilot-22ot.onrender.com`.
  - Configure Render `CORS_ORIGINS` with the exact deployed frontend origin, for example `https://frontend-wheat-three-9uzn8ad5cx.vercel.app`. Add any preview or custom domains explicitly when trusted; do not use `*`.
  - Use a shared PostgreSQL database and a strong generated `AUTH_SECRET` stored as a secret.
  - Configure the private, reachable ClamAV service and private Supabase bucket plus server-side credentials.
  - Keep `ALLOW_DEMO_HEADER=false`; configure `FORWARDED_ALLOW_IPS` to the actual trusted proxy addresses.
  - Run the database migration [`002_security_workflow_closure.sql`](backend/migrations/002_security_workflow_closure.sql) through a reviewed release procedure before deploying the matching application version. It marks existing documents pending for scanning and invalidates pending/approved actions that were not bound to an exact reviewed payload.
  - Back up the database and document objects together. The application does not migrate existing local filesystem documents into Supabase.
  - After deployment, test an `OPTIONS` request from the exact frontend origin for the API methods and `Authorization` / `Content-Type` headers. A successful source build alone does not confirm deployed CORS or infrastructure.

  **Do not deploy against user data until storage, scanner, backups, migration effects, and restore procedures have been validated in a production-like environment.**
</details>

## Security and privacy

- Access tokens are held in browser memory only and are attached to protected JSON, upload, and download requests. Reloading the page signs the user out.
- New passwords use Argon2id with a 12-character minimum. Existing PBKDF2 hashes remain verifiable and are upgraded after successful login.
- Login and registration use database-backed rate limits. Production instances must share the same PostgreSQL database and authentication secret.
- Current authentication limits are 5 login attempts per email and 60 per client IP per 15 minutes; registration is limited to 3 attempts per email and 20 per IP per hour. Exceeding a limit returns HTTP 429 with `Retry-After`.
- JWTs are validated for the expected algorithm, token type, subject, timestamps, lifetime, and claim types. Token parsing details are not returned to clients.
- Unknown token subjects do not create profiles automatically.
- Uploads are size-limited before multipart parsing and while streaming to storage. File type, MIME, signature, and post-scan format are validated.
- Documents stay quarantined until the scanner returns a clean verdict. Processing and downloads are gated until approval.
- Production storage uses a private Supabase bucket; service credentials stay on the backend.
- When Gemini is configured, relevant case context and extracted document text may be sent to Google Gemini for analysis. Do not upload documents you do not have permission to process; consult the applicable provider terms and privacy requirements.
- ClaimPilot is not legal advice. Confirm extracted details and proposed actions against source documents and applicable requirements.

## Tests and checks

Backend tests configure a unique temporary SQLite database and temporary artifact directory. The isolated end-to-end journey runs against FastAPI’s test client; it does not connect to a live deployment. Its scanner and analysis fixtures are mocks and do not prove real malware detection or live Gemini integration.

From the repository root:

```powershell
python -m unittest discover -s backend\tests -p "test_*.py"
python backend\tests\test_e2e_journey.py
```

From the `backend` directory:

```powershell
python -m unittest discover -s tests -p "test_*.py"
python tests\test_e2e_journey.py
```

Frontend checks:

```bash
cd frontend
npm run test:a11y
npm run build
npm audit
```

The accessibility test suite includes a focused contrast regression check; it is not a full manual WCAG 2.2 AA audit.

## Roadmap ideas

- Validate the end-to-end flow with real, isolated PostgreSQL, ClamAV, and Supabase services.
- Improve integration and browser-level coverage for the full consumer journey.
- Continue strengthening accessibility through manual keyboard, screen-reader, zoom, and reflow testing.
- Explore verified delivery integrations only if they can provide reliable authentication, user approval, and delivery status.

## Contributing

1. Create a focused branch for your change.
2. Keep credentials, databases, uploads, and generated files out of commits.
3. Add regression tests for behavior or security changes.
4. Run the backend suite, frontend tests/build, and `git diff --check`.
5. Update this README when setup steps, configuration, or product behavior changes.

---

<p align="center">
  <strong>Make the next step clearer.</strong><br />
  ClaimPilot helps you organize the evidence and prepare your case—while keeping the final decision and submission in your hands.
</p>
