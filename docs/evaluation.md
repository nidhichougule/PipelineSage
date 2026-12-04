# Evaluation Methodology, Results & Limitations

## 1. Evaluation Principles
PipelineSage separates engineering unit tests from empirical evaluation:
- **Zero Tuning / Held-Out Leakage**: Curated unit fixtures (`backend/tests/fixtures/eval_dataset.json`, `n=17`) and temporal tuning examples are strictly disjoint from frozen held-out datasets (`frozen_classification_eval.v1.json`, `frozen_temporal_eval.v1.json`).
- **Explicit Provenance**: Because live GitHub Actions raw log downloads remain blocked locally without an `actions:read` token, both frozen datasets carry `"contains_real_github_logs": false` and tag every example as `pure_synthetic` or `demo_inspired_synthetic`.
- **No Uncalibrated Claims**: Heuristic scores (`0.0–0.98`) are rule-derived ranking signals, not calibrated probabilities, and temporal correlation does not prove causation.

---

## 2. Reproducing the Benchmark
From `backend/`:
```powershell
.\.venv\Scripts\python.exe -m evaluation.run_evaluation
```
This regenerates:
- [BENCHMARK_REPORT.md](file:///C:/Users/nidhi%20chougule/Documents/PipelineSage/backend/evaluation/BENCHMARK_REPORT.md)
- [benchmark_results.json](file:///C:/Users/nidhi%20chougule/Documents/PipelineSage/backend/evaluation/benchmark_results.json)
- [benchmark_chart.svg](file:///C:/Users/nidhi%20chougule/Documents/PipelineSage/backend/evaluation/benchmark_chart.svg)

---

## 3. Measured Results (`v1.0.0`, Synthetic & Demo-Inspired Held-Out Fixtures)

### Classification (`LogParser` + `FailureClassifier`, `n=24`)
- **Accuracy**: `0.9167` (`22/24`)
- **Macro F1**: `0.9185`
- **Median Latency**: Parser `0.0216 ms` | Classifier `0.0360 ms`
- **Observed Failure Cases (`2`)**:
  - `cls_ho_config_hard_plain_runtime`: `RuntimeError: Missing TLS_CERT_PATH setting during startup` fell back to `Unknown` (lacked explicit configuration keywords).
  - `cls_ho_infra_hard_ephemeral_apt`: `503 Service Unavailable` from Ubuntu apt mirror fell back to `Unknown` (lacked runner/docker/OOM markers).

### Temporal Correlation (`held_out` Split, `n=10`: `7` positive, `3` negative)
| System | Top-1 | Top-3 | MRR | False-Positive Rate |
|---|---|---|---|---|
| Phase 6 Log-Only Baseline | `0.5714` | `1.0000` | `0.7857` | `0.0000` |
| TemporalCorrelator (5 Signals) | `0.8571` | `1.0000` | `0.9286` | `0.0000` |

- **Median Latency**: Correlation `0.1003 ms` | End-to-End (Parse + Classify + Correlate) `0.1344 ms`
- **Observed Limitation Case (`1`)**:
  - `eval_ho_hard_rebased_branch_limitation`: Ranked closer `main` failure `#2604` above feature-branch failure `#2601` because branch-name heuristics cannot recover pre-squash-merge commit ancestry.

---

## 4. Known Limitations
1. **Small Synthetic Scope**: `n=24` classification and `n=10` held-out temporal cases verify deterministic behavior and signal ablation under controlled inputs—not production generalization.
2. **Caller-Supplied Correlation Inputs**: `TemporalCorrelator` requires callers to pass historical runs, commit changed files, and explicit per-test pass/fail observations (`test_outcomes`).
3. **Live Log Download Access**: End-to-end download of raw GitHub Actions job logs requires a token with `actions:read` permission configured in `backend/.env`.
