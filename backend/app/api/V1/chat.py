
"""Natural-language analytics API."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse

from app.orchestration.progress import ChatCancelled, ChatProgress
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
logger = logging.getLogger(__name__)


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


async def chat_events(request: ChatRequest, owner_id: str) -> AsyncIterator[str]:
    """Stream a finite set of workflow events from the blocking chat worker."""
    loop = asyncio.get_running_loop()
    events: asyncio.Queue[tuple[str, str]] = asyncio.Queue()

    def send(event: str, data: str) -> None:
        if not progress.stopped.is_set():
            loop.call_soon_threadsafe(events.put_nowait, (event, data))

    progress = ChatProgress(lambda stage: send("progress", json.dumps({"stage": stage})))

    def run() -> None:
        try:
            with progress.bind():
                response = chat(request, owner_id)
            send("result", response.model_dump_json())
        except ChatCancelled:
            return
        except HTTPException as exc:
            # Response headers have already been sent. Expose only stable error codes.
            detail = exc.detail if isinstance(exc.detail, dict) else {}
            code = detail.get("code", "CHAT_FAILED")
            send("error", json.dumps({"status": exc.status_code, "code": code}))
        except Exception as exc:
            logger.error("Streaming chat failed | type=%s", type(exc).__name__)
            send("error", json.dumps({"status": 500, "code": "CHAT_FAILED"}))

    worker = loop.run_in_executor(None, run)
    finished = False
    try:
        while not finished:
            try:
                event, data = await asyncio.wait_for(events.get(), timeout=10)
            except TimeoutError:
                yield ": keep-alive\n\n"
                continue
            finished = event in {"result", "error"}
            yield f"event: {event}\ndata: {data}\n\n"
    finally:
        if not finished:
            progress.stopped.set()
            worker.cancel()  # Prevent work still waiting for an executor slot.
            loop.run_in_executor(None, progress.cancel_query)


@router.post(
    "/stream",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
    summary="Stream progress followed by one chat result or error",
)
async def stream_chat(
    request: ChatRequest,
    owner_id: str = Depends(get_current_user),
) -> StreamingResponse:
    return StreamingResponse(
        chat_events(request, owner_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"},
    )
