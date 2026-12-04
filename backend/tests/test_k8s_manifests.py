from pathlib import Path
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
K8S_DIR = REPO_ROOT / "k8s"


def test_k8s_manifests_valid_resources_probes_and_no_real_secrets():
    yaml_files = sorted(K8S_DIR.glob("*.yaml"))
    assert len(yaml_files) >= 9

    docs_by_name = {}
    for path in yaml_files:
        raw_text = path.read_text(encoding="utf-8")
        # Never commit real tokens or credentials
        assert "ghp_" not in raw_text and "github_pat_" not in raw_text
        doc = yaml.safe_load(raw_text)
        assert doc["apiVersion"]
        assert doc["kind"]
        docs_by_name[path.name] = doc

        if doc["kind"] != "Namespace":
            assert doc["metadata"]["namespace"] == "pipelinesage"

    assert docs_by_name["namespace.yaml"]["kind"] == "Namespace"
    assert docs_by_name["namespace.yaml"]["metadata"]["name"] == "pipelinesage"

    # Verify non-root security context, probes, and resource requests/limits on Deployments
    for deploy_file in ("postgres-deployment.yaml", "backend-deployment.yaml", "frontend-deployment.yaml"):
        deploy = docs_by_name[deploy_file]
        assert deploy["kind"] == "Deployment"
        pod_spec = deploy["spec"]["template"]["spec"]
        container = pod_spec["containers"][0]

        assert "requests" in container["resources"] and "limits" in container["resources"]
        assert "readinessProbe" in container and "livenessProbe" in container

        if deploy_file in ("backend-deployment.yaml", "frontend-deployment.yaml"):
            assert pod_spec["securityContext"]["runAsNonRoot"] is True
            assert container["securityContext"]["allowPrivilegeEscalation"] is False

    # Backend Service name must match nginx.conf proxy_pass http://backend:8000
    assert docs_by_name["backend-service.yaml"]["metadata"]["name"] == "backend"
    assert docs_by_name["backend-service.yaml"]["spec"]["ports"][0]["port"] == 8000

    # secret.example.yaml must remain an unpopulated template
    secret_doc = docs_by_name["secret.example.yaml"]
    assert secret_doc["kind"] == "Secret"
    assert "REPLACE_WITH_LOCAL_DB_PASSWORD" in secret_doc["stringData"]["POSTGRES_PASSWORD"]
    assert secret_doc["stringData"]["GITHUB_PERSONAL_ACCESS_TOKEN"] == ""
