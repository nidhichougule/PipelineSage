# PipelineSage — Project Plan & Engineering Roadmap

---

## 1. Environment Inspection & Hardware Profile

An initial environment audit was conducted on the development machine.

| Check | Specification / Result | Status | Notes |
|---|---|---|---|
| **Operating System** | Windows 10/11 Home/Pro (PowerShell 5.1/7+) | Verified | Use Windows PowerShell commands exclusively |
| **CPU & Architecture** | Intel Core i5-1235U (10 Cores: 2P + 8E) | Verified | Efficient multi-threading, moderate single-core burst |
| **Memory (RAM)** | 8.00 GB Physical RAM | Constraint | Must run lean services; avoid simultaneous memory hogs |
| **Primary Storage (C:)** | 117.75 GB Available Free Space | Verified | Sufficient for Python venv, node_modules, and Postgres |
| **Secondary Storage (D:)** | 185.17 GB Available Free Space | Verified | Available for backups, container images, or datasets |
| **Python** | Python 3.11.9 (64-bit) | Verified | Fully compatible with FastAPI, SQLAlchemy 2.0, pandas |
| **Node.js** | v22.15.0 | Verified | Compatible with Vite 5/6, React 18/19 |
| **npm** | 10.9.2 | Verified | Stable package manager |
| **Git** | git version 2.49.0.windows.1 | Verified | Modern Git client |
| **Docker Engine / CLI** | Not found in PATH / Inactive | Deferred | Expected for Phase 0; deferred to Phase 11 |

### RAM & Resource Management Strategy
With 8 GB RAM on the host machine:
1. **Phased execution**: Develop backend (FastAPI) and frontend (Vite) locally with lightweight virtual environments (`.venv` and `node_modules`) before introducing containers.
2. **PostgreSQL**: Run local SQLite during early logic verification (Phase 1-7) or lightweight local PostgreSQL service without excessive connection pool sizes.
3. **Docker Compose (Phase 11)**: Limit memory allocation per container in `docker-compose.yml` (`mem_limit: 512m` for backend, `256m` for frontend, `512m` for PostgreSQL).
4. **Kubernetes (Phase 14)**: Use single-node `kind` or `k3s`/`Minikube` with a strict memory limit (`--memory=2048m`), keeping cluster operations strictly isolated to Phase 14 testing.

---

## 2. Research Focus & Architectural Concept

### The Problem
Traditional CI/CD log triage relies either on:
1. **Naive regex / keyword matching**: Misses semantic context, fails when error formats change, cannot explain root causes across commits.
2. **Generic LLM summarization**: Prone to hallucinating solutions, costly, and lacks access to the temporal history of the code repository (e.g., "did this test pass 2 commits ago before file X was changed?").

### PipelineSage Temporal Correlation Solution
PipelineSage constructs a multi-signal diagnostic graph for any failing run:
- **Signal 1: Log Error Signature ($S_{log}$)**: Normalized exception class, message, stack trace top-frame, failing step.
- **Signal 2: Temporal Proximity ($S_{time}$)**: Time delta between the last successful workflow run and the failing commit.
- **Signal 3: File-Stage Semantic Overlap ($S_{diff}$)**: Jaccard & heuristic similarity between modified file paths in the commit diff and the failing step dependencies (e.g., changes to `requirements.txt` preceding a `ModuleNotFoundError` during setup).
- **Signal 4: Historical Recurrence ($S_{hist}$)**: Prior runs sharing similar error signatures and their confirmed remedies.
- **Signal 5: Test Flakiness Index ($S_{test}$)**: Transition frequency (pass $\rightarrow$ fail $\rightarrow$ pass without code changes) of individual test cases.

The output is a ranked set of **Suspected Root Causes** accompanied by concrete historical evidence.

---

## 3. Phase-by-Phase Roadmap

### Phase 0: Project Planning & Environment Inspection *(Current Phase)*
- [x] Inspect OS, Python, Node, npm, Git, disk, and RAM.
- [x] Establish repository structure and `.gitignore`.
- [x] Author comprehensive `README.md` and `PROJECT_PLAN.md`.
- [ ] User review and sign-off.

### Phase 1: Backend Foundation (FastAPI) [Completed]
- [x] Set up modular FastAPI backend (app/main.py, core/config.py, models/schemas.py, routes/).
- [x] Implement GET / and GET /health endpoints with structured exception handlers.
- [x] Create backend/.venv virtual environment and verify all pytest tests pass.

### Phase 2: Frontend Foundation (React + Vite) [Completed]
- [x] Scaffold responsive React 18 + Vite developer dashboard in pure JavaScript.
- [x] Implement dark-mode DevOps observability UI with Sidebar, Header, and StatCard components.
- [x] Implement Dashboard, WorkflowRuns, Diagnosis, and Settings pages with clearly labeled mock data.
- [x] Verify production build (vite build) and local development server.

