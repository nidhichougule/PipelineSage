from pathlib import Path
from unittest.mock import AsyncMock
import yaml

from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import app
from app.routes.github import get_github_service
from app.services.github_service import GitHubNotFoundError, GitHubService

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_metrics_endpoint_exposes_bounded_metrics_without_sensitive_values():
    client = TestClient(app)

    # Trigger health, parse, classify, and a mocked GitHub 404 with a dynamic run_id & token-like query
    assert client.get("/health").status_code == 200
    assert client.post(
        "/api/v1/parser/parse",
        json={"raw_logs": "E   ModuleNotFoundError: No module named 'scipy'"},
    ).status_code == 200
    assert client.post(
        "/api/v1/classifier/classify",
        json={"raw_logs": "E   ModuleNotFoundError: No module named 'scipy'", "job_conclusion": "failure"},
    ).status_code == 200

    mock_svc = AsyncMock(spec=GitHubService)
    mock_svc.get_run_jobs.side_effect = GitHubNotFoundError("Missing run")
    app.dependency_overrides[get_github_service] = lambda: mock_svc
    try:
        resp_404 = client.get("/api/v1/github/runs/888777666/jobs?owner=secret_owner_name&repo=secret_repo_name")
        assert resp_404.status_code == 404
        assert client.get("/unmatched-path-abc123").status_code == 404
    finally:
        app.dependency_overrides.clear()

    metrics_resp = client.get("/metrics")
    assert metrics_resp.status_code == 200
    assert "text/plain" in metrics_resp.headers["content-type"]

    body = metrics_resp.text
    for metric_name in (
        "pipelinesage_http_requests_total",
        "pipelinesage_http_request_duration_seconds",
        "pipelinesage_http_errors_total",
        "pipelinesage_github_api_calls_total",
        "pipelinesage_analysis_duration_seconds",
        "pipelinesage_classifications_total",
    ):
        assert metric_name in body

    # Bounded cardinality & zero sensitive/unbounded values in labels
    assert 'route="/api/v1/github/runs/{run_id}/jobs"' in body
    assert 'route="unmatched"' in body
    assert "888777666" not in body
    assert "secret_owner_name" not in body
    assert "secret_repo_name" not in body
    assert "unmatched-path-abc123" not in body
    assert "scipy" not in body


def test_metrics_endpoint_bearer_token_scope_and_disable_flag(monkeypatch):
    client = TestClient(app)
    scoped_settings = Settings(METRICS_ENABLED=True, METRICS_BEARER_TOKEN="scrape-secret-123")
    monkeypatch.setattr("app.routes.metrics.get_settings", lambda: scoped_settings)

    assert client.get("/metrics").status_code == 401
    assert client.get("/metrics", headers={"Authorization": "Bearer wrong"}).status_code == 401
    ok = client.get("/metrics", headers={"Authorization": "Bearer scrape-secret-123"})
    assert ok.status_code == 200

    disabled_settings = Settings(METRICS_ENABLED=False)
    monkeypatch.setattr("app.routes.metrics.get_settings", lambda: disabled_settings)
    assert client.get("/metrics").status_code == 404
    get_settings.cache_clear()


def test_prometheus_yml_configuration_valid():
    prom_path = REPO_ROOT / "prometheus.yml"
    assert prom_path.exists()
    cfg = yaml.safe_load(prom_path.read_text(encoding="utf-8"))
    assert cfg["global"]["scrape_interval"] == "15s"
    jobs = cfg["scrape_configs"]
    assert jobs[0]["job_name"] == "pipelinesage-backend"
    assert jobs[0]["metrics_path"] == "/metrics"
    assert jobs[0]["static_configs"][0]["targets"] == ["backend:8000"]
