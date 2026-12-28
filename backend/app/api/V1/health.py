
"""Application liveness and readiness endpoints."""

from fastapi import APIRouter, HTTPException
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.database.connection import get_engine


router = APIRouter(
    prefix="/health",
    tags=["Health"],
)


@router.get("")
def health_check() -> dict[str, str]:
    """Return application liveness status."""

    settings = get_settings()

    return {
        "status": "healthy",
        "application": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "environment": settings.APP_ENV,
    }


@router.get("/ready")
def readiness_check() -> dict[str, str]:
    """Verify the chat schema without reading messages or waking the warehouse."""
    try:
        with get_engine().connect() as connection:
            # Bound waits on migration locks for this transaction only.
            connection.exec_driver_sql("SET LOCAL statement_timeout = '1s'")
            connection.exec_driver_sql(
                "SELECT c.owner_id, m.response_payload, m.rating FROM conversations AS c "
                "JOIN messages AS m ON m.conversation_id = c.id LIMIT 0"
            )
    except (SQLAlchemyError, ValueError):
        raise HTTPException(status_code=503, detail="Service unavailable") from None

    return {"status": "ready"}
