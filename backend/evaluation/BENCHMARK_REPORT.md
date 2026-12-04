# PipelineSage Benchmark & Evaluation Report

> **Scope & Provenance Disclaimer**: All metrics below are generated programmatically from frozen **synthetic and demo-inspired** held-out datasets (`contains_real_github_logs: false`). They do **not** represent production accuracy on arbitrary real-world repositories.

## 1. Environment & Measurement Metadata
- **Generated (UTC)**: `2026-12-04T18:51:08.219690+00:00`
- **Git Base Commit SHA**: `8c7e24a`
- **Platform / Python**: `Windows-10-10.0.26300-SP0` / Python `3.11.9`
- **Classification Dataset**: `frozen_classification_eval.v1.json` (`v1.0.0`, sha256 prefix `b0d38adbd79b45f5`, `n=24`)
- **Temporal Dataset**: `frozen_temporal_eval.v1.json` (`v1.0.0`, sha256 prefix `9125a28d375ecabf`, tuning `n=4`, held-out `n=10`)

## 2. Classification Evaluation (`LogParser` + `FailureClassifier`)
- **Accuracy**: `0.9167` (22/24)
- **Macro F1**: `0.9185`
- **Parser Latency**: median `0.0247 ms`, p95 `0.0500 ms`
- **Classifier Latency**: median `0.0371 ms`, p95 `0.0676 ms`

### Per-Category Metrics
| Category | Support | TP | FP | FN | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|
| No Failure | 2 | 2 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| Dependency | 3 | 3 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| Test | 4 | 4 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| Syntax | 2 | 2 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| Configuration | 3 | 2 | 0 | 1 | 1.0000 | 0.6667 | 0.8000 |
| Timeout | 2 | 2 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| Infrastructure | 3 | 2 | 0 | 1 | 1.0000 | 0.6667 | 0.8000 |
| Permission | 3 | 3 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| Unknown | 2 | 2 | 2 | 0 | 0.5000 | 1.0000 | 0.6667 |

### Confusion Matrix (rows = expected, columns = predicted)
| Expected \\ Predicted | No Failure | Dependency | Test | Syntax | Configuration | Timeout | Infrastructure | Permission | Unknown |
|---|---|---|---|---|---|---|---|---|---|
| **No Failure** | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| **Dependency** | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| **Test** | 0 | 0 | 4 | 0 | 0 | 0 | 0 | 0 | 0 |
| **Syntax** | 0 | 0 | 0 | 2 | 0 | 0 | 0 | 0 | 0 |
| **Configuration** | 0 | 0 | 0 | 0 | 2 | 0 | 0 | 0 | 1 |
| **Timeout** | 0 | 0 | 0 | 0 | 0 | 2 | 0 | 0 | 0 |
| **Infrastructure** | 0 | 0 | 0 | 0 | 0 | 0 | 2 | 0 | 1 |
| **Permission** | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3 | 0 |
| **Unknown** | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2 |

### Observed Classification Failure Cases
- `cls_ho_config_hard_plain_runtime`: expected **Configuration**, predicted **Unknown** (score `0.30`, ambiguous=`False`). Hard edge case: RuntimeError with concise wording lacking explicit 'configuration error' phrase.
- `cls_ho_infra_hard_ephemeral_apt`: expected **Infrastructure**, predicted **Unknown** (score `0.30`, ambiguous=`False`). Hard edge case: mirror/network transient failure in runner provisioning without standard infra keywords.

## 3. Temporal Correlation Evaluation (`held_out` Split Only)

| System | Top-1 | Top-3 | MRR | False-Positive Rate |
|---|---|---|---|---|
| Phase 6 Log-Only Baseline | 0.5714 | 1.0000 | 0.7857 | 0.0000 |
| TemporalCorrelator (5 Signals) | 0.8571 | 1.0000 | 0.9286 | 0.0000 |

- **Correlation Latency**: median `0.1313 ms`, p95 `0.2584 ms`
- **End-to-End (Parse + Classify + Correlate) Latency**: median `0.1616 ms`, p95 `0.2889 ms`

![Benchmark Chart](./benchmark_chart.svg)

### Observed Temporal Ranking Failure / Limitation Cases
- `eval_ho_hard_rebased_branch_limitation`: expected Run `#2601`, predicted ranking `[2604, 2601]`. Limitation case: true root-cause commit occurred on a feature branch before squash-merge into main, while a closer unrelated run on main happened to touch a similarly named file.

## 4. Known Limitations
1. Synthetic and demo-inspired datasets (`n=24` classification, `n=10` held-out temporal) are small and cannot establish production generalization.
2. Live GitHub Actions job-log downloads remain unverified locally without an `actions:read` token in `backend/.env`.
3. Rule-based classification struggles on generic exceptions (`RuntimeError`, `KeyError` in tests, `503` apt mirrors) that lack explicit taxonomy keywords.
4. Temporal correlation cannot recover cross-branch commit lineage after squash-merges/rebases from branch names alone.
