import time
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.analyzers.failure_classifier import FailureClassifier
from app.core.metrics import (
    record_analysis_stage,
    record_classification,
    record_github_api_call,
)
from app.models.schemas import ClassificationResult, ClassifyRequest
from app.routes.github import get_github_service
from app.services.github_service import (
    GitHubAuthError,
    GitHubLogExpiredError,
    GitHubNotFoundError,
    GitHubRateLimitError,
    GitHubService,
    GitHubServiceError,
)

router = APIRouter(prefix="/api/v1/classifier", tags=["Failure Classification Engine"])


def get_failure_classifier() -> FailureClassifier:
    """Dependency provider for FailureClassifier instance."""
    return FailureClassifier()


@router.post(
    "/classify",
    response_model=ClassificationResult,
    summary="Classify Failure Signals",
    description="Stateless endpoint that deterministically categorizes failure signals, parsed errors, or raw logs.",
)
async def classify_failure(
    request: ClassifyRequest,
    classifier: FailureClassifier = Depends(get_failure_classifier),
) -> ClassificationResult:
    start = time.perf_counter()
    try:
        result = classifier.classify(
            parsed_error=request.parsed_error,
            raw_logs=request.raw_logs,
            job_conclusion=request.job_conclusion,
            failed_step_hint=request.failed_step_hint,
        )
        record_analysis_stage("classify", "success", time.perf_counter() - start)
        record_classification(result.category.value, result.is_ambiguous)
        return result
    except Exception:
        record_analysis_stage("classify", "error", time.perf_counter() - start)
        raise


@router.get(
    "/jobs/{job_id}",
    response_model=ClassificationResult,
    summary="Retrieve, Parse, and Classify Workflow Job Logs",
    description="Fetches raw logs for a specific GitHub Actions job via secure redirect, parses them, and classifies the root cause.",
)
async def classify_job_failure(
    job_id: int,
    owner: Optional[str] = Query(None, description="GitHub repository owner"),
    repo: Optional[str] = Query(None, description="GitHub repository name"),
    service: GitHubService = Depends(get_github_service),
    classifier: FailureClassifier = Depends(get_failure_classifier),
) -> ClassificationResult:
    try:
        raw_logs, is_truncated = await service.get_job_raw_logs(
            job_id=job_id,
            owner=owner,
            repo=repo,
        )
        record_github_api_call("get_job_raw_logs", "success")
    except GitHubAuthError as exc:
        record_github_api_call("get_job_raw_logs", "auth_error")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=exc.message)
    except GitHubNotFoundError as exc:
        record_github_api_call("get_job_raw_logs", "not_found")
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=exc.message)
    except GitHubLogExpiredError as exc:
        record_github_api_call("get_job_raw_logs", "expired")
        raise HTTPException(status_code=status.HTTP_410_GONE, detail=exc.message)
    except GitHubRateLimitError as exc:
        record_github_api_call("get_job_raw_logs", "rate_limited")
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=exc.message)
    except GitHubServiceError as exc:
        record_github_api_call("get_job_raw_logs", "api_error")
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    parse_start = time.perf_counter()
    parsed_error = classifier.parser.parse(
        raw_logs=raw_logs,
        failed_step_hint=None,
        is_truncated=is_truncated,
    )
    record_analysis_stage("parse", "success", time.perf_counter() - parse_start)

    cls_start = time.perf_counter()
    result = classifier.classify(
        parsed_error=parsed_error,
        raw_logs=raw_logs,
        job_conclusion="failure" if parsed_error.has_error else "success",
    )
    record_analysis_stage("classify", "success", time.perf_counter() - cls_start)
    record_classification(result.category.value, result.is_ambiguous)
    return result
