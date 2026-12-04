# PipelineSage Evaluation Datasets & Benchmark Methodology

## 1. Purpose & Honest Scope
This directory contains frozen, versioned evaluation datasets (`v1.0.0`) and reproducible evaluation scripts used to measure:
1. **Log Parsing & Failure Classification** (`LogParser` + `FailureClassifier`) — per-category Precision, Recall, F1, confusion matrix, and latency.
2. **Temporal Failure Correlation** (`Phase 6 Log-Only Baseline` vs `TemporalCorrelator`) — Top-1, Top-3, Mean Reciprocal Rank (MRR), False-Positive Rate (FPR), and latency.

> **Important Scope Notice**: These datasets are small, curated **synthetic and demo-inspired** benchmarks. They verify deterministic engine behavior and quantify baseline vs. temporal ranking differences under controlled conditions, **not** production accuracy on arbitrary real-world repositories.

---

## 2. Dataset Provenance & Synthetic vs. Real Separation

| Dataset File | Version | Sample Size | Provenance Breakdown | Real Raw GitHub Logs? |
|---|---|---|---|---|
| `frozen_classification_eval.v1.json` | `1.0.0` | 24 held-out cases | 5 `demo_inspired_synthetic` (modeled on `PipelineSage-demo` Phase 3 scenarios) + 19 `pure_synthetic` (covering all 9 outcomes + hard/misleading failure modes) | **No** (0 live downloaded logs) |
| `frozen_temporal_eval.v1.json` | `1.0.0` | 14 scenarios (`4 tuning`, `10 held_out`) | `demo_inspired_synthetic_timeline` and `pure_synthetic_timeline` | **No** (0 live downloaded logs) |

### Why Real Downloaded GitHub Logs Are Excluded
Live GitHub Actions job-log retrieval (`GET /repos/{owner}/{repo}/actions/jobs/{job_id}/logs`) remains unverified locally because no GitHub Personal Access Token with `actions:read` permission is configured in `backend/.env`. All log payloads in these frozen datasets are therefore explicitly tagged `"is_synthetic": true` and never labelled as live downloaded workflow logs.

---

## 3. Leakage Prevention (Tuning vs. Held-Out Separation)
- **Classification**: `backend/tests/fixtures/eval_dataset.json` (17 fixtures used while validating Phase 6 rules) is kept strictly separate from `frozen_classification_eval.v1.json` (24 distinct held-out cases with unique IDs and distinct error messages/structures).
- **Temporal Correlation**: `frozen_temporal_eval.v1.json` partitions cases via `"split": "tuning"` (`4` cases) and `"split": "held_out"` (`10` cases). The evaluation runner scores **only** the `held_out` split, and automated tests assert zero ID overlap between splits.

---

## 4. Reproducing the Evaluation
Run from `backend/`:

```powershell
.\.venv\Scripts\python.exe -m evaluation.run_evaluation
```

This regenerates `backend/evaluation/BENCHMARK_REPORT.md`, `backend/evaluation/benchmark_results.json`, and `backend/evaluation/benchmark_chart.svg` directly from model predictions without hardcoded numbers.
