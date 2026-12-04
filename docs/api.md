# PipelineSage REST API Reference

Base URL (local development): `http://127.0.0.1:8000`
Interactive Swagger UI: `http://127.0.0.1:8000/docs`
OpenAPI JSON: `http://127.0.0.1:8000/openapi.json`

---

## 1. System & Telemetry Endpoints

### `GET /`
Returns service metadata (`RootResponse`).
```json
{
  "app_name": "PipelineSage",
  "version": "0.1.0",
  "description": "Explainable CI/CD Failure Diagnosis & Temporal Correlation Engine",
  "docs_url": "/docs",
  "health_url": "/health"
}
```

### `GET /health`
Returns service health (`HealthResponse`).
```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```
```json
{
  "status": "healthy",
  "app_name": "PipelineSage",
  "app_version": "0.1.0",
  "environment": "development",
  "timestamp": "2026-12-05T00:00:00Z"
}
```

### `GET /metrics`
Exposes Prometheus exposition metrics (`text/plain; version=0.0.4`). Disabled if `METRICS_ENABLED=False`; requires `Authorization: Bearer <token>` if `METRICS_BEARER_TOKEN` is set.

---

## 2. GitHub Metadata Endpoints

Optional query parameters `owner` and `repo` default to `GITHUB_OWNER` and `GITHUB_REPO` configured in `backend/.env`.

| Method & Path | Query Params | Response Schema |
|---|---|---|
| `GET /api/v1/github/repo` | `owner`, `repo` | `RepositorySummary` |
| `GET /api/v1/github/runs` | `status`, `page` (`>=1`), `per_page` (`1..100`), `owner`, `repo` | `WorkflowRunsResponse` |
| `GET /api/v1/github/runs/{run_id}` | `owner`, `repo` | `WorkflowRunSummary` |
| `GET /api/v1/github/runs/{run_id}/jobs` | `owner`, `repo` | `RunJobsResponse` (preserves `steps` and `failed_steps`) |

Standardized error statuses: `401`/`403` (`GitHubAuthError`), `404` (`GitHubNotFoundError`), `429` (`GitHubRateLimitError`), `502`/`504` (`GitHubAPIError`).

---

## 3. Log Parser Endpoints

### `POST /api/v1/parser/parse`
Statelessly parses up to `5_242_880` characters of raw CI log text and redacts common credentials.

**Request (`LogParseRequest`)**:
```json
{
  "raw_logs": "2026-11-13T19:00:01Z E   ModuleNotFoundError: No module named 'terraform_validator'",
  "failed_step_hint": "Run tests with scenario"
}
```

**PowerShell Example**:
```powershell
$body = @{
  raw_logs = "E   ModuleNotFoundError: No module named 'terraform_validator'"
  failed_step_hint = "Run tests with scenario"
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/parser/parse -ContentType "application/json" -Body $body
```

**Response (`ParsedError`)**:
```json
{
  "has_error": true,
  "error_type": "ModuleNotFoundError",
  "error_message": "No module named 'terraform_validator'",
  "normalized_signature": "ModuleNotFoundError: No module named 'terraform_validator'",
  "failed_step": "Run tests with scenario",
  "failed_test": null,
  "file_reference": null,
  "line_number": null,
  "stack_trace": [],
  "context_lines": ["E   ModuleNotFoundError: No module named 'terraform_validator'"],
  "is_truncated": false
}
```

### `GET /api/v1/parser/jobs/{job_id}`
Retrieves raw job logs via validated 302 redirect (requires `actions:read` permission on GitHub token) and returns `ParsedError`. Returns `410 Gone` if logs have expired.

---

## 4. Failure Classification Endpoints

### `POST /api/v1/classifier/classify`
Deterministically classifies a failure into one of 8 failure categories (`Dependency`, `Test`, `Syntax`, `Configuration`, `Timeout`, `Infrastructure`, `Permission`, `Unknown`) or `No Failure`.

**Request (`ClassifyRequest`)**:
```json
{
  "parsed_error": null,
  "raw_logs": "E   ModuleNotFoundError: No module named 'terraform_validator'",
  "failed_step_hint": "Run tests with scenario",
  "job_conclusion": "failure"
}
```

**Response (`ClassificationResult`)**:
```json
{
  "category": "Dependency",
  "confidence_score": 0.7,
  "matched_evidence": [
    "Exception type 'ModuleNotFoundError' matches known dependency errors.",
    "Found dependency keywords: 'no module named'."
  ],
  "alternative_category": null,
  "alternative_score": null,
  "is_ambiguous": false,
  "explanation": "Classified as 'Dependency' with heuristic confidence 0.70. ..."
}
```

### `GET /api/v1/classifier/jobs/{job_id}`
Orchestrates log retrieval, parsing, and classification for a GitHub Actions job ID.

---

## 5. Standardized Error Envelope (`ErrorResponse`)
All HTTP errors return:
```json
{
  "success": false,
  "detail": "Human-readable error explanation",
  "error_code": "HTTP_404",
  "timestamp": "2026-12-05T00:00:00Z"
}
```
