
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
)


# ======================================
# CREATE CONVERSATION REQUEST
# ======================================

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

class MessageResponse(BaseModel):

    model_config = ConfigDict(
        from_attributes=True,
    )

    id: UUID

    conversation_id: UUID

    role: Literal["user", "assistant"]

    content: str

    query_plan: dict[str, Any] | None = None

    analytics_result: dict[str, Any] | None = None

    created_at: datetime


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
