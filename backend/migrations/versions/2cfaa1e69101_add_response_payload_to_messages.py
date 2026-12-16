"""add response payload to messages

Revision ID: 2cfaa1e69101
Revises: 3f11295899db
Create Date: 2026-12-17 02:29:07.753711

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '2cfaa1e69101'
down_revision: Union[str, Sequence[str], None] = '3f11295899db'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add structured response storage."""
    op.add_column(
        "messages",
        sa.Column(
            "response_payload",
            postgresql.JSONB(),
            nullable=True,),)

def downgrade() -> None:
    """Remove structured response storage."""
    op.drop_column(
        "messages",
        "response_payload",)