### Phase 3: GitHub Actions Demo Repository [Completed]
- [x] Create standalone testbed repository (`PipelineSage-demo`) with Python 3.11 calculator application.
- [x] Implement five controlled scenarios: Success, Dependency, Assertion, Syntax, Configuration.
- [x] Publish to GitHub and verify genuine execution outcomes across scenario branches.

### Phase 4: GitHub API Integration Service [Completed]
- [x] Build asynchronous GitHub REST client using httpx with rate-limit and pagination handling.
- [x] Add secure configuration in core/config.py and .env.example (no hardcoded tokens).
- [x] Implement endpoints for repository summary, workflow runs list, single run details, and job step tracking.
- [x] Verify live integration against PipelineSage-demo (5 real workflow runs ingested).

### Phase 5: Intelligent Log Parser & Error Extraction [Completed]
- [x] Implement pure Python LogParser extracting dynamic exceptions, parameterized tests, and stack frames.
- [x] Implement get_job_raw_logs with explicit 302 redirect interception and strict boundary hostname validation.
- [x] Enforce 5 MB chunked streaming ceiling with is_truncated flagging and safe UTF-8 decoding.
- [x] Implement stateless POST /api/v1/parser/parse and orchestrated GET /api/v1/parser/jobs/{job_id}.
- [x] Add comprehensive security test suite verifying rejection of domain bypasses, ports, and credentials.

### Phase 6: Failure Classifier (Rule-Based Baseline) [Completed]
- [x] Pure Python deterministic FailureClassifier with 8 failure categories + No Failure outcome.
- [x] Multi-signal scoring engine combining exception types, step names, file references, context keywords, and job conclusions.
- [x] Transparent heuristic confidence scores (0.0–1.0) with conservative ambiguity handling (delta < 0.20).
- [x] Curated synthetic benchmark dataset in backend/tests/fixtures/eval_dataset.json (17 clearly labelled synthetic scenarios; not production accuracy).
- [x] Stateless POST /api/v1/classifier/classify and orchestrated GET /api/v1/classifier/jobs/{job_id}.
- [x] Known limitation: live GitHub Actions job-log retrieval remains unverified locally until a GitHub token with `Actions: read` permission is configured in `backend/.env`.

### Phase 7: Temporal Failure-Correlation Engine [Completed]
- [x] Pure Python deterministic `TemporalCorrelator` in `backend/app/analyzers/temporal_correlator.py` (independent of FastAPI, databases, HTTP, and ML libraries).
- [x] Five explainable heuristic signals with explicit `available`/`missing_reason` and `signal_coverage`: `signature_similarity`, `temporal_proximity`, `candidate_changed_file_relevance`, `failure_recurrence`, and `test_flakiness`.
- [x] Distinct target commit file relevance (`TargetCommitRelevance`) separated from candidate commit changed-file relevance.
- [x] Pre-filtering safeguards excluding target run, duplicate `(run_id, job_id)` events, and future runs before scoring, recurrence, or flakiness.
- [x] Strict explicit test-level observation policy for flakiness (`test_outcomes`) and heuristic-only branch similarity caveat.
- [x] Unit, safeguard, ablation, and held-out synthetic/demo-inspired evaluation tests (`backend/tests/test_temporal_correlator.py`, `backend/tests/fixtures/temporal_eval_dataset.json`): on 8 held-out synthetic cases (6 positive, 2 negative), log-only baseline achieved Top-1 `0.50`, Top-3 `1.00`, MRR `0.75`, FPR `0.00`, while `TemporalCorrelator` achieved Top-1 `1.00`, Top-3 `1.00`, MRR `1.00`, FPR `0.00`, median latency `0.14 ms` (synthetic fixture metrics only; not real-world production accuracy).
- [x] Known limitations: historical run snapshots, commit changed files, and test-level outcomes must be caller-supplied (no persistent DB storage or commit-diff API integration in Phase 7); live GitHub log retrieval remains unverified locally without an `actions:read` token.

