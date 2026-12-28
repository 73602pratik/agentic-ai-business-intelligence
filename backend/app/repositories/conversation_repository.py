
import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.database.models import Conversation, Message
from app.schemas.analytics import AdvancedAnalyticsResponse, ChatResponse
from app.schemas.query_plan import QueryPlan


class conversationNotFoundError(Exception):
    """Raised when a conversation is not found in the database."""
    pass


class ConversationConflictError(Exception):
    """The conversation changed during processing or a retry changed the question."""


# ======================================
# 1. CREATE CONVERSATION
# ======================================
def create_conversation(
    session: Session,
    title: str = "New Conversation",
    *,
    owner_id: str,
) -> Conversation:

    conversation = Conversation(
        owner_id=owner_id,
        title=title.strip()[:200] or "New Conversation",
    )

    session.add(conversation)
    session.flush()

    return conversation

# ======================================
# 2. GET CONVERSATION BY ID
# ======================================

def get_conversation(
    session: Session,
    conversation_id: UUID,
    *,
    owner_id: str,
    lock: bool = False,
) -> Conversation | None:

    statement = select(Conversation).where(
        Conversation.id == conversation_id,
        Conversation.owner_id == owner_id,
    )

    if lock:

        statement = (
            statement.with_for_update()
            .execution_options(populate_existing=True)
        )

    return session.scalar(statement)


def get_completed_response(
    session: Session,
    conversation_id: UUID,
    client_request_id: UUID,
    *,
    owner_id: str,
) -> ChatResponse | None:
    """Find the original answer even when it has left the recent context window."""
    statement = (
        select(Message.response_payload)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .where(
            Message.conversation_id == conversation_id,
            Conversation.owner_id == owner_id,
            Message.role == "assistant",
            Message.response_payload["client_request_id"].astext == str(client_request_id),
        )
        .limit(1)
    )
    payload = session.scalar(statement)
    if payload is None:
        return None
    # Strict query plans deserialize their dates from JSON.
    return ChatResponse.model_validate_json(json.dumps(payload))


# ======================================
# 3. LIST CONVERSATIONS
# ======================================

def list_conversations(
    session: Session,
    limit: int = 50,
    *,
    owner_id: str,
) -> list[Conversation]:

    if not 1 <= limit <= 100:
        raise ValueError("Invalid conversation limit.")

    statement = (
        select(Conversation)
        .where(
            Conversation.owner_id == owner_id
        )
        .order_by(
            Conversation.updated_at.desc(),
            Conversation.id.desc(),
        )
        .limit(limit)
    )

    return list(
        session.scalars(statement).all()
    )

# ======================================
# 4. SAVE USER AND ASSISTANT MESSAGES
# ======================================

def save_exchange(
    session: Session,
    conversation_id: UUID,
    question: str,
    answer: str,
    query_plan: QueryPlan | None = None,
    analytics_result: AdvancedAnalyticsResponse | None = None,
    *,
    owner_id: str,
    expected_updated_at: datetime,
    response_payload: dict | None = None,
) -> tuple[Message, Message]:
    conversation = get_conversation(
        session=session,
        conversation_id=conversation_id,
        owner_id=owner_id,
        lock=True,
    )

    if conversation is None:
        raise LookupError("Conversation not found.")

    if conversation.updated_at != expected_updated_at:
        raise ConversationConflictError("Conversation changed during processing.")

    user_time = max(
        datetime.now(UTC),
        conversation.updated_at + timedelta(microseconds=1),
    )
    assistant_time = user_time + timedelta(microseconds=1)
    user_message = Message(
        conversation_id=conversation_id,
        role="user",
        content=question,
        created_at=user_time,
    )
    assistant_id = uuid4()
    assistant_message = Message(
        id=assistant_id,
        conversation_id=conversation_id,
        role="assistant",
        content=answer,
        query_plan=query_plan.model_dump(mode="json") if query_plan is not None else None,
        analytics_result=(
            analytics_result.model_dump(mode="json")
            if analytics_result is not None
            else None
        ),
        created_at=assistant_time,
        response_payload=(
            {**response_payload, "message_id": str(assistant_id)}
            if response_payload is not None
            else None
        ),
    )
    session.add_all([user_message, assistant_message])
    conversation.updated_at = assistant_time
    session.flush()
    return user_message, assistant_message


def set_message_rating(
    session: Session,
    conversation_id: UUID,
    message_id: UUID,
    rating: str | None,
    *,
    owner_id: str,
) -> bool:
    """Check ownership and write the rating atomically, leaving chat order unchanged."""
    statement = (
        update(Message)
        .where(
            Message.id == message_id,
            Message.role == "assistant",
            Message.conversation_id == conversation_id,
            Message.conversation_id == Conversation.id,
            Conversation.owner_id == owner_id,
        )
        .values(rating=rating)
        .returning(Message.id)
    )
    return session.scalar(statement) is not None


# ======================================
# 5. RETRIEVE CONVERSATION HISTORY
# ======================================

def get_conversation_messages(
    session: Session,
    conversation_id: UUID,
    limit: int = 50,
    *,
    owner_id: str,
) -> list[Message]:

    if not 1 <= limit <= 100:
        raise ValueError("Invalid message limit.")

    statement = (
        select(Message)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .where(
            Message.conversation_id == conversation_id,
            Conversation.owner_id == owner_id
        )
        .order_by(
            Message.created_at.desc(),
            Message.id.desc(),
        )
        .limit(limit)
    )

    messages = list(
        session.scalars(statement).all()
    )

    # Return recent messages in chronological order

    return list(reversed(messages))


# ======================================
# 6. RETRIEVE LAST ANALYTICAL QUERY PLAN
# ======================================

def get_latest_query_plan(
    session: Session,
    conversation_id: UUID,
    *,
    owner_id: str,
) -> QueryPlan | None:

    statement = (
        select(Message.query_plan)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .where(
            Message.conversation_id == conversation_id,
            Conversation.owner_id == owner_id,
            Message.role == "assistant",
            Message.query_plan.is_not(None),
        )
        .order_by(
            Message.created_at.desc(),
            Message.id.desc(),
        )
        .limit(1)
    )

    stored_plan = session.scalar(statement)

    if stored_plan is None:
        return None

    return QueryPlan.model_validate_json(json.dumps(stored_plan))
