"""Add optional feedback to assistant messages.

Revision ID: 6a17edf3dc81
Revises: 2cfaa1e69101
"""

import sqlalchemy as sa
from alembic import op

revision = "6a17edf3dc81"
down_revision = "2cfaa1e69101"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("rating", sa.String(4), nullable=True))
    op.create_check_constraint(
        "ck_messages_assistant_rating",
        "messages",
        "rating IS NULL OR (role = 'assistant' AND rating IN ('up', 'down'))",
    )


def downgrade() -> None:
    op.drop_constraint("ck_messages_assistant_rating", "messages", type_="check")
    op.drop_column("messages", "rating")
