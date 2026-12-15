"""add conversation ownership

Revision ID: 3f11295899db
Revises: 176b35b599c5
Create Date: 2026-12-15 11:36:33.077444

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '3f11295899db'
down_revision: Union[str, Sequence[str], None] = '176b35b599c5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:

    op.add_column(
        "conversations",
        sa.Column(
            "owner_id",
            sa.String(length=100),
            nullable=True,
        ),
    )

    op.execute(
        "UPDATE conversations "
        "SET owner_id = 'user_a' "
        "WHERE owner_id IS NULL"
    )

    op.alter_column(
        "conversations",
        "owner_id",
        existing_type=sa.String(length=100),
        nullable=False,
    )

    op.create_index(
        "ix_conversations_owner_id",
        "conversations",
        ["owner_id"],
        unique=False,
    )


def downgrade() -> None:

    op.drop_index(
        "ix_conversations_owner_id",
        table_name="conversations",
    )

    op.drop_column(
        "conversations",
        "owner_id",
    )