# PipelineSage — Intelligent CI/CD Failure Diagnosis

> An explainable CI/CD failure diagnosis, deterministic log classification, and temporal correlation platform for GitHub Actions workflows.

**Repositories**:
- Main application: [`nidhichougule/PipelineSage`](https://github.com/nidhichougule/PipelineSage)
- Controlled CI testbed (separate repository): [`nidhichougule/PipelineSage-demo`](https://github.com/nidhichougule/PipelineSage-demo)

---

## 1. Overview & Problem Statement

When GitHub Actions builds fail, developers manually sift through long, noisy logs to locate the first meaningful error, separate application bugs from environment or infrastructure issues, and guess which recent change introduced the regression. **PipelineSage** turns workflow metadata and logs into transparent, evidence-backed diagnostics—reporting heuristic scores, ambiguity flags, and missing-evidence indicators rather than unverified guesses.

### Key Capabilities
1. **GitHub Actions Integration** (`backend/app/services/github_service.py`): Async `httpx` client fetching repository metadata, paginated runs, job/step conclusions, and raw job logs (with `302` redirect hostname validation and a `5 MB` streaming cap).
2. **Deterministic Log Parser** (`backend/app/analyzers/log_parser.py`): Strips ANSI/timestamps, redacts common credentials, and extracts exceptions, stack frames, failed tests, file references, and normalized signatures.
3. **Explainable Failure Classifier** (`backend/app/analyzers/failure_classifier.py`): Classifies failures across 8 categories (`Dependency`, `Test`, `Syntax`, `Configuration`, `Timeout`, `Infrastructure`, `Permission`, `Unknown`) plus `No Failure`, flagging ambiguous cases (`delta < 0.20`).
4. **Temporal Failure-Correlation Engine** (`backend/app/analyzers/temporal_correlator.py`): Pure Python 5-signal correlation engine ranking caller-supplied historical runs without claiming causation (see [docs/architecture.md](docs/architecture.md)).
5. **PostgreSQL Persistence** (`backend/app/models/db_models.py`, `backend/app/db/`, `backend/alembic/`): SQLAlchemy 2.0 ORM, idempotent repository-scoped upserts, and Alembic migrations.
6. **React + Vite Dashboard** (`frontend/src/`): Live API views for runs, jobs/steps, parsed evidence, classification scores, explicit `Live Job Logs Unavailable` state, stateless raw-log triage, and labelled Demo Preview mode.
7. **Telemetry, CI & Deployment Configs**: Bounded-cardinality Prometheus `/metrics`, GitHub Actions CI (`.github/workflows/ci.yml`), Docker Compose (`compose.yaml`, verified on `ubuntu-latest`), and Kubernetes manifests (`k8s/`).

---

## 2. System Architecture

```mermaid
flowchart TD
    GH["GitHub Actions (PipelineSage-demo / Connected Repos)"] -->|REST API v3| GH_SVC["GitHubService (httpx)"]
    GH_SVC -->|302 Redirect Validation + 5 MB Cap| PARSER["LogParser (Redaction + Signatures)"]
    PARSER -->|ParsedError| CLASSIFIER["FailureClassifier (8 Categories + Ambiguity)"]
    CLASSIFIER -->|ClassificationResult| CORR["TemporalCorrelator (5 Heuristic Signals)"]
    GH_SVC --> API["FastAPI REST API"]
    PARSER --> API
    CLASSIFIER --> API
    API -->|SQLAlchemy 2.0 + Alembic| DB[("PostgreSQL 16")]
    API -->|/metrics| PROM["Prometheus"]
    API <-->|REST JSON| UI["React + Vite Dashboard"]
```

Detailed module boundaries, temporal signal definitions, and verified-vs-pending status: [docs/architecture.md](docs/architecture.md).

---

## 3. UI Screenshots

### Live Engineering Dashboard (`LIVE API MODE`)
![PipelineSage Live Dashboard](docs/images/dashboard_live.png)

### Failure Diagnosis & Stateless Parser View
![PipelineSage Diagnosis View](docs/images/diagnosis_live.png)

---

## 4. Technology Stack

| Layer | Technology | Purpose |
|---|---|---|
| **Backend API** | Python 3.11, FastAPI, Pydantic | Typed async REST API & validation |
| **Analysis Engines** | Pure Python (`LogParser`, `FailureClassifier`, `TemporalCorrelator`) | Deterministic parsing, classification & temporal ranking |
| **External Client** | `httpx` | Async GitHub REST client & secure log streaming |
| **Persistence** | PostgreSQL 16, SQLAlchemy 2.0, Alembic | Relational storage, idempotent upserts & migrations |
| **Frontend UI** | React 18, Vite 5 | Developer observability dashboard |
| **Telemetry** | `prometheus-client`, Prometheus | Bounded-cardinality `/metrics` exposition |
| **Containers & K8s** | Docker, Docker Compose, Kubernetes YAML | Reproducible stack & local-cluster manifests |
| **Testing & CI** | `pytest`, `node --test`, GitHub Actions | Unit, persistence, API, evaluation & runtime CI checks |

---

## 5. Local Setup (Windows PowerShell & Docker Compose)

### Option A: Windows PowerShell (Lightweight Local Development)
```powershell
# 1. Backend (Terminal 1)
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload

# 2. Frontend (Terminal 2)
cd frontend
npm install
Copy-Item .env.example .env.local
npm run dev
```
Open `http://127.0.0.1:5173/` (Dashboard) and `http://127.0.0.1:8000/docs` (Swagger UI).

### Option B: Docker Compose (Verified in GitHub Actions `ubuntu-latest`)
```powershell
docker compose up -d --build
docker compose exec backend alembic upgrade head
```

### Environment Variables & GitHub Token Setup
- Copy `backend/.env.example` to `backend/.env` and `frontend/.env.example` to `frontend/.env.local`. Never commit `.env` files.
- `GITHUB_OWNER` / `GITHUB_REPO`: Target repository (defaults to `nidhichougule` / `PipelineSage-demo`).
- `GITHUB_PERSONAL_ACCESS_TOKEN`: Optional for public repository/run/job metadata; **required with read-only `actions:read` permission** to download raw job logs via `/api/v1/parser/jobs/{job_id}`. Never ship tokens to the frontend.
- `DATABASE_URL`: PostgreSQL connection string (`postgresql+psycopg2://...`).

Full troubleshooting and setup notes: [docs/setup.md](docs/setup.md).

---

## 6. API Endpoint Overview

| Method & Path | Purpose |
|---|---|
| `GET /`, `GET /health` | Service metadata & health check |
| `GET /metrics` | Bounded-cardinality Prometheus metrics (`METRICS_BEARER_TOKEN` optional) |
| `GET /api/v1/github/repo`, `/runs`, `/runs/{run_id}`, `/runs/{run_id}/jobs` | GitHub repository, paginated workflow runs, and job/step metadata |
| `POST /api/v1/parser/parse`, `GET /api/v1/parser/jobs/{job_id}` | Stateless raw-log parsing or GitHub job-log parsing |
| `POST /api/v1/classifier/classify`, `GET /api/v1/classifier/jobs/{job_id}` | Deterministic 8-category failure classification with heuristic score & ambiguity |

Full request/response payloads and PowerShell examples: [docs/api.md](docs/api.md).

---

## 7. GitHub Actions Demo Scenarios

Five reproducible scenarios run in [`nidhichougule/PipelineSage-demo`](https://github.com/nidhichougule/PipelineSage-demo):
- **Success** (`#43477668069`), **Dependency** (`#43486861294`), **Assertion** (`#43487102443`), **Syntax** (`#43487107216`), and **Configuration** (`#43487114592`).

Step-by-step walkthrough and PowerShell reproduction commands: [docs/demo_walkthrough.md](docs/demo_walkthrough.md).

---

## 8. Evaluation Methodology & Benchmark Results

> **Scope Note**: Frozen `v1.0.0` datasets (`contains_real_github_logs: false`) measure deterministic behavior on small synthetic and demo-inspired held-out fixtures—**not** production accuracy. Tuning and held-out splits are strictly disjoint.

- **Classification (`n=24` held-out synthetic cases)**: Accuracy `0.9167` (`22/24`), Macro-F1 `0.9185`, median latency `0.0216 ms` (parse) + `0.0360 ms` (classify), with `2` documented failure cases.
- **Temporal Correlation (`n=10` held-out timelines: `7` positive, `3` negative)**:
  - Phase 6 Log-Only Baseline: Top-1 `0.5714`, Top-3 `1.0000`, MRR `0.7857`, FPR `0.0000`
  - `TemporalCorrelator` (5 signals): Top-1 `0.8571`, Top-3 `1.0000`, MRR `0.9286`, FPR `0.0000`, median latency `0.1003 ms`, with `1` documented pre-squash-merge limitation case.

Reproduce from `backend/`:
```powershell
.\.venv\Scripts\python.exe -m evaluation.run_evaluation
```
Full methodology, confusion matrix, and failure analysis: [docs/evaluation.md](docs/evaluation.md) and [backend/evaluation/BENCHMARK_REPORT.md](backend/evaluation/BENCHMARK_REPORT.md).

---

## 9. Prometheus Monitoring & Kubernetes Deployment

- **Prometheus**: `prometheus.yml` scrapes `backend:8000/metrics` every `15s`. Launch locally with Compose using `docker compose --profile monitoring up -d` (`http://127.0.0.1:9090`). Live scraping is verified in GitHub Actions `.github/workflows/docker-verify.yml` (run `#47405356032`).
- **Kubernetes**: Manifests in `k8s/` (`Namespace`, `ConfigMap`, `secret.example.yaml` template, `PVC`, `Deployments` with non-root `securityContext` and readiness/liveness probes, and `Services`). Follow [k8s/README.md](k8s/README.md) to deploy to a local `kind` or `minikube` cluster (live cluster apply remains pending local cluster tooling).

---

## 10. Known Limitations & Future Improvements

- **Live Job-Log Downloads**: Requires a GitHub token with `actions:read` in `backend/.env` (when absent, the UI displays an explicit `Live Job Logs Unavailable` banner and stateless raw-log fallback).
- **Temporal Correlation Wiring**: `TemporalCorrelator` is verified as a pure Python engine and in benchmarks, and is not yet wired to REST routes, `PipelineRepository`, or GitHub commit-diff fetching.
- **Local Infrastructure Pending**: Live Kubernetes cluster apply (`kubectl`/`kind`) has not been executed locally.
- **Future Work**: Wire `TemporalCorrelator` to persisted runs and GitHub commit diffs, run `k8s/` manifests on a live `kind` cluster, and expand evaluation to anonymized real-world CI logs.

---

## 11. Documentation & Portfolio Links

- **Portfolio & Interview Prep** (resume summary, 60–90s pitch, trade-offs, interview Q&A): [docs/PORTFOLIO.md](docs/PORTFOLIO.md)
- **Architecture & Temporal Signals**: [docs/architecture.md](docs/architecture.md)
- **API Reference**: [docs/api.md](docs/api.md)
- **Setup & Troubleshooting**: [docs/setup.md](docs/setup.md)
- **Demo Walkthrough**: [docs/demo_walkthrough.md](docs/demo_walkthrough.md)
- **Evaluation Report**: [docs/evaluation.md](docs/evaluation.md)
- **Roadmap**: [PROJECT_PLAN.md](PROJECT_PLAN.md)
