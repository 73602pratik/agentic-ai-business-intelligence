
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    mapped_column,
    relationship,
)

# ======================================
# BASE MODEL
# ======================================

class Base(DeclarativeBase):
    pass


# ======================================
# CONVERSATION MODEL
# ======================================

class Conversation(Base):

    __tablename__ = "conversations"

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    owner_id: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
    )

    title: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
        default="New Conversation",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    messages: Mapped[list["Message"]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


# ======================================
# MESSAGE MODEL
# ======================================

class Message(Base):

    __tablename__ = "messages"

    __table_args__ = (

        CheckConstraint(
            "role IN ('user', 'assistant')",
            name="ck_messages_role",
        ),

        CheckConstraint(
            "rating IS NULL OR (role = 'assistant' AND rating IN ('up', 'down'))",
            name="ck_messages_assistant_rating",
        ),

        Index(
            "ix_messages_conversation_created_at",
            "conversation_id",
            "created_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    conversation_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "conversations.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    role: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    content: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    rating: Mapped[str | None] = mapped_column(String(4), nullable=True)

    query_plan: Mapped[dict[str, Any] | None] = (
        mapped_column(
            JSONB(none_as_null=True),
            nullable=True,
        )
    )

    analytics_result: Mapped[dict[str, Any] | None] = (
        mapped_column(
            JSONB(none_as_null=True),
            nullable=True,
        )
    )
    
    response_payload: Mapped[dict | None] = mapped_column(
    JSONB,
    nullable=True,)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    conversation: Mapped["Conversation"] = relationship(
        back_populates="messages",
    )
