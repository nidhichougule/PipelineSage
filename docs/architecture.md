# PipelineSage Architecture & Data Flow

## 1. High-Level System Overview

PipelineSage diagnoses GitHub Actions CI/CD failures by combining deterministic log parsing, rule-based failure classification, explainable temporal correlation, and developer observability.

```mermaid
flowchart TD
    GH["GitHub Actions (e.g. PipelineSage-demo)"] -->|REST API v3| GH_SVC["GitHubService (backend/app/services/github_service.py)"]
    GH_SVC -->|302 Redirect Validation + 5 MB Stream Cap| PARSER["LogParser (backend/app/analyzers/log_parser.py)"]
    PARSER -->|ParsedError + Redacted Context| CLASSIFIER["FailureClassifier (backend/app/analyzers/failure_classifier.py)"]
    CLASSIFIER -->|ClassificationResult + Heuristic Score| CORR["TemporalCorrelator (backend/app/analyzers/temporal_correlator.py)"]
    GH_SVC -->|Metadata Snapshots| API["FastAPI REST API (backend/app/main.py)"]
    PARSER --> API
    CLASSIFIER --> API
    API -->|SQLAlchemy 2.0 + Alembic| DB[("PostgreSQL 16 (backend/app/db/)")]
    API -->|/metrics (0.0.4)| PROM["Prometheus (prometheus.yml)"]
    API <-->|JSON over HTTP| UI["React + Vite Dashboard (frontend/src/)"]
```

---

## 2. Backend Module Boundaries

| Module | Responsibility | Current Wiring Status |
|---|---|---|
| `backend/app/services/github_service.py` | Async `httpx` GitHub REST client for repo, workflow runs, jobs/steps, and bounded raw log retrieval | Wired to `/api/v1/github/*`, `/parser/jobs/*`, `/classifier/jobs/*` |
| `backend/app/analyzers/log_parser.py` | Pure Python parser: ANSI/timestamp stripping, credential redaction, exception/stack-frame/test extraction, normalized signatures | Wired to `/api/v1/parser/*` and `/classifier/*` |
| `backend/app/analyzers/failure_classifier.py` | Deterministic 8-category + `No Failure` classifier with heuristic scores (`0.0–0.98`), ambiguity flags (`delta < 0.20`), and evidence | Wired to `/api/v1/classifier/*` |
| `backend/app/analyzers/temporal_correlator.py` | Pure Python 5-signal temporal correlation engine (`signature_similarity`, `temporal_proximity`, `candidate_changed_file_relevance`, `failure_recurrence`, `test_flakiness`) | Pure Python library + evaluated in tests/benchmarks (caller-supplied history; HTTP/DB wiring deferred beyond Phase 9) |
| `backend/app/models/db_models.py` & `backend/app/db/` | SQLAlchemy 2.0 ORM (`Repository`, `WorkflowRun`, `WorkflowJob`, `ParsedErrorRecord`, `ClassificationRecord`, `CorrelationRecord`), idempotent upserts, Alembic migrations | Verified on SQLite test DB + live PostgreSQL 16 in Docker CI (`#47405356032`) |
| `backend/app/core/metrics.py` & `routes/metrics.py` | Bounded-cardinality Prometheus counters & histograms exposed on `/metrics` with optional bearer-token protection | Wired to FastAPI middleware & routes; scrape verified in Docker CI (`#47405356032`) |

---

## 3. Diagnostic Flow (Live vs. Fallback)

```mermaid
sequenceDiagram
    participant U as Developer Browser
    participant UI as React Dashboard
    participant API as FastAPI Backend
    participant GH as GitHub REST API

    U->>UI: Select repository / workflow run
    UI->>API: GET /api/v1/github/runs/{run_id}/jobs
    API->>GH: GET /repos/{owner}/{repo}/actions/runs/{run_id}/jobs
    GH-->>API: Job & Step Conclusions
    API-->>UI: RunJobsResponse
    UI->>API: GET /api/v1/parser/jobs/{job_id}
    API->>GH: GET .../jobs/{job_id}/logs (no redirects)
    alt Token lacks actions:read (401/403)
        GH-->>API: 401 / 403
        API-->>UI: HTTP 401/403
        UI-->>U: Explicit "Live Job Logs Unavailable" banner + Stateless Raw Log form
    else Authorized 302 Redirect
        GH-->>API: 302 Location (validated HTTPS GitHub/S3 host)
        API->>GH: Unauthenticated stream (max 5 MB)
        API-->>UI: ParsedError -> POST /api/v1/classifier/classify -> ClassificationResult
    end
```

---

## 4. Security Architecture

1. **Zero Tokens in Browser**: The React frontend never reads, stores, or transmits `GITHUB_PERSONAL_ACCESS_TOKEN`.
2. **Signed Log Redirect Isolation**: `GitHubService.get_job_raw_logs` disables automatic redirects (`follow_redirects=False`), validates HTTPS scheme, default port, no userinfo/fragments, and strict hostname allowlists (`*.actions.githubusercontent.com`, `*.githubusercontent.com`, `*.s3*.amazonaws.com`), then streams the download **without** forwarding the `Authorization` header.
3. **Bounded Streaming & Redaction**: Log downloads cap at `5 MB` (`is_truncated=True` on overflow), and `LogParser.redact_sensitive` masks `ghp_`, `github_pat_`, `Bearer`, `AKIA`, and key/secret patterns.
4. **Bounded Telemetry Labels**: Prometheus metrics use FastAPI route templates (never raw URLs, IDs, repo names, or tokens).
