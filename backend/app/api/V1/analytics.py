
"""REST API endpoints for business analytics."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.schemas.analytics import (
    AnalyticsRequest,
    AnalyticsResponse,
    MetricInfo,
)
from app.security.auth import get_current_user
from app.services.analytics_service import (
    AnalyticsExecutionError,
    AnalyticsService,
    UnsupportedMetricError,
)

# Create the analytics router
router = APIRouter(
    prefix="/analytics",
    tags=["Analytics"],
    dependencies=[Depends(get_current_user)],
)


# Initialize the analytics service
analytics_service = AnalyticsService()


@router.get(
    "/metrics",
    response_model=list[MetricInfo],
    summary="Get available business metrics",
)
def get_metrics() -> list[MetricInfo]:
    """Retrieve all approved business metrics."""

    return analytics_service.get_available_metrics()


@router.post(
    "/query",
    response_model=AnalyticsResponse,
    summary="Execute a business analytics query",
)
def execute_analytics(
    request: AnalyticsRequest,
) -> AnalyticsResponse:
    """Calculate a business metric for a given period."""

    try:
        return analytics_service.execute_metric(request)

    except UnsupportedMetricError:

        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "UNSUPPORTED_METRIC",
                "message": "Choose a metric from the catalog.",
            },
        ) from None

    except AnalyticsExecutionError:

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "ANALYTICS_EXECUTION_FAILED",
                "message": "The data warehouse could not run the query. Try again later.",
            },
        ) from None
