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
