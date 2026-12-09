# ClaimPilot
AI consumer-resolution agent. Backend: FastAPI + SQLAlchemy (+ Gemini). Frontend: React/Vite (next module).

## Run backend
```
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```
Docs: http://localhost:8000/docs
