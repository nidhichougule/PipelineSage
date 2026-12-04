# PipelineSage — Portfolio & Interview Preparation Guide

## 1. Short GitHub Repository Description
> Explainable CI/CD failure diagnosis, deterministic log classification, and temporal failure-correlation platform for GitHub Actions (`FastAPI`, `React`, `PostgreSQL`, `Prometheus`).

---

## 2. Resume Project Description

**PipelineSage — Explainable CI/CD Failure Diagnosis & Temporal Correlation Platform** *(Python 3.11, FastAPI, React, PostgreSQL, Alembic, Docker, Prometheus, GitHub Actions)*
- Built a full-stack diagnostic platform that retrieves GitHub Actions repository/run/job metadata via async `httpx`, extracts stack traces and normalized error signatures with `LogParser`, and classifies failures across 8 taxonomy categories plus `No Failure` with explicit heuristic scores and ambiguity flags.
- Designed a pure Python 5-signal **Temporal Failure-Correlation Engine** (`signature_similarity`, `temporal_proximity`, `candidate_changed_file_relevance`, `failure_recurrence`, explicit `test_flakiness`) that improved Top-1 diagnosis ranking from `0.5714` (log-only baseline) to `0.8571` and MRR from `0.7857` to `0.9286` on a frozen synthetic held-out benchmark (`n=10`, `0.0000` FPR).
- Implemented SQLAlchemy 2.0 ORM models, idempotent repository-scoped upserts, and Alembic migrations, verified against PostgreSQL 16 in Docker Compose CI (`ubuntu-latest`), alongside bounded-cardinality Prometheus telemetry (`/metrics`) and non-root Kubernetes manifests (`k8s/`).
- Hardened log ingestion against token leakage and SSRF using explicit `302` redirect hostname allowlisting, unauthenticated `5 MB` chunked streaming, and regex credential redaction.

---

## 3. 60–90 Second Interview Explanation

> "When a GitHub Actions workflow fails, developers usually spend minutes scrolling through noisy logs and manually checking recent commits to tell whether an error is a missing dependency, a test regression, a config bug, or an infrastructure hiccup.
>
> I built **PipelineSage** to turn CI metadata and logs into an explainable diagnosis. The backend is Python 3.11 with FastAPI. An async `GitHubService` fetches workflow runs and step conclusions, and when authorized, downloads raw job logs safely by intercepting the `302` redirect, validating the signed GitHub or S3 host, and streaming unauthenticated up to 5 MB.
>
> Next, a pure Python `LogParser` strips ANSI noise, redacts common credentials, and extracts stack frames and normalized signatures. A deterministic `FailureClassifier` scores 8 failure categories plus `No Failure`, flagging close runner-up scores as ambiguous instead of forcing a brittle label. Beyond single-log triage, I built `TemporalCorrelator`, a pure Python 5-signal correlation engine that ranks related historical runs using signature similarity, time decay with branch heuristics, candidate commit changed-file overlap, recurrence, and explicit per-test pass/fail observations—while separating target-commit file relevance and avoiding causal claims.
>
> To validate the design, I froze tuning and held-out synthetic datasets (`v1.0.0`) and built a reproducible evaluation runner. I also added PostgreSQL persistence via SQLAlchemy and Alembic, a React + Vite dashboard, bounded-cardinality Prometheus metrics, GitHub Actions CI, Docker Compose verification in CI, and Kubernetes manifests. On the synthetic held-out benchmark, temporal correlation raised Top-1 ranking from `57.1%` to `85.7%`, while keeping live log access limits and non-production benchmark scope explicitly documented."

---

## 4. Key Technical Decisions & Trade-offs

| Decision | Alternative Considered | Trade-off & Rationale |
|---|---|---|
| **Deterministic rules + heuristic scoring before ML/LLMs** | Fine-tuned classifier or LLM log summarizer | Rules execute in `< 0.1 ms` with zero external API cost, zero hallucinations, and inspectable rule evidence; trade-off is lower recall on unseen wording (e.g., generic `RuntimeError`). |
| **Pure Python analyzers decoupled from FastAPI/DB** | Embedding HTTP/ORM calls directly inside classifiers | Keeps `LogParser`, `FailureClassifier`, and `TemporalCorrelator` trivially unit-testable and reusable across CLI benchmarks and API routes. |
| **Separate target-commit vs. candidate-commit file relevance** | Blending all changed files into one score | Prevents target commit edits from inflating historical candidates that lack commit diff metadata. |
| **Require explicit `test_outcomes` for flakiness** | Inferring test passes from green workflow runs | Avoids false flakiness claims when a workflow succeeded without running or reporting that specific test. |
| **Explicit `302` redirect interception for job logs** | `follow_redirects=True` in `httpx` | Prevents forwarding `Authorization: Bearer` tokens to external S3/blob hosts and blocks untrusted redirect targets. |
| **Route-template labels in Prometheus `/metrics`** | Labelling metrics with `run_id`, `job_id`, or `owner/repo` | Eliminates unbounded metric cardinality and prevents accidental token/URL leakage in telemetry. |

