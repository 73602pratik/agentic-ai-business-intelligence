from uuid import UUID
from fastapi import (APIRouter,HTTPException,Query,status,Depends)
from app.security.auth import get_current_user
from app.database.session import get_session_factory

from app.repositories.conversation_repository import (
    create_conversation,
    get_conversation,
    list_conversations,
    get_conversation_messages,
)

from app.schemas.conversation import (
    ConversationCreate,
    ConversationResponse,
    ConversationListResponse,
    MessageResponse,
    MessageListResponse,
)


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
