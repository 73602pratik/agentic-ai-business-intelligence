
"""Natural-language analytics API."""

from fastapi import APIRouter, HTTPException, status

from app.schemas.analytics import (
    ChatRequest,
    ChatResponse,
)

from app.services.chat_service import ChatService

from app.llm.gateway import LLMExecutionError

from app.llm.intent import IntentValidationError

from app.services.analytics_service import (
    AnalyticsExecutionError,
    UnsupportedMetricError,
)


router = APIRouter(
    prefix="/chat",
    tags=["AI Assistant"],
)


chat_service = ChatService()


@router.post(
    "",
    response_model=ChatResponse,
    summary="Ask a natural-language business question",
)
def chat(request: ChatRequest) -> ChatResponse:
    """Execute AI-powered business analytics."""

    try:

        return chat_service.chat(request)

    except IntentValidationError as exc:

        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "code": "INVALID_LLM_OUTPUT",
                "message": str(exc),
            },
        ) from exc

    except LLMExecutionError as exc:

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "LLM_EXECUTION_FAILED",
                "message": str(exc),
            },
        ) from exc

    except AnalyticsExecutionError as exc:

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "ANALYTICS_EXECUTION_FAILED",
                "message": str(exc),
            },
        ) from exc

    except UnsupportedMetricError as exc:

        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "UNSUPPORTED_METRIC",
                "message": str(exc),
            },
        ) from exc
