"""将 AI 对话关联到舆情事件。

Revision ID: 20260820_0003
Revises: 20260820_0002
Author: Rahab
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "20260820_0003"
down_revision = "20260820_0002"
branch_labels = None
depends_on = None


def _columns(table_name: str) -> set[str]:
    inspector = inspect(op.get_bind())
    if table_name not in inspector.get_table_names():
        return set()
    return {column["name"] for column in inspector.get_columns(table_name)}


def upgrade() -> None:
    columns = _columns("conversations")
    if not columns:
        return
    with op.batch_alter_table("conversations") as batch_op:
        if "event_id" not in columns:
            batch_op.add_column(sa.Column("event_id", sa.Integer(), nullable=True))
            batch_op.create_foreign_key(
                "fk_conversations_event_id",
                "public_opinion_events",
                ["event_id"],
                ["id"],
                ondelete="SET NULL",
            )
            batch_op.create_index(
                "idx_conv_event",
                ["event_id", "updated_at"],
                unique=False,
            )
        if "context_summary" not in columns:
            batch_op.add_column(sa.Column("context_summary", sa.Text(), nullable=True))

    message_columns = _columns("conversation_messages")
    if message_columns and "extra_data" not in message_columns:
        with op.batch_alter_table("conversation_messages") as batch_op:
            batch_op.add_column(sa.Column("extra_data", sa.JSON(), nullable=True))


def downgrade() -> None:
    # 对话永久保留；降级不主动删除其事件关联。
    pass
