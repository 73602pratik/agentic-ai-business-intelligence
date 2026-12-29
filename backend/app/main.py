
"""FastAPI application entry point."""

import logging
from contextlib import asynccontextmanager
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.router import api_router
from app.core.config import get_settings
from app.semantic.registry import load_catalog

# Load application configuration
settings = get_settings()


# Configure application logging
logging.basicConfig(
    level=settings.LOG_LEVEL.upper(),
    format=(
        "%(asctime)s | %(levelname)s | "
        "%(name)s | %(message)s"
    ),
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application startup and shutdown."""

    logger.info("Starting %s", settings.APP_NAME)

    # Validate the semantic catalog before serving requests
    catalog = load_catalog()

    logger.info(
        "Semantic catalog loaded: %s metrics, %s tables",
        len(catalog.metrics),
        len(catalog.tables),
    )

    yield

    logger.info("Application shutting down")


# Initialize the FastAPI application
app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description=(
        "Agentic AI Business Intelligence backend "
        "powered by FastAPI, Databricks and "
        "a governed semantic layer."
    ),
    debug=False,
    lifespan=lifespan,
)


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Even error locations can contain arbitrary field names supplied by the caller.
    return JSONResponse(
        status_code=422,
        content={
            "detail": {
                "code": "VALIDATION_ERROR",
                "message": "Check the request fields and try again.",
                "request_id": request.state.request_id,
            }
        },
    )


@app.middleware("http")
async def request_middleware(
    request: Request,
    call_next,
):
    request_id = uuid4().hex
    request.state.request_id = request_id
    start_time = perf_counter()

    try:
        response = await call_next(request)
    except Exception as exc:
        # Tracebacks and chained exceptions can include SQL, credentials or model output.
        logger.error(
            "Unexpected request failure | request_id=%s | type=%s",
            request_id,
            type(exc).__name__,
        )
        response = JSONResponse(
            status_code=500,
            content={
                "detail": {
                    "code": "INTERNAL_SERVER_ERROR",
                    "message": "An unexpected error occurred.",
                    "request_id": request_id,
                }
            },
        )

    duration_ms = (perf_counter() - start_time) * 1000
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Response-Time-MS"] = f"{duration_ms:.2f}"

    logger.info(
        "HTTP request completed | request_id=%s | method=%s | "
        "route=%s | status=%s | duration_ms=%.2f",
        request_id,
        request.method,
        getattr(request.scope.get("route"), "path", "unmatched"),
        response.status_code,
        duration_ms,
    )
    return response


# Register all versioned API routes
app.include_router(api_router)


@app.get("/", tags=["Application"])
def root() -> dict[str, str]:
    """Return application information."""

    return {
        "application": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "status": "running",
        "documentation": "/docs",
    }