---

## 5. Five Likely Technical Interview Questions & Answers

1. **Q: How do you prevent GitHub tokens from leaking when downloading job logs?**  
   **A:** `GitHubService.get_job_raw_logs` sends `follow_redirects=False`, expects `302`, validates that the `Location` header uses `https`, default port, no userinfo/fragments, and matches an allowlisted `*.actions.githubusercontent.com` / `*.githubusercontent.com` / `*.s3*.amazonaws.com` hostname, and then opens a separate unauthenticated `httpx` stream capped at `5 MB`. Additionally, `LogParser.redact_sensitive` masks `ghp_`, `github_pat_`, `Bearer`, `AKIA`, and secret key/value patterns before returning parsed output, and tokens never leave `backend/.env` or reach the React browser bundle.

2. **Q: Why report a heuristic confidence score and ambiguity flag instead of a probability?**  
   **A:** Weighted rule sums are not calibrated probabilities. Reporting `heuristic_score` explicitly as non-probabilistic—and flagging `is_ambiguous = True` whenever the top two categories are within `0.20`—prevents misleading users when evidence competes (such as an `AssertionError` inside an `Install dependencies` step).

3. **Q: How does `TemporalCorrelator` avoid data leakage, future leakage, and double-counting?**  
   **A:** `_prefilter_history` runs *before* recurrence, flakiness, or candidate scoring: it excludes the target `run.id`, removes any record with `created_at > target.created_at`, and deduplicates by `(run.id, job.id)` keeping the richest snapshot. In evaluation, tuning cases and frozen held-out cases are strictly disjoint (`test_evaluation_reproducibility.py` asserts zero ID overlap).

4. **Q: Why didn't your classifier or correlator achieve 100% on the frozen benchmark?**  
   **A:** I deliberately included hard edge cases in `frozen_classification_eval.v1.json` (`n=24`) and `frozen_temporal_eval.v1.json` (`n=10` held-out). Two classification cases (`RuntimeError` missing config phrases, and a `503` apt mirror error) fell back to `Unknown` (`22/24 = 0.9167` accuracy), and one temporal case (`eval_ho_hard_rebased_branch_limitation`) showed that branch-name heuristics alone cannot trace a squash-merged feature branch commit ahead of a closer unrelated `main` failure (`6/7 = 0.8571` Top-1). Documenting failure modes makes the evaluation credible.

5. **Q: How is PostgreSQL persistence tested and verified if Postgres isn't installed on your Windows laptop?**  
   **A:** Locally, `test_db_persistence.py` runs real Alembic `upgrade head` -> `downgrade base` -> `upgrade head` migrations and CRUD/idempotency/rollback tests against an isolated SQLite database, plus `alembic upgrade head --sql` validates PostgreSQL DDL generation. In CI (`.github/workflows/docker-verify.yml` on `ubuntu-latest`), Docker Compose boots `postgres:16-alpine`, runs `alembic upgrade head`, inserts a run, restarts `db`, and verifies row persistence.

---

## 6. Honest Limitations & Future Scope

- **Not a production deployment**: PipelineSage has been verified via local unit/integration tests, GitHub Actions CI, and Docker Compose CI runtime verification (`ubuntu-latest`)—not on a production cluster or live Kubernetes cluster (local `kubectl`/`kind` apply remains pending).
- **Synthetic/demo-inspired evaluation only**: The frozen `v1.0.0` datasets (`n=24` classification, `n=10` held-out temporal) contain zero live downloaded GitHub logs and cannot claim real-world production accuracy.
- **Live log download permission**: Downloading raw job logs from GitHub requires configuring a token with `actions:read` in `backend/.env`; without it, the UI falls back transparently to step metadata and stateless raw-log parsing.
- **Future scope**: Wire `TemporalCorrelator` to `PipelineRepository` and a GitHub commit-diff endpoint, verify `k8s/` manifests on a `kind`/`minikube` cluster, and evaluate on anonymized multi-repo real CI failure logs.
