# Setup, Troubleshooting & Deployment Guide

## 1. Local Windows PowerShell Setup (Lightweight Development)

### Prerequisites
- Windows 10/11 (PowerShell)
- Python `3.11.x`
- Node.js `v20+` / `v22+` and `npm`
- Git `2.40+`

### Backend Setup
```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `backend/.env` locally (never commit `.env`):
- `GITHUB_OWNER` / `GITHUB_REPO` (defaults to `nidhichougule` / `PipelineSage-demo`).
- `GITHUB_PERSONAL_ACCESS_TOKEN`: optional for public metadata, **required with `actions:read`** if downloading live GitHub job logs (`GET /api/v1/parser/jobs/{job_id}`).
- `DATABASE_URL`: PostgreSQL connection string when running against Postgres.

Start the FastAPI backend:
```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```
Verify: `http://127.0.0.1:8000/health` and `http://127.0.0.1:8000/docs`.

### Frontend Setup
```powershell
cd frontend
npm install
Copy-Item .env.example .env.local
npm run dev
```
Open: `http://127.0.0.1:5173/`.

---

## 2. Running Tests & Evaluation Locally
```powershell
# Backend tests (79 tests)
cd backend
.\.venv\Scripts\python.exe -m pytest -v

# Reproducible benchmark
.\.venv\Scripts\python.exe -m evaluation.run_evaluation

# Frontend tests & production build
cd ..\frontend
node --test src/services/api.test.js
npm run build
```

---

## 3. Docker Compose Setup (Linux / Docker Desktop)
Docker Compose (`compose.yaml`) runs `db` (`postgres:16-alpine`), `backend`, `frontend` (`nginx` on port `5173`), and optional `prometheus` (`--profile monitoring` on port `9090`), with RAM limits (`512m` / `512m` / `256m` / `256m`):

```powershell
# Start core stack
docker compose up -d --build

# Apply Alembic migrations against Postgres
docker compose exec backend alembic upgrade head

# Optional: include Prometheus monitoring
docker compose --profile monitoring up -d
```

> **Verification Status**: `compose.yaml`, Docker image builds, live PostgreSQL 16 Alembic migrations, restart persistence, and live Prometheus scraping are verified in GitHub Actions `ubuntu-latest` (`.github/workflows/docker-verify.yml`, run `#47405356032`). On Windows hosts without Docker Desktop installed locally, use the lightweight local setup in Section 1.

---

## 4. Kubernetes Deployment
See [k8s/README.md](file:///C:/Users/nidhi%20chougule/Documents/PipelineSage/k8s/README.md) for namespace creation, imperative `Secret` creation, `kind`/`minikube` cluster sizing (`8 GB RAM` host considerations), rollout/rollback commands, and cleanup. Live cluster execution remains pending local `kubectl`/`kind` installation.

---

## 5. Troubleshooting
- **HTTP 401/403 on job logs**: Expected when `GITHUB_PERSONAL_ACCESS_TOKEN` in `backend/.env` is empty or lacks `actions:read`. The UI shows an explicit unavailable notice and offers the **Stateless Raw Log Parser & Classifier** form.
- **HTTP 429 rate limit**: Unauthenticated GitHub API requests are limited to 60 requests/hour per IP. Configure a read-only token in `backend/.env` to raise the quota, or toggle **DEMO DATA PREVIEW** in the dashboard header.
- **PowerShell venv activation blocked**: Either run `.\.venv\Scripts\python.exe` directly (recommended) or `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` if allowed by your policy.
