from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.database.session import get_session_factory
from app.repositories.conversation_repository import (
    create_conversation,
    get_conversation,
    get_conversation_messages,
    list_conversations,
    set_message_rating,
)
from app.schemas.conversation import (
    ConversationCreate,
    ConversationListResponse,
    ConversationResponse,
    MessageFeedback,
    MessageListResponse,
    MessageResponse,
)
from app.security.auth import get_current_user
from app.security.questions import is_privileged_request

router = APIRouter(
    prefix="/conversations",
    tags=["Conversations"],
)


# ======================================
# 1. CREATE CONVERSATION
# ======================================

@router.post(
    "",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_conversation_endpoint(
    request: ConversationCreate,
    owner_id: str = Depends(get_current_user),
) -> ConversationResponse:

    # New chat titles are derived from the first prompt in the browser.
    if is_privileged_request(request.title):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "UNSUPPORTED_REQUEST",
                "message": "Ask a read-only question about retail sales, products or customers.",
            },
        )
    session_factory = get_session_factory()

    with session_factory.begin() as session:

        conversation = create_conversation(
            session=session,
            title=request.title,
            owner_id=owner_id,
        )

        response = ConversationResponse.model_validate(
            conversation
        )

    return response


# ======================================
# 2. LIST CONVERSATIONS
# ======================================

@router.get(
    "",
    response_model=ConversationListResponse,
)
def list_conversations_endpoint(
    limit: int = Query(default=50,ge=1,le=100),
    owner_id: str = Depends(get_current_user),
) -> ConversationListResponse:

    session_factory = get_session_factory()

    with session_factory() as session:

        conversations = list_conversations(
            session=session,
            limit=limit,
            owner_id=owner_id,
        )

        results = [
            ConversationResponse.model_validate(
                conversation
            )
            for conversation in conversations
        ]

    return ConversationListResponse(
        conversations=results,
        count=len(results),
    )


# ======================================
# 3. GET CONVERSATION DETAILS
# ======================================

@router.get(
    "/{conversation_id}",
    response_model=ConversationResponse,
)
def get_conversation_endpoint(
    conversation_id: UUID,
    owner_id: str = Depends(get_current_user),
) -> ConversationResponse:

    session_factory = get_session_factory()

    with session_factory() as session:

        conversation = get_conversation(
            session=session,
            conversation_id=conversation_id,
            owner_id=owner_id,
        )

        if conversation is None:

            raise HTTPException(
                status_code=404,
                detail={
                    "code": "CONVERSATION_NOT_FOUND",
                    "message": "Conversation not found.",
                },
            )

        response = ConversationResponse.model_validate(
            conversation
        )

    return response


# ======================================
# 4. GET CONVERSATION MESSAGES
# ======================================

@router.get(
    "/{conversation_id}/messages",
    response_model=MessageListResponse,
)
def get_messages_endpoint(
    conversation_id: UUID,
    limit: int = Query(
        default=50,
        ge=1,
        le=100,
    ),
    owner_id: str = Depends(get_current_user),
) -> MessageListResponse:

    session_factory = get_session_factory()

    with session_factory() as session:

        conversation = get_conversation(
            session=session,
            conversation_id=conversation_id,
            owner_id=owner_id,
        )

        if conversation is None:

            raise HTTPException(
                status_code=404,
                detail={
                    "code": "CONVERSATION_NOT_FOUND",
                    "message": "Conversation not found.",
                },
            )

        messages = get_conversation_messages(
            session=session,
            conversation_id=conversation_id,
            limit=limit,
            owner_id=owner_id,
        )

        results = [
            MessageResponse.model_validate(message)
            for message in messages
        ]

    return MessageListResponse(
        conversation_id=conversation_id,
        messages=results,
        count=len(results),
    )


@router.put(
    "/{conversation_id}/messages/{message_id}/feedback",
    response_model=MessageFeedback,
)
def set_message_feedback_endpoint(
    conversation_id: UUID,
    message_id: UUID,
    request: MessageFeedback,
    owner_id: str = Depends(get_current_user),
) -> MessageFeedback:
    """Rate an answer in your own conversation. Send a null rating to clear feedback."""
    with get_session_factory().begin() as session:
        if not set_message_rating(
            session, conversation_id, message_id, request.rating, owner_id=owner_id
        ):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"code": "MESSAGE_NOT_FOUND", "message": "Message not found."},
            )
    return request
