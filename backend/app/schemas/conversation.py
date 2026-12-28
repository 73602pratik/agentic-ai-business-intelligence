import json
import logging
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
)

from app.schemas.analytics import ChatResponse

logger = logging.getLogger(__name__)

# ======================================
# CREATE CONVERSATION REQUEST
# = =====================================

class ConversationCreate(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    title: str = Field(
        default="New Conversation",
        min_length=1,
        max_length=200,
    )


# ======================================
# CONVERSATION RESPONSE
# ======================================

class ConversationResponse(BaseModel):

    model_config = ConfigDict(
        from_attributes=True,
    )

    id: UUID

    title: str

    created_at: datetime

    updated_at: datetime


# ======================================
# MESSAGE RESPONSE
# ======================================

Rating = Literal["up", "down"] | None


class MessageFeedback(BaseModel):
    """Set the answer rating, or explicitly clear it with null."""

    model_config = ConfigDict(extra="forbid")

    rating: Rating


class MessageResponse(BaseModel):

    model_config = ConfigDict(
        from_attributes=True,
    )

    id: UUID

    conversation_id: UUID

    role: Literal["user", "assistant"]

    content: str

    rating: Rating = None

    query_plan: dict[str, Any] | None = None

    analytics_result: dict[str, Any] | None = None

    created_at: datetime
    response_payload: ChatResponse | None = None

    @field_validator(
        "response_payload",
        mode="before",
    )
    @classmethod
    def deserialize_response_payload(
        cls,
        value: object,
    ) -> ChatResponse | None:
        """Deserialize a stored analytical assistant response."""

        if value is None:
            return None

        if isinstance(value, ChatResponse):
            return value

        if not isinstance(value, dict):

            logger.warning(
                "Invalid stored response payload type."
            )

            return None

        try:

            return ChatResponse.model_validate_json(
                json.dumps(value)
            )

        except (ValidationError, TypeError, ValueError):

            logger.warning(
                "Stored assistant response could not "
                "be deserialized."
            )

            return None


# ======================================
# CONVERSATION LIST RESPONSE
# ======================================

class ConversationListResponse(BaseModel):

    conversations: list[ConversationResponse]

    count: int = Field(ge=0)


# ======================================
# MESSAGE HISTORY RESPONSE
# ======================================

class MessageListResponse(BaseModel):

    conversation_id: UUID

    messages: list[MessageResponse]

    count: int = Field(ge=0)
