from pathlib import Path
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
CI_PATH = REPO_ROOT / ".github" / "workflows" / "ci.yml"


def test_ci_workflow_structure_permissions_and_scope():
    assert CI_PATH.exists(), "GitHub Actions workflow .github/workflows/ci.yml must exist"
    raw_text = CI_PATH.read_text(encoding="utf-8")
    data = yaml.safe_load(raw_text)

    # PyYAML parses unquoted 'on:' as boolean True
    triggers = data.get("on") or data.get(True)
    assert triggers is not None
    assert "push" in triggers and "pull_request" in triggers
    assert data["permissions"] == {"contents": "read"}

    jobs = data["jobs"]
    assert {"backend-tests", "frontend-build-and-test", "security-and-static-checks"}.issubset(set(jobs.keys()))

    # Least-privilege: no secrets required and no mandatory Docker build/compose steps in CI yet
    assert "secrets." not in raw_text
    for job_def in jobs.values():
        for step in job_def.get("steps", []):
            cmd = str(step.get("run", "")).lower()
            if "github_step_summary" in cmd:
                continue
            assert "docker build" not in cmd
            assert "docker compose" not in cmd


def test_docker_verify_workflow_structure():
    docker_wf_path = REPO_ROOT / ".github" / "workflows" / "docker-verify.yml"
    assert docker_wf_path.exists(), "Docker runtime verification workflow must exist"
    raw_text = docker_wf_path.read_text(encoding="utf-8")
    data = yaml.safe_load(raw_text)
    assert data["permissions"] == {"contents": "read"}
    assert "secrets." not in raw_text
    assert "docker-compose-runtime" in data["jobs"]
