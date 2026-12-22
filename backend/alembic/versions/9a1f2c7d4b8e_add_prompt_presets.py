"""Add user-owned prompt presets and thread bindings.

Revision ID: 9a1f2c7d4b8e
Revises: 4f61ad8c25b0
Create Date: 2026-12-22 11:10:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "9a1f2c7d4b8e"
down_revision: str | Sequence[str] | None = "4f61ad8c25b0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "prompt_presets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("system_prompt", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("length(trim(name)) BETWEEN 1 AND 80", name="name_valid"),
        sa.CheckConstraint(
            "length(trim(system_prompt)) BETWEEN 1 AND 4000",
            name="system_prompt_valid",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_prompt_presets_user_id",
        "prompt_presets",
        ["user_id"],
        unique=False,
    )

    with op.batch_alter_table("threads") as batch_op:
        batch_op.add_column(sa.Column("preset_id", sa.Uuid(), nullable=True))
        batch_op.create_foreign_key(
            "fk_threads_preset_id_prompt_presets",
            "prompt_presets",
            ["preset_id"],
            ["id"],
            ondelete="SET NULL",
        )
    op.create_index("ix_threads_preset_id", "threads", ["preset_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_threads_preset_id", table_name="threads")
    with op.batch_alter_table("threads") as batch_op:
        batch_op.drop_constraint("fk_threads_preset_id_prompt_presets", type_="foreignkey")
        batch_op.drop_column("preset_id")
    op.drop_index("ix_prompt_presets_user_id", table_name="prompt_presets")
    op.drop_table("prompt_presets")
