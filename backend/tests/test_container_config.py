from pathlib import Path
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_compose_yaml_services_volumes_healthchecks_and_memory_limits():
    compose_path = REPO_ROOT / "compose.yaml"
    assert compose_path.exists()

    data = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    assert "services" in data
    assert set(data["services"].keys()) == {"db", "backend", "frontend", "prometheus"}

    prom = data["services"]["prometheus"]
    assert "monitoring" in prom.get("profiles", [])
    assert prom["mem_limit"] == "256m"

    db = data["services"]["db"]
    assert "healthcheck" in db
    assert "postgres_data:/var/lib/postgresql/data" in db["volumes"]
    assert db["mem_limit"] == "512m"

    backend = data["services"]["backend"]
    assert backend["depends_on"]["db"]["condition"] == "service_healthy"
    assert "healthcheck" in backend
    assert "8000:8000" in backend["ports"]
    assert backend["mem_limit"] == "512m"
    assert "ghp_" not in str(data) and "github_pat_" not in str(data)

    frontend = data["services"]["frontend"]
    assert frontend["depends_on"]["backend"]["condition"] == "service_healthy"
    assert "healthcheck" in frontend
    assert "5173:8080" in frontend["ports"]
    assert frontend["mem_limit"] == "256m"

    assert "postgres_data" in data.get("volumes", {})


def test_dockerfiles_and_dockerignore_security_and_non_root():
    root_ignore = (REPO_ROOT / ".dockerignore").read_text(encoding="utf-8")
    backend_ignore = (REPO_ROOT / "backend" / ".dockerignore").read_text(encoding="utf-8")
    frontend_ignore = (REPO_ROOT / "frontend" / ".dockerignore").read_text(encoding="utf-8")

    for pattern in (".env", "*.env", ".venv/", "__pycache__/"):
        assert pattern in root_ignore
        assert pattern in backend_ignore

    for pattern in (".env", "*.env", "node_modules/", "dist/"):
        assert pattern in root_ignore
        assert pattern in frontend_ignore

    backend_df = (REPO_ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    assert "FROM python:3.11-slim" in backend_df
    assert "USER appuser" in backend_df
    assert "HEALTHCHECK" in backend_df
    assert ".env" not in backend_df or "never .env" in backend_df

    frontend_df = (REPO_ROOT / "frontend" / "Dockerfile").read_text(encoding="utf-8")
    assert "FROM node:22-alpine AS builder" in frontend_df
    assert "nginxinc/nginx-unprivileged" in frontend_df
    assert "HEALTHCHECK" in frontend_df