### Phase 8: PostgreSQL Database & Alembic Migrations [Completed]
- [x] Configured `DATABASE_URL` and `SQLALCHEMY_ECHO` via environment settings in `backend/app/core/config.py` and `backend/.env.example` (no hardcoded credentials).
- [x] Implemented SQLAlchemy 2.0 ORM models in `backend/app/models/db_models.py` (`Repository`, `WorkflowRun`, `WorkflowJob`, `ParsedErrorRecord`, `ClassificationRecord`, `CorrelationRecord`) with uniqueness constraints and cascade deletes.
- [x] Implemented session/engine management (`backend/app/db/session.py`) and idempotent `PipelineRepository` upserts + repository-scoped paginated queries (`backend/app/db/repository.py`).
- [x] Configured Alembic (`backend/alembic.ini`, `backend/alembic/env.py`, `0001_initial_schema.py`) and verified PostgreSQL DDL generation (`alembic upgrade head --sql`), clean `upgrade`/`downgrade`/`upgrade` on an empty SQLite test DB, duplicate-ingestion idempotency, and transaction rollback (`backend/tests/test_db_persistence.py`, 4 passed; 69 total backend tests passed).
- [x] Known limitation: live PostgreSQL execution was later verified via Docker Compose on GitHub Actions `ubuntu-latest` (run `#47405356032`), while local Windows PostgreSQL remains uninstalled.

### Phase 9: End-to-End Frontend & Backend Integration [Completed]
- [x] Added configurable API client (`frontend/src/services/api.js`) and `frontend/.env.example` (`VITE_API_BASE_URL`, never shipping tokens to the browser).
- [x] Wired `Dashboard`, `WorkflowRuns`, `Diagnosis`, `Header`, and `Settings` to FastAPI endpoints (`/health`, `/api/v1/github/repo`, `/api/v1/github/runs`, `/api/v1/github/runs/{run_id}`, `/api/v1/github/runs/{run_id}/jobs`, `/api/v1/parser/jobs/{job_id}`, `/api/v1/parser/parse`, `/api/v1/classifier/classify`).
- [x] Added explicit loading, empty, 401/403, 404, 410/429, and server/network error states (`StatusNotice`), explicit live-log-unavailable banner with stateless raw-log fallback, clear display of category, heuristic score, ambiguity, and parsed error evidence, plus retained `DEMO DATA PREVIEW` mode for offline sample views.
- [x] Verified `node --test src/services/api.test.js` (5 passed), `npm run build` (`vite build`), and backend `pytest -q` (69 passed).
- [x] Outstanding items: live PostgreSQL persistence wiring/verification remains pending until PostgreSQL or Docker is installed, and live GitHub Actions job-log retrieval remains unverified locally without an `actions:read` token in `backend/.env`.

### Phase 10: Testing, Evaluation & Empirical Benchmarking [Completed]
- [x] Froze versioned `v1.0.0` synthetic & demo-inspired datasets (`backend/evaluation/frozen_classification_eval.v1.json`, `n=24`; `backend/evaluation/frozen_temporal_eval.v1.json`, `4 tuning` / `10 held_out`) with provenance README (`backend/evaluation/README.md`) and zero real downloaded GitHub logs (`contains_real_github_logs: false`).
- [x] Implemented reproducible evaluation runner (`backend/evaluation/run_evaluation.py`) generating `BENCHMARK_REPORT.md`, `benchmark_results.json`, and `benchmark_chart.svg` dynamically from predictions.
- [x] Measured classification on frozen synthetic held-out cases (`Accuracy=0.9167`, `Macro-F1=0.9185`, `2` documented failure cases) and held-out temporal correlation (`Log-Only Baseline`: `Top-1=0.5714`, `MRR=0.7857`, `FPR=0.0000` vs `TemporalCorrelator`: `Top-1=0.8571`, `MRR=0.9286`, `FPR=0.0000`, `1` documented squash-merge/cross-branch limitation case).
- [x] Added reproducibility and anti-leakage tests (`backend/tests/test_evaluation_reproducibility.py`).
- [x] Known limitations: tiny synthetic/demo-inspired held-out benchmark is not production accuracy; live GitHub Actions log retrieval (`actions:read` token) and live PostgreSQL verification remain pending.

### Phase 11: Containerization with Docker & Docker Compose [Completed & Runtime Verified in CI]
- [x] Added root, backend, and frontend `.dockerignore` files excluding `.env`, `.venv`, `__pycache__`, `node_modules`, and `dist`.
- [x] Authored lean `backend/Dockerfile` (`python:3.11-slim`, non-root `appuser`, `HEALTHCHECK`) and multi-stage `frontend/Dockerfile` (`node:22-alpine` builder + `nginxinc/nginx-unprivileged:1.27-alpine` with `frontend/nginx.conf`).
- [x] Authored `compose.yaml` with `db` (`postgres:16-alpine` + named `postgres_data` volume), `backend`, and `frontend`, health checks, and RAM limits suited to an 8 GB host (`512m` / `512m` / `256m`).
- [x] Added static container configuration & security tests (`backend/tests/test_container_config.py`).
- [x] Verified real Docker image builds, Compose startup, live PostgreSQL 16 Alembic migrations, restart persistence, `/health`, `/metrics`, and frontend serving via `.github/workflows/docker-verify.yml` on `ubuntu-latest` (run `#47405356032`, `success`); local Docker Desktop on Windows remains uninstalled.

