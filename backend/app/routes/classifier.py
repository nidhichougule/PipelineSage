from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.analyzers.failure_classifier import FailureClassifier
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
    return classifier.classify(
        parsed_error=request.parsed_error,
        raw_logs=request.raw_logs,
        job_conclusion=request.job_conclusion,
        failed_step_hint=request.failed_step_hint,
    )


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
    except GitHubAuthError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=exc.message)
    except GitHubNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=exc.message)
    except GitHubLogExpiredError as exc:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail=exc.message)
    except GitHubRateLimitError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=exc.message)
    except GitHubServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    parsed_error = classifier.parser.parse(
        raw_logs=raw_logs,
        failed_step_hint=None,
        is_truncated=is_truncated,
    )

    return classifier.classify(
        parsed_error=parsed_error,
        raw_logs=raw_logs,
        job_conclusion="failure" if parsed_error.has_error else "success",
    )
