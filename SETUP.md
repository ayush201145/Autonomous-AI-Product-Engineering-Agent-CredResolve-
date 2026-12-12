# Setup & Deployment Guide

## Prerequisites
- Python 3.11+
- Node.js 20+ and npm 10+
- Optional for containerized Postgres deployment: Docker & Docker Compose

## 1. Environment Configuration
Copy `.env.example` to `.env` in the repository root (a gitignored `.env` template is pre-created locally):
- The default provider is **Google Gemini 2.5 Flash** (`LLM_PROVIDER=gemini`, `LLM_MODEL=gemini-2.5-flash`).
- Paste your API key in `.env`:
  ```env
  GEMINI_API_KEY=your_gemini_api_key_here
  ```
- When `GEMINI_API_KEY` is blank and `ALLOW_LOCAL_FALLBACK=true`, the backend automatically falls back to `local_adapter` and marks fallback metadata transparently so local testing still runs without credentials.

## 2. Backend Setup (Local Windows / macOS / Linux)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1   # On bash: source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
cd ..
backend\.venv\Scripts\python.exe sample_app\db\init_sample_db.py
```

Start the FastAPI server:
```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```
On first boot, `lifespan` ensures schema creation and seeds the default organization (`CredResolve Operations`), 4 RBAC demo users, and 5 initial knowledge documents.

Seeded demo accounts (also quick-fillable on the Sign In page):
- Ops Analyst: `ops@credresolve.local` / `OpsDemo@2026`
- Product Manager: `pm@credresolve.local` / `PmDemo@2026`
- Senior Engineer: `eng@credresolve.local` / `EngDemo@2026`
- Platform Admin: `admin@credresolve.local` / `AdminDemo@2026`

## 3. Frontend Setup
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`. Vite proxies `/api/*` requests directly to `http://127.0.0.1:8000`.

## 4. Docker Compose Deployment (PostgreSQL + pgvector + Backend + Nginx Frontend)
Note: Docker is not installed on the local development machine used to build this repo, so `docker-compose.yml` was authored for container deployment without running a local daemon build here.
```bash
cp .env.example .env
docker compose up --build
```
- Frontend: `http://localhost:3000`
- Backend API: `http://localhost:8000/docs`

## 5. Cloud Deployment (Render Backend + Vercel Frontend)
- Render blueprint: [render.yaml](render.yaml)
- Vercel SPA & API config: [frontend/vercel.json](frontend/vercel.json) and `VITE_API_BASE_URL` in [frontend/src/lib/api.ts](frontend/src/lib/api.ts)
