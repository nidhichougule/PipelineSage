"""
Bounded-cardinality Prometheus metrics for PipelineSage.

Strictly avoids high-cardinality or sensitive labels (no tokens, user data,
full URLs, repository names, run IDs, or job IDs).
"""

from prometheus_client import CollectorRegistry, Counter, Histogram

REGISTRY = CollectorRegistry(auto_describe=True)

HTTP_REQUESTS_TOTAL = Counter(
    "pipelinesage_http_requests_total",
    "Total HTTP requests handled by FastAPI route template and status code",
    labelnames=("method", "route", "status_code"),
    registry=REGISTRY,
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "pipelinesage_http_request_duration_seconds",
    "HTTP request latency in seconds by method and FastAPI route template",
    labelnames=("method", "route"),
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
    registry=REGISTRY,
)

HTTP_ERRORS_TOTAL = Counter(
    "pipelinesage_http_errors_total",
    "Total HTTP 4xx and 5xx error responses by route template and status class",
    labelnames=("method", "route", "status_class"),
    registry=REGISTRY,
)

GITHUB_API_CALLS_TOTAL = Counter(
    "pipelinesage_github_api_calls_total",
    "Total GitHub integration operations by operation type and outcome",
    labelnames=("operation", "outcome"),
    registry=REGISTRY,
)

ANALYSIS_DURATION_SECONDS = Histogram(
    "pipelinesage_analysis_duration_seconds",
    "Duration in seconds of log parsing and failure classification stages",
    labelnames=("stage", "outcome"),
    buckets=(0.0005, 0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0),
    registry=REGISTRY,
)

CLASSIFICATIONS_TOTAL = Counter(
    "pipelinesage_classifications_total",
    "Total failure classifications by predicted category and ambiguity flag",
    labelnames=("category", "ambiguous"),
    registry=REGISTRY,
)


def record_http_request(method: str, route: str, status_code: int, duration_seconds: float) -> None:
    """Record bounded-cardinality HTTP request count, latency, and 4xx/5xx errors."""
    safe_method = method.upper()
    safe_route = route or "unmatched"
    HTTP_REQUESTS_TOTAL.labels(
        method=safe_method,
        route=safe_route,
        status_code=str(status_code),
    ).inc()
    HTTP_REQUEST_DURATION_SECONDS.labels(
        method=safe_method,
        route=safe_route,
    ).observe(max(0.0, duration_seconds))
    if status_code >= 400:
        status_class = "5xx" if status_code >= 500 else "4xx"
        HTTP_ERRORS_TOTAL.labels(
            method=safe_method,
            route=safe_route,
            status_class=status_class,
        ).inc()


def record_github_api_call(operation: str, outcome: str) -> None:
    """Record outcome of a GitHub REST API service operation."""
    GITHUB_API_CALLS_TOTAL.labels(operation=operation, outcome=outcome).inc()


def record_analysis_stage(stage: str, outcome: str, duration_seconds: float) -> None:
    """Record execution duration for 'parse' or 'classify' stages."""
    ANALYSIS_DURATION_SECONDS.labels(stage=stage, outcome=outcome).observe(max(0.0, duration_seconds))


def record_classification(category: str, is_ambiguous: bool) -> None:
    """Record predicted FailureCategory and ambiguity distribution."""
    CLASSIFICATIONS_TOTAL.labels(
        category=category,
        ambiguous="true" if is_ambiguous else "false",
    ).inc()
