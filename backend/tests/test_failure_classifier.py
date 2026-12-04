import json
from pathlib import Path
from typing import Dict, List
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.analyzers.failure_classifier import FailureClassifier
from app.main import app
from app.models.schemas import (
    ClassificationResult,
    ClassifyRequest,
    FailureCategory,
    ParsedError,
)
from app.routes.github import get_github_service
from app.services.github_service import (
    GitHubAuthError,
    GitHubLogExpiredError,
    GitHubNotFoundError,
    GitHubRateLimitError,
    GitHubService,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures"
EVAL_DATASET_PATH = FIXTURES_DIR / "eval_dataset.json"


@pytest.fixture
def classifier() -> FailureClassifier:
    """Fixture providing a fresh FailureClassifier instance."""
    return FailureClassifier()


@pytest.fixture
def test_client() -> TestClient:
    """Test client for FastAPI app."""
    return TestClient(app)


# --- Category Unit Tests ---


def test_classify_dependency_failure(classifier: FailureClassifier):
    parsed = ParsedError(
        has_error=True,
        error_type="ModuleNotFoundError",
        error_message="No module named 'terraform_validator'",
        failed_step="Run tests with scenario",
    )
    result = classifier.classify(parsed_error=parsed, job_conclusion="failure")

    assert result.category == FailureCategory.DEPENDENCY
    assert result.confidence_score >= 0.70
    assert result.is_ambiguous is False
    assert any("ModuleNotFoundError" in ev for ev in result.matched_evidence)


def test_classify_test_assertion_failure(classifier: FailureClassifier):
    parsed = ParsedError(
        has_error=True,
        error_type="AssertionError",
        error_message="Calculation regression: expected 5, got 4",
        failed_test="tests/scenarios/test_assertion_failure.py::test_assertion_scenario",
        failed_step="Run pytest",
    )
    result = classifier.classify(parsed_error=parsed, job_conclusion="failure")

    assert result.category == FailureCategory.TEST
    assert result.confidence_score >= 0.75
    assert result.is_ambiguous is False
    assert any("AssertionError" in ev for ev in result.matched_evidence)
    assert any("test_assertion_scenario" in ev for ev in result.matched_evidence)


def test_classify_syntax_failure(classifier: FailureClassifier):
    parsed = ParsedError(
        has_error=True,
        error_type="SyntaxError",
        error_message="'(' was never closed",
        failed_step="Run python -m app.main",
    )
    result = classifier.classify(parsed_error=parsed, job_conclusion="failure")

    assert result.category == FailureCategory.SYNTAX
    assert result.confidence_score >= 0.55
    assert result.is_ambiguous is False
    assert any("SyntaxError" in ev for ev in result.matched_evidence)


def test_classify_configuration_failure(classifier: FailureClassifier):
    parsed = ParsedError(
        has_error=True,
        error_type="ValueError",
        error_message="Required environment variable 'APP_CONFIG_PATH' is missing",
        failed_step="Validate environment",
    )
    result = classifier.classify(parsed_error=parsed, job_conclusion="failure")

    assert result.category == FailureCategory.CONFIGURATION
    assert result.confidence_score >= 0.70
    assert result.is_ambiguous is False
    assert any("environment variable" in ev.lower() or "app_config_path" in ev.lower() for ev in result.matched_evidence)


def test_classify_timeout_failure(classifier: FailureClassifier):
    raw_logs = "The job running on runner GitHub Actions 2 has exceeded the maximum execution time of 5 minutes."
    result = classifier.classify(raw_logs=raw_logs, job_conclusion="timed_out")

    assert result.category == FailureCategory.TIMEOUT
    assert result.confidence_score >= 0.90
    assert result.is_ambiguous is False
    assert any("timed_out" in ev for ev in result.matched_evidence)


def test_classify_infrastructure_failure(classifier: FailureClassifier):
    raw_logs = "The runner has lost communication with the server. Hosted runner died unexpectedly."
    result = classifier.classify(raw_logs=raw_logs, job_conclusion="failure")

    assert result.category == FailureCategory.INFRASTRUCTURE
    assert result.confidence_score >= 0.60
    assert result.is_ambiguous is False
    assert any("runner" in ev.lower() for ev in result.matched_evidence)


def test_classify_permission_failure(classifier: FailureClassifier):
    parsed = ParsedError(
        has_error=True,
        error_type="PermissionError",
        error_message="[Errno 13] Permission denied: '/etc/ssl/cert.pem'",
        failed_step="Deploy certificates",
    )
    result = classifier.classify(parsed_error=parsed, job_conclusion="failure")

    assert result.category == FailureCategory.PERMISSION
    assert result.confidence_score >= 0.80
    assert result.is_ambiguous is False
    assert any("PermissionError" in ev or "permission" in ev.lower() for ev in result.matched_evidence)


def test_classify_no_failure_success(classifier: FailureClassifier):
    parsed = ParsedError(has_error=False)
    result = classifier.classify(parsed_error=parsed, job_conclusion="success")

    assert result.category == FailureCategory.NO_FAILURE
    assert result.confidence_score == 1.0
    assert result.is_ambiguous is False
    assert "succeeded" in result.explanation.lower()


# --- Ambiguity & Edge Cases ---


def test_classify_ambiguous_evidence(classifier: FailureClassifier):
    # An AssertionError occurs inside dependency setup verification step:
    # Generates competing scores for Dependency (step + kw) and Test (AssertionError) with delta < 0.20
    parsed = ParsedError(
        has_error=True,
        error_type="AssertionError",
        error_message="pip install requirements failed",
        failed_step="Install dependencies",
    )
    result = classifier.classify(parsed_error=parsed, job_conclusion="failure")

    assert result.category == FailureCategory.DEPENDENCY
    assert result.is_ambiguous is True
    assert result.alternative_category == FailureCategory.TEST
    assert result.alternative_score is not None
    assert (result.confidence_score - result.alternative_score) < 0.20


def test_classify_conflicting_evidence(classifier: FailureClassifier):
    # Conflicting signals: step name points to dependency installation,
    # but actual failure is a Python SyntaxError in the setup script.
    parsed = ParsedError(
        has_error=True,
        error_type="SyntaxError",
        error_message="invalid syntax in setup.py line 4",
        failed_step="Install dependencies",
    )
    result = classifier.classify(parsed_error=parsed, job_conclusion="failure")

    # True syntactic root cause must take precedence over circumstantial step naming
    assert result.category == FailureCategory.SYNTAX
    assert result.confidence_score >= 0.55
    assert result.is_ambiguous is False
    assert any("SyntaxError" in ev for ev in result.matched_evidence)


def test_classify_unknown_failure_when_below_threshold(classifier: FailureClassifier):
    # Error with no recognized keywords or patterns
    parsed = ParsedError(
        has_error=True,
        error_type="CustomVendorCrash",
        error_message="Subsystem epsilon anomaly code 0x889",
        failed_step="Run proprietary binary",
    )
    result = classifier.classify(parsed_error=parsed, job_conclusion="failure")

    assert result.category == FailureCategory.UNKNOWN
    assert result.confidence_score == 0.30
    assert result.is_ambiguous is False
    assert "Unable to classify" in result.explanation


def test_classify_missing_metadata(classifier: FailureClassifier):
    # Neither parsed_error nor raw_logs, but conclusion is failure
    result = classifier.classify(parsed_error=None, raw_logs=None, job_conclusion="failure")

    assert result.category == FailureCategory.UNKNOWN
    assert result.confidence_score == 0.30
    assert result.is_ambiguous is False


def test_classify_missing_all_inputs_without_success(classifier: FailureClassifier):
    # Missing parsed_error, raw_logs, and conclusion must not claim No Failure
    result = classifier.classify(parsed_error=None, raw_logs=None, job_conclusion=None)

    assert result.category == FailureCategory.UNKNOWN
    assert result.confidence_score == 0.30
    assert result.is_ambiguous is False


def test_classify_cancelled_without_logs(classifier: FailureClassifier):
    result = classifier.classify(parsed_error=None, raw_logs=None, job_conclusion="cancelled")

    assert result.category != FailureCategory.NO_FAILURE


def test_classify_clean_summary_with_zero_failed(classifier: FailureClassifier):
    raw_logs = "2026-11-13T19:00:02.000Z =================== 34 passed, 0 failed in 0.14s ==================="
    result = classifier.classify(raw_logs=raw_logs, job_conclusion="success")

    assert result.category == FailureCategory.NO_FAILURE
    assert result.confidence_score == 1.0


def test_classify_uses_file_reference_signal(classifier: FailureClassifier):
    parsed = ParsedError(
        has_error=True,
        error_type="KeyError",
        error_message="'API_KEY'",
        file_reference="app/core/settings.py",
        failed_step="Run service",
    )
    result = classifier.classify(parsed_error=parsed, job_conclusion="failure")

    assert result.category == FailureCategory.CONFIGURATION
    assert result.confidence_score >= 0.70


# --- Labeled Benchmark Evaluation Metric Runner ---


def test_benchmark_evaluation_dataset(classifier: FailureClassifier):
    """
    Evaluates the classifier against the curated synthetic eval_dataset.json fixtures.
    Computes accuracy, precision, and recall metrics dynamically from predictions.
    """
    assert EVAL_DATASET_PATH.exists(), f"Benchmark fixture {EVAL_DATASET_PATH} not found"

    with open(EVAL_DATASET_PATH, "r", encoding="utf-8") as f:
        dataset = json.load(f)

    total_cases = len(dataset)
    assert total_cases >= 15, "Evaluation dataset must contain at least 15 representative cases"

    correct_predictions = 0
    category_counts: Dict[str, Dict[str, int]] = {}

    for case in dataset:
        assert case.get("is_synthetic") is True, f"Case {case['id']} must be labelled as synthetic"
        assert case.get("source"), f"Case {case['id']} must declare a source label"

        case_id = case["id"]
        expected_cat = case["expected_category"]
        expected_ambig = case["expected_ambiguous"]

        result = classifier.classify(
            raw_logs=case["raw_logs"],
            job_conclusion=case.get("job_conclusion"),
            failed_step_hint=case.get("failed_step_hint"),
        )

        # Track per-category metrics
        if expected_cat not in category_counts:
            category_counts[expected_cat] = {"tp": 0, "fp": 0, "fn": 0}

        pred_cat = result.category.value
        if pred_cat not in category_counts:
            category_counts[pred_cat] = {"tp": 0, "fp": 0, "fn": 0}

        is_match = (pred_cat == expected_cat)
        if is_match:
            correct_predictions += 1
            category_counts[expected_cat]["tp"] += 1
        else:
            category_counts[expected_cat]["fn"] += 1
            category_counts[pred_cat]["fp"] += 1

        assert is_match, f"Case {case_id} failed: expected {expected_cat}, got {pred_cat} (explanation: {result.explanation})"
        assert result.is_ambiguous == expected_ambig, f"Case {case_id} ambiguity mismatch: expected {expected_ambig}, got {result.is_ambiguous}"

    # Compute per-category precision and recall dynamically from predictions
    for cat_name, counts in category_counts.items():
        tp, fp, fn = counts["tp"], counts["fp"], counts["fn"]
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        assert precision == 1.0, f"Precision mismatch for {cat_name}: {precision}"
        assert recall == 1.0, f"Recall mismatch for {cat_name}: {recall}"

    accuracy = correct_predictions / total_cases
    assert accuracy == 1.0, f"Curated fixture accuracy must be 1.0, got {accuracy:.2%}"


# --- API Endpoint Tests ---


def test_post_classify_endpoint_success(test_client: TestClient):
    payload = {
        "raw_logs": "E   ModuleNotFoundError: No module named 'scipy'\nFAILED tests/test_calc.py",
        "job_conclusion": "failure",
        "failed_step_hint": "Run tests",
    }
    response = test_client.post("/api/v1/classifier/classify", json=payload)
    assert response.status_code == 200

    data = response.json()
    assert data["category"] == "Dependency"
    assert data["confidence_score"] >= 0.70
    assert "ModuleNotFoundError" in " ".join(data["matched_evidence"])
    assert data["is_ambiguous"] is False


def test_get_job_classify_orchestrated_success(test_client: TestClient):
    mock_logs = (
        "2026-11-13T19:00:00Z ##[group]Run test suite\n"
        "2026-11-13T19:00:01Z tests/test_calc.py:10: in test_foo\n"
        "2026-11-13T19:00:01Z     assert 1 == 2\n"
        "2026-11-13T19:00:01Z E   AssertionError: assert 1 == 2\n"
        "2026-11-13T19:00:02Z FAILED tests/test_calc.py::test_foo - AssertionError: assert 1 == 2"
    )

    mock_service = AsyncMock(spec=GitHubService)
    mock_service.get_job_raw_logs.return_value = (mock_logs, False)

    app.dependency_overrides[get_github_service] = lambda: mock_service
    try:
        response = test_client.get("/api/v1/classifier/jobs/132097496920")
        assert response.status_code == 200

        data = response.json()
        assert data["category"] == "Test"
        assert data["confidence_score"] >= 0.75
        assert "AssertionError" in " ".join(data["matched_evidence"])
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "exception_inst,expected_status",
    [
        (GitHubAuthError("Bad credentials"), 401),
        (GitHubNotFoundError("Job not found"), 404),
        (GitHubLogExpiredError("Logs expired"), 410),
        (GitHubRateLimitError("Rate limit exceeded"), 429),
    ],
)
def test_get_job_classify_propagates_service_errors(test_client: TestClient, exception_inst, expected_status):
    mock_service = AsyncMock(spec=GitHubService)
    mock_service.get_job_raw_logs.side_effect = exception_inst

    app.dependency_overrides[get_github_service] = lambda: mock_service
    try:
        response = test_client.get("/api/v1/classifier/jobs/132097496920")
        assert response.status_code == expected_status
    finally:
        app.dependency_overrides.clear()