### Phase 12: GitHub Actions CI for PipelineSage [Completed]
- [x] Created `.github/workflows/ci.yml` with least-privilege `permissions: contents: read` and zero repository secrets required.
- [x] Added three focused CI jobs: `backend-tests` (compile check, Alembic offline PostgreSQL DDL check, full `pytest -v`), `frontend-build-and-test` (`npm ci`, `node --test`, `npm run build`, bundle secret scan), and `security-and-static-checks` (tracked-file hygiene, non-test secret pattern scan, YAML validation), with `$GITHUB_STEP_SUMMARY` reporting.
- [x] Intentionally omitted mandatory Docker image builds until Dockerfiles are verified locally or via an environment with Docker available; documented local CI reproduction in `README.md`.
- [x] Added CI workflow validation test (`backend/tests/test_ci_workflow.py`).

### Phase 13: Prometheus Telemetry & Monitoring [Completed & Scrape Verified in CI]
- [x] Added `prometheus-client` metrics registry (`backend/app/core/metrics.py`) exposing bounded-cardinality metrics: `pipelinesage_http_requests_total`, `pipelinesage_http_request_duration_seconds`, `pipelinesage_http_errors_total`, `pipelinesage_github_api_calls_total`, `pipelinesage_analysis_duration_seconds`, and `pipelinesage_classifications_total`.
- [x] Instrumented FastAPI HTTP middleware (`backend/app/main.py` using route templates, never raw URLs/IDs/tokens), GitHub routes, parser routes, and classifier routes, and added `/metrics` endpoint (`backend/app/routes/metrics.py`) with optional `METRICS_BEARER_TOKEN` protection and `METRICS_ENABLED` flag.
- [x] Added minimal `prometheus.yml` scrape config and optional profiled `prometheus` service in `compose.yaml` (`profiles: ["monitoring"]`, `mem_limit: 256m`).
- [x] Verified `/metrics` exposition, bounded label cardinality, bearer-token scope, and `prometheus.yml` syntax via `backend/tests/test_metrics.py`, and verified live Prometheus scraping in `.github/workflows/docker-verify.yml` (run `#47405356032`, `success`).

### Phase 14: Kubernetes Deployment (Kind / Minikube) [Manifests & Static Validation Complete; Local Cluster Apply Pending]
- [x] Created `k8s/namespace.yaml`, `k8s/configmap.yaml`, `k8s/secret.example.yaml` (template only; no real secrets in Git), `k8s/postgres-pvc.yaml`, `k8s/postgres-deployment.yaml`, `k8s/postgres-service.yaml`, `k8s/backend-deployment.yaml`, `k8s/backend-service.yaml`, `k8s/frontend-deployment.yaml`, `k8s/frontend-service.yaml`, and `k8s/README.md`.
- [x] Configured non-root pod/container `securityContext` on backend/frontend, readiness and liveness probes, and laptop-friendly resource requests/limits suitable for an 8 GB RAM host.
- [x] Added manifest structure, probe, resource, and secret-hygiene validation tests (`backend/tests/test_k8s_manifests.py`).
- [ ] Outstanding verification: `kubectl`, `kind`, and `minikube` are not installed on this Windows host, so live cluster deployment, rollout/rollback, and pod readiness checks remain pending.

### Phase 15: Final Documentation & Portfolio Presentation [Completed]
- [x] Updated `README.md` with overview, Mermaid architecture diagram, live UI screenshots (`docs/images/dashboard_live.png`, `docs/images/diagnosis_live.png`), Windows & Docker Compose setup, API/demo/evaluation summaries, Prometheus & Kubernetes instructions, and limitations.
- [x] Authored `docs/PORTFOLIO.md` (resume bullets, GitHub summary, 60–90s interview pitch, technical trade-offs, 5 interview Q&As, and honest limitations) plus `docs/architecture.md`, `docs/api.md`, `docs/evaluation.md`, `docs/setup.md`, and `docs/demo_walkthrough.md`.
- [x] Verified every claimed feature, endpoint, metric, internal link, and verification status matches the actual repository and CI/runtime outputs.

---

## 4. Immediate Next Step

All 16 roadmap phases (Phases 0–15) are implemented and documented. Outstanding host-dependent checks (local Docker Desktop / `kubectl` / `kind` cluster apply and configuring a local `actions:read` GitHub token in `backend/.env`) are explicitly documented in `docs/setup.md` and `k8s/README.md`.
