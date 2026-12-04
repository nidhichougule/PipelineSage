from datetime import datetime, timezone
from enum import Enum
from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Schema for health status response."""

    status: str = Field(default="healthy", description="Current service health status")
    app_name: str = Field(..., description="Name of the application")
    app_version: str = Field(..., description="Semver version of the application")
    environment: str = Field(..., description="Active runtime environment")
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Current UTC timestamp of the healthcheck",
    )


class RootResponse(BaseModel):
    """Schema for root API greeting response."""

    app_name: str = Field(..., description="Application name")
    version: str = Field(..., description="Application version")
    description: str = Field(..., description="High-level description of the system")
    docs_url: str = Field(..., description="Interactive Swagger documentation URL")
    health_url: str = Field(..., description="Health check endpoint URL")


class ErrorResponse(BaseModel):
    """Standardized error response schema."""

    success: bool = Field(default=False, description="Flag indicating failure")
    detail: str = Field(..., description="Human-readable error explanation")
    error_code: Optional[str] = Field(default=None, description="Categorized machine-readable error code")
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="UTC timestamp of the error",
    )


# --- GitHub API Schemas ---


class RateLimitInfo(BaseModel):
    """Rate limit quota metadata extracted from GitHub response headers."""

    limit: int = Field(default=60, description="Total request quota per hour")
    remaining: int = Field(default=60, description="Remaining requests in the current window")
    reset_timestamp: Optional[int] = Field(default=None, description="Unix timestamp when quota resets")


class RepositorySummary(BaseModel):
    """Summary of GitHub repository metadata."""

    id: int
    name: str
    full_name: str
    private: bool
    html_url: str
    default_branch: str
    description: Optional[str] = None


class WorkflowRunSummary(BaseModel):
    """Summary representation of a GitHub Actions workflow run."""

    id: int
    name: str
    head_branch: Optional[str] = None
    head_sha: str
    event: str
    status: str
    conclusion: Optional[str] = None
    html_url: str
    created_at: datetime
    updated_at: datetime


class WorkflowRunsResponse(BaseModel):
    """Paginated collection of workflow runs."""

    total_count: int
    page: int
    per_page: int
    rate_limit: RateLimitInfo
    runs: List[WorkflowRunSummary]


class JobStepSummary(BaseModel):
    """Detailed metadata for a single step inside a job."""

    number: int
    name: str
    status: str
    conclusion: Optional[str] = None


class JobSummary(BaseModel):
    """Summary of a workflow job with preserved execution steps."""

    id: int
    run_id: int
    name: str
    status: str
    conclusion: Optional[str] = None
    html_url: str
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    steps: List[JobStepSummary] = Field(default_factory=list)
    failed_steps: List[str] = Field(default_factory=list, description="Names of steps with conclusion 'failure'")


class RunJobsResponse(BaseModel):
    """Jobs associated with a specific workflow run."""

    run_id: int
    total_count: int
    rate_limit: RateLimitInfo
    jobs: List[JobSummary]


# --- Log Parser Schemas ---


class StackFrame(BaseModel):
    """Representation of an individual stack trace frame."""

    file: str
    line: Optional[int] = None
    function: Optional[str] = None
    code_context: Optional[str] = None


class ParsedError(BaseModel):
    """Structured failure diagnosis extracted from raw logs."""

    has_error: bool = Field(default=True, description="Whether an error was detected in the log")
    error_type: Optional[str] = Field(default=None, description="Exception class or category")
    error_message: Optional[str] = Field(default=None, description="Detailed error description")
    normalized_signature: Optional[str] = Field(default=None, description="Canonical error signature")
    failed_step: Optional[str] = Field(default=None, description="Pipeline stage where failure occurred")
    failed_test: Optional[str] = Field(default=None, description="Full test identifier including parameterization")
    file_reference: Optional[str] = Field(default=None, description="Source file associated with failure")
    line_number: Optional[int] = Field(default=None, description="Line number of failure frame")
    stack_trace: List[StackFrame] = Field(default_factory=list, description="Extracted stack trace frames")
    context_lines: List[str] = Field(default_factory=list, description="Surrounding log excerpt around failure")
    is_truncated: bool = Field(default=False, description="Whether raw log exceeded 5 MB and was truncated")


class LogParseRequest(BaseModel):
    """Input payload for raw log parsing."""

    raw_logs: str = Field(..., max_length=5_242_880, description="Raw log stream up to 5 MB")
    failed_step_hint: Optional[str] = Field(default=None, description="Optional step name hint from job metadata")


# --- Failure Classifier Schemas ---


class FailureCategory(str, Enum):
    """Standardized failure categories supported by PipelineSage."""

    NO_FAILURE = "No Failure"
    DEPENDENCY = "Dependency"
    TEST = "Test"
    SYNTAX = "Syntax"
    CONFIGURATION = "Configuration"
    TIMEOUT = "Timeout"
    INFRASTRUCTURE = "Infrastructure"
    PERMISSION = "Permission"
    UNKNOWN = "Unknown"


class ClassificationResult(BaseModel):
    """Explainable failure classification output."""

    category: FailureCategory
    confidence_score: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Heuristic confidence score based on rule weights (not a calibrated probability)",
    )
    matched_evidence: List[str] = Field(
        default_factory=list,
        description="List of specific log signals and rules supporting this prediction",
    )
    alternative_category: Optional[FailureCategory] = Field(
        default=None,
        description="Second highest category if evidence was ambiguous or competing",
    )
    alternative_score: Optional[float] = Field(
        default=None,
        description="Confidence score of the alternative category",
    )
    is_ambiguous: bool = Field(
        default=False,
        description="Whether competing evidence was within conservative ambiguity threshold (delta < 0.20)",
    )
    explanation: str = Field(
        ...,
        description="Human-readable synthesis explaining the classification rationale",
    )


class ClassifyRequest(BaseModel):
    """Input payload for failure classification."""

    parsed_error: Optional[ParsedError] = Field(default=None, description="Pre-parsed error structure")
    raw_logs: Optional[str] = Field(default=None, max_length=5_242_880, description="Raw log text to parse and classify")
    failed_step_hint: Optional[str] = Field(default=None, description="Optional pipeline step hint")
    job_conclusion: Optional[str] = Field(default=None, description="GitHub job conclusion (e.g. failure, timed_out)")


# --- Temporal Correlation Schemas (Phase 7) ---


class CommitChangeSummary(BaseModel):
    """Explicitly supplied commit metadata and changed file paths."""

    sha: str = Field(..., description="Git commit SHA")
    timestamp: Optional[datetime] = Field(default=None, description="Commit timestamp if known")
    changed_files: List[str] = Field(default_factory=list, description="Changed repository file paths in this commit")
    message: Optional[str] = Field(default=None, description="Optional commit subject/message")


class HistoricalRunRecord(BaseModel):
    """Caller-supplied historical workflow run snapshot for temporal correlation."""

    run: WorkflowRunSummary
    jobs: List[JobSummary] = Field(default_factory=list)
    parsed_error: Optional[ParsedError] = Field(default=None)
    classification: Optional[ClassificationResult] = Field(default=None)
    commit: Optional[CommitChangeSummary] = Field(default=None)
    test_outcomes: Dict[str, Literal["passed", "failed", "skipped"]] = Field(
        default_factory=dict,
        description="Explicit per-test outcome observations (never inferred from overall workflow conclusion)",
    )


class CorrelationTarget(BaseModel):
    """Current failing run context supplied to the temporal correlation engine."""

    run: WorkflowRunSummary
    job: Optional[JobSummary] = Field(default=None)
    parsed_error: Optional[ParsedError] = Field(default=None)
    classification: ClassificationResult
    commit: Optional[CommitChangeSummary] = Field(default=None)


class TargetCommitRelevance(BaseModel):
    """Distinct analysis of the current target commit's changed files against the current failure."""

    commit_sha: Optional[str] = Field(default=None)
    changed_files: List[str] = Field(default_factory=list)
    matched_files: List[str] = Field(default_factory=list)
    heuristic_relevance_score: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Heuristic relevance of the target commit's changed files (not causal proof)",
    )
    available: bool = Field(default=False)
    evidence: List[str] = Field(default_factory=list)
    missing_evidence_notes: List[str] = Field(default_factory=list)
    explanation: str


