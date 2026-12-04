"""Link assistant messages to their user turn.

Revision ID: 4f61ad8c25b0
Revises: ca39b6799451
Create Date: 2026-11-28 23:52:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "4f61ad8c25b0"
down_revision: str | Sequence[str] | None = "ca39b6799451"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("messages") as batch_op:
        batch_op.add_column(sa.Column("reply_to_message_id", sa.Uuid(), nullable=True))
        batch_op.create_check_constraint(
            "reply_target_requires_assistant",
            "reply_to_message_id IS NULL OR role = 'assistant'",
        )
        batch_op.create_foreign_key(
            "fk_messages_reply_to_message_id_messages",
            "messages",
            ["reply_to_message_id"],
            ["id"],
            ondelete="CASCADE",
        )
    op.create_index(
        "uq_messages_reply_to_message_id",
        "messages",
        ["reply_to_message_id"],
        unique=True,
        postgresql_where=sa.text("reply_to_message_id IS NOT NULL"),
        sqlite_where=sa.text("reply_to_message_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_messages_reply_to_message_id", table_name="messages")
    with op.batch_alter_table("messages") as batch_op:
        batch_op.drop_constraint(
            op.f("ck_messages_reply_target_requires_assistant"),
            type_="check",
        )
        batch_op.drop_constraint(
            "fk_messages_reply_to_message_id_messages",
            type_="foreignkey",
        )
        batch_op.drop_column("reply_to_message_id")
