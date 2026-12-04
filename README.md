# PipelineSage — Intelligent CI/CD Failure Diagnosis

> An explainable CI/CD failure diagnosis, deterministic log classification, and temporal correlation platform for GitHub Actions workflows.

**Repositories**:
- Main application: [`nidhichougule/PipelineSage`](https://github.com/nidhichougule/PipelineSage)
- Controlled CI testbed (separate repository): [`nidhichougule/PipelineSage-demo`](https://github.com/nidhichougule/PipelineSage-demo)

---

## 1. Problem & Implemented Capabilities

When GitHub Actions builds fail, developers sift through noisy logs to find the first meaningful error, distinguish application bugs from environment/config/infrastructure issues, and correlate failures with recent repository history. **PipelineSage** turns CI/CD metadata and logs into transparent, evidence-backed diagnostics:

1. **Async GitHub REST Integration** (`backend/app/services/github_service.py`): Retrieves repository summaries, paginated workflow runs, job/step conclusions, and raw job logs (with explicit 302 redirect allowlist validation, unauthenticated signed-URL streaming, and a 5 MB download ceiling).
2. **Deterministic Log Parser** (`backend/app/analyzers/log_parser.py`): Strips ANSI/timestamps, redacts common credentials (`ghp_`, `github_pat_`, `Bearer`, `AKIA`, key/secret strings), and extracts exception types, stack frames, failed tests, file references, and normalized error signatures.
3. **Explainable Failure Classifier** (`backend/app/analyzers/failure_classifier.py`): Classifies parsed logs into 8 failure categories (`Dependency`, `Test`, `Syntax`, `Configuration`, `Timeout`, `Infrastructure`, `Permission`, `Unknown`) plus `No Failure`, reporting heuristic confidence scores, ambiguity flags (`delta < 0.20`), and matched rules.
4. **Temporal Failure-Correlation Engine** (`backend/app/analyzers/temporal_correlator.py`): Pure Python engine ranking caller-supplied historical runs across 5 explainable signals (signature similarity, temporal proximity with branch heuristic caveat, candidate commit changed-file relevance separated from target commit relevance, recurrence, and explicit test-level flakiness), while excluding target, duplicate, and future runs.
5. **PostgreSQL Persistence & Alembic Migrations** (`backend/app/models/db_models.py`, `backend/app/db/`, `backend/alembic/`): Idempotent repository-scoped upserts and versioned schema migrations.
6. **React + Vite Observability Dashboard** (`frontend/src/`): Live API integration for repository runs, job steps, parsed evidence, classification scores/ambiguity, explicit live-log-unavailable fallback, stateless raw-log triage, and labelled demo preview mode.
7. **Containerization, CI & Observability**: Multi-stage Dockerfiles (`backend/Dockerfile`, `frontend/Dockerfile`), `compose.yaml` (verified end-to-end in GitHub Actions `ubuntu-latest`), Prometheus `/metrics` with bounded-cardinality route-template labels (`prometheus.yml`), GitHub Actions CI (`.github/workflows/ci.yml`), and Kubernetes manifests (`k8s/`).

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

For detailed module boundaries and request sequences, see [docs/architecture.md](docs/architecture.md).

---

## 3. UI Screenshots

### Live Engineering Dashboard
![PipelineSage Live Dashboard](docs/images/dashboard_live.png)

### Failure Diagnosis & Stateless Parser View
![PipelineSage Diagnosis View](docs/images/diagnosis_live.png)

---

## 4. Technology Stack

| Layer | Technology | Purpose |
|---|---|---|
| **Backend API** | Python 3.11, FastAPI, Pydantic | Typed async REST API & validation |
| **Analysis Engines** | Pure Python (`LogParser`, `FailureClassifier`, `TemporalCorrelator`) | Deterministic parsing, classification & temporal ranking |
| **External Client** | `httpx` | Async GitHub REST API client & secure log streaming |
| **Persistence** | PostgreSQL 16, SQLAlchemy 2.0, Alembic | Relational storage, idempotent upserts & schema migrations |
| **Frontend UI** | React 18, Vite 5 | Developer observability dashboard |
| **Telemetry** | `prometheus-client`, Prometheus | Bounded-cardinality `/metrics` exposition |
| **Containers & K8s** | Docker, Docker Compose, Kubernetes YAML | Reproducible stack & local-cluster manifests |
| **Testing & CI** | `pytest`, `node --test`, GitHub Actions | Unit, persistence, API, evaluation & runtime CI checks |

---

## 5. Quickstart (Windows PowerShell & Docker Compose)

### Option A: Local Development (Lightweight — Windows PowerShell)
```powershell
# 1. Backend
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload

# 2. Frontend (separate terminal)
cd frontend
npm install
Copy-Item .env.example .env.local
npm run dev
```
Open `http://127.0.0.1:5173/` (UI) and `http://127.0.0.1:8000/docs` (Swagger API docs).

### Option B: Docker Compose (Verified on `ubuntu-latest` CI)
```powershell
docker compose --profile monitoring up -d --build
docker compose exec backend alembic upgrade head
```

Full setup & troubleshooting details: [docs/setup.md](docs/setup.md).

---

## 6. Documentation Index

- **Architecture & Security Design**: [docs/architecture.md](docs/architecture.md)
- **REST API Reference**: [docs/api.md](docs/api.md)
- **Setup & Troubleshooting**: [docs/setup.md](docs/setup.md)
- **Demo Walkthrough (5 GitHub Actions Scenarios)**: [docs/demo_walkthrough.md](docs/demo_walkthrough.md)
- **Evaluation Methodology & Results**: [docs/evaluation.md](docs/evaluation.md) and [backend/evaluation/BENCHMARK_REPORT.md](backend/evaluation/BENCHMARK_REPORT.md)
- **Kubernetes Deployment Guide**: [k8s/README.md](k8s/README.md)

---

## 7. Measured Evaluation Summary (Synthetic & Demo-Inspired Fixtures)

> **Honest Scope**: Frozen evaluation sets (`contains_real_github_logs: false`) measure deterministic behavior on small synthetic and demo-inspired datasets—**not** production accuracy.

- **Classification (`n=24` held-out synthetic cases)**: Accuracy `0.9167` (`22/24`), Macro-F1 `0.9185`, median latency `0.0216 ms` (parse) + `0.0360 ms` (classify); `2` documented failure cases where generic wording lacked taxonomy keywords.
- **Temporal Correlation (`n=10` held-out timelines: `7` positive, `3` negative)**:
  - Phase 6 Log-Only Baseline: Top-1 `0.5714`, Top-3 `1.0000`, MRR `0.7857`, FPR `0.0000`
  - `TemporalCorrelator` (5 signals): Top-1 `0.8571`, Top-3 `1.0000`, MRR `0.9286`, FPR `0.0000`, median correlation latency `0.1003 ms`; `1` documented limitation case on pre-squash-merge branch history.

Reproduce anytime from `backend/`:
```powershell
.\.venv\Scripts\python.exe -m evaluation.run_evaluation
```

---

## 8. Security Considerations & Future Improvements

### Security Controls Implemented
- **Secret Isolation**: Tokens (`GITHUB_PERSONAL_ACCESS_TOKEN`) and DB URLs reside only in local `backend/.env` (gitignored & dockerignored); zero tokens are shipped to the browser.
- **Redirect & SSRF Guard**: `GitHubService` intercepts `302` log redirects, enforces HTTPS/port/allowlisted GitHub or S3 hostnames, and drops the `Authorization` header before streaming logs.
- **Credential Redaction & Bounded Reads**: `LogParser` redacts token/key patterns before returning results; log downloads cap at `5 MB`.
- **Telemetry Safety**: Prometheus labels use FastAPI route templates and fixed enums; `/metrics` supports optional `METRICS_BEARER_TOKEN`.

### Known Limitations & Future Improvements
1. **Live Log Retrieval**: Obtaining live job logs from GitHub requires configuring a token with `actions:read` in `backend/.env`.
2. **HTTP/DB Wiring for `TemporalCorrelator`**: Expose `TemporalCorrelator` through persisted `PipelineRepository` history and add GitHub commit-diff fetching (`GET /commits/{sha}`) so the UI renders multi-run correlation candidates directly.
3. **Local Kubernetes Verification**: Deploy and verify `k8s/` manifests on a `kind`/`minikube` cluster once cluster tooling is installed.
4. **Real-World Corpus Evaluation**: Expand evaluation beyond synthetic/demo-inspired logs with anonymized real CI failure logs across multiple languages and runners.

---

## 9. Reproducing GitHub Actions CI Locally
```powershell
# Backend CI checks
cd backend
.\.venv\Scripts\python.exe -m compileall -q app evaluation tests
.\.venv\Scripts\alembic.exe upgrade head --sql | Out-Null
.\.venv\Scripts\python.exe -m pytest -v

# Frontend CI checks
cd ..\frontend
node --test src/services/api.test.js
npm run build
```

---

## 10. Resume & Interview Project Summary

**Resume Bullets**:
- Built **PipelineSage**, a full-stack CI/CD failure diagnosis platform (`Python 3.11`, `FastAPI`, `React`, `PostgreSQL`, `Alembic`, `Prometheus`) that ingests GitHub Actions metadata, parses tracebacks, classifies failure categories, and correlates failures across historical runs.
- Designed an explainable 5-signal **Temporal Failure-Correlation Engine** (`signature_similarity`, `temporal_proximity`, `candidate_changed_file_relevance`, `failure_recurrence`, explicit `test_flakiness`) that improved Top-1 diagnosis ranking from `0.5714` (log-only baseline) to `0.8571` and MRR from `0.7857` to `0.9286` on a frozen synthetic held-out benchmark (`n=10`, `0.0000` FPR).
- Hardened GitHub log ingestion against token leakage and SSRF via explicit `302` redirect hostname allowlisting, unauthenticated `5 MB` streaming, credential redaction, and bounded-cardinality Prometheus telemetry.
- Automated testing and runtime verification with GitHub Actions CI (`pytest`, `node --test`, `vite build`) plus live Docker Compose verification against PostgreSQL 16 and Prometheus.

**Key Interview Talking Points**:
- *Why deterministic rules + temporal correlation before LLMs?* Explainability, sub-millisecond latency (`< 0.2 ms`), zero hallucinated root causes, and explicit missing-evidence indicators (`heuristic_score` vs calibrated probability; correlation $\neq$ causation).
- *How did you prevent data leakage & evaluation bias?* Strictly separated tuning fixtures from frozen held-out datasets (`v1.0.0`), tagged synthetic vs real provenance, and reported failure/limitation cases transparently alongside successes.
- *How did you secure signed GitHub log downloads?* Never follow redirects blindly with `Authorization` headers; intercept `302`, validate HTTPS + allowlisted GitHub/S3 host boundaries, stream unauthenticated up to `5 MB`, and redact secret patterns in parsed output.
