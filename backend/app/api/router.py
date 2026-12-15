
"""Central API router configuration."""

from fastapi import APIRouter

from app.api.V1.health import router as health_router
from app.api.V1.analytics import router as analytics_router
from app.api.V1.chat import router as chat_router

from app.api.V1.conversations import router as conversations_router
# Create a versioned central API router
api_router = APIRouter(prefix="/api/v1")


# Register individual routers
api_router.include_router(health_router)
api_router.include_router(analytics_router)
api_router.include_router(chat_router)
api_router.include_router(conversations_router)
