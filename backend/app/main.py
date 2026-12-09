
"""FastAPI application entry point."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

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