class SignalScore(BaseModel):
    """Individual signal contribution within a ranked historical correlation candidate."""

    signal_name: Literal[
        "signature_similarity",
        "temporal_proximity",
        "candidate_changed_file_relevance",
        "failure_recurrence",
        "test_flakiness",
    ]
    raw_score: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    weight: float = Field(..., ge=0.0, le=1.0)
    weighted_contribution: float = Field(default=0.0, ge=0.0, le=1.0)
    available: bool = Field(default=False)
    evidence: List[str] = Field(default_factory=list)
    missing_reason: Optional[str] = Field(default=None)


class CorrelatedCandidate(BaseModel):
    """Ranked historical run/job candidate with transparent signal breakdown and missing-evidence indicators."""

    candidate_id: str = Field(..., description="Deduplicated candidate identifier '<run_id>:<job_id|run>'")
    run_id: int
    job_id: Optional[int] = Field(default=None)
    run_name: str
    head_branch: Optional[str] = Field(default=None)
    head_sha: str
    commit_sha: Optional[str] = Field(default=None)
    changed_files: List[str] = Field(default_factory=list)
    heuristic_score: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Composite heuristic ranking score (not a calibrated probability or causal proof)",
    )
    signal_coverage: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Fraction of total configured signal weight backed by available evidence",
    )
    signal_breakdown: List[SignalScore] = Field(default_factory=list)
    matched_evidence: List[str] = Field(default_factory=list)
    missing_evidence_notes: List[str] = Field(default_factory=list)
    explanation: str


class CorrelationResult(BaseModel):
    """Explainable temporal correlation output for a target CI failure."""

    target_run_id: int
    target_category: FailureCategory
    target_commit_relevance: TargetCommitRelevance
    candidates: List[CorrelatedCandidate] = Field(default_factory=list)
    considered_history_count: int = Field(default=0, ge=0)
    excluded_target_count: int = Field(default=0, ge=0)
    excluded_duplicate_count: int = Field(default=0, ge=0)
    excluded_future_count: int = Field(default=0, ge=0)
    has_sufficient_history: bool = Field(default=False)
    insufficiency_reasons: List[str] = Field(default_factory=list)
    summary_explanation: str
    limitations_notice: str
