# Demo Walkthrough: Five GitHub Actions Scenarios

PipelineSage uses a separate public testbed repository — [`nidhichougule/PipelineSage-demo`](https://github.com/nidhichougule/PipelineSage-demo) — to generate reproducible CI success and failure scenarios.

## 1. Recorded Demo Runs (`PipelineSage-demo`)

| Scenario | Branch | Recorded Run ID | Expected CI Failure / Outcome |
|---|---|---|---|
| **Success** | `main` | `43477668069` | `2 passed; workflow success` |
| **Dependency** | `scenario/dependency` | `43486861294` | `ModuleNotFoundError: No module named 'terraform_validator'` |
| **Assertion** | `scenario/assertion` | `43487102443` | `AssertionError: Calculation regression: expected 5, got 4` |
| **Syntax** | `scenario/syntax` | `43487107216` | `SyntaxError: '(' was never closed` |
| **Configuration** | `scenario/configuration` | `43487114592` | `ValueError: Required environment variable 'APP_CONFIG_PATH' is missing` |

---

## 2. Step-by-Step Walkthrough

### Step 1: Inspect Live Metadata in the Dashboard
Start the FastAPI backend and React frontend locally (`docs/setup.md`), then open `http://127.0.0.1:5173/`.
The Dashboard fetches live repository and workflow run metadata from `/api/v1/github/repo` and `/api/v1/github/runs` for `nidhichougule/PipelineSage-demo`, displaying all 5 runs (`80.0%` failure rate across the 5 scenario runs).

![PipelineSage Live Dashboard](images/dashboard_live.png)

### Step 2: Drill Into Run `#43486861294` (`scenario/dependency`)
Click **Inspect Run** on `#43486861294`. The Diagnosis view retrieves job `#132097496920` (`Run CI Scenario`) and displays step-level conclusions (`#7 Execute Scenario Test Suite: failure`).

- If `backend/.env` lacks a GitHub token with `actions:read`, the UI surfaces an explicit **Live Job Logs Unavailable (HTTP 401)** banner rather than failing silently.
- Using the **Stateless Raw Log Parser & Classifier** panel with the dependency traceback and failed step hint (`Run tests with scenario`), `LogParser` extracts `ModuleNotFoundError: No module named 'terraform_validator'` at `src/calculator.py:26`, and `FailureClassifier` classifies it as **`Dependency` (`0.70` heuristic score, `AMBIGUOUS` vs competing `Test` `0.65`)**.

![PipelineSage Diagnosis View](images/diagnosis_live.png)

### Step 3: Exercise All Five Scenarios via PowerShell
You can reproduce parsing and classification for any scenario payload against the stateless API:

```powershell
# Dependency scenario
$payload = @{
  raw_logs = "E   ModuleNotFoundError: No module named 'terraform_validator'"
  failed_step_hint = "Run tests with scenario"
  job_conclusion = "failure"
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/classifier/classify -ContentType "application/json" -Body $payload

# Configuration scenario
$cfg = @{
  raw_logs = "E   ValueError: Required environment variable 'APP_CONFIG_PATH' is missing"
  failed_step_hint = "Validate environment"
  job_conclusion = "failure"
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/classifier/classify -ContentType "application/json" -Body $cfg
```

### Step 4: Temporal Correlation Across Historical Runs
Using `TemporalCorrelator` (`backend/app/analyzers/temporal_correlator.py`), supplying historical run snapshots, commit changed files (e.g., `requirements.txt`), and explicit test-level outcomes ranks recurring or file-overlapping runs above unrelated branch failures while reporting per-signal contributions and missing-evidence indicators.
