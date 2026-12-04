import secrets
from typing import Optional

from fastapi import APIRouter, Header, HTTPException, Response, status
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.core.config import get_settings
from app.core.metrics import REGISTRY

router = APIRouter(tags=["Observability"])


@router.get(
    "/metrics",
    include_in_schema=False,
    summary="Prometheus Metrics Endpoint",
)
async def prometheus_metrics(authorization: Optional[str] = Header(default=None)) -> Response:
    """Expose bounded-cardinality Prometheus operational metrics."""
    settings = get_settings()
    if not settings.METRICS_ENABLED:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Metrics endpoint is disabled.")

    expected_token = (settings.METRICS_BEARER_TOKEN or "").strip()
    if expected_token:
        provided = ""
        if authorization and authorization.lower().startswith("bearer "):
            provided = authorization[7:].strip()
        if not provided or not secrets.compare_digest(provided, expected_token):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or missing metrics bearer token.",
            )

    payload = generate_latest(REGISTRY)
    return Response(content=payload, media_type=CONTENT_TYPE_LATEST)
