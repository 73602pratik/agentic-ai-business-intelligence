
"""Natural-language analytics API."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.schemas.analytics import (
    ChatRequest,
    ChatResponse,
)
from sqlalchemy.exc import SQLAlchemyError
from app.services.chat_service import ChatService, ConversationNotFoundError

from app.llm.gateway import LLMExecutionError
from app.security.auth import get_current_user
from app.llm.intent import IntentValidationError

from app.services.analytics_service import (
    AnalyticsExecutionError,
    UnsupportedMetricError,
)
from app.repositories.conversation_repository import ConversationConflictError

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
def chat(
    request: ChatRequest,
    owner_id: str = Depends(get_current_user),
) -> ChatResponse:
    """Execute AI-powered business analytics."""

    try:

        return chat_service.chat(request, owner_id=owner_id)

    except ConversationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "CONVERSATION_NOT_FOUND",
                "message": str(exc),
            },
        ) from exc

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
    
    except ConversationConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "CONVERSATION_CONFLICT",
                "message": (
                    "Conversation changed during processing. "
                    "Please submit your question again."
                ),
            },
        ) from exc

    except SQLAlchemyError as exc:

        raise HTTPException(
            status_code=503,
            detail={
                "code": "CONVERSATION_STORAGE_ERROR",
                "message": "Conversation storage is unavailable.",
            },
        ) from exc
