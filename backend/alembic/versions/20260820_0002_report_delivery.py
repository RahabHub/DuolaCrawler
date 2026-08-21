"""增加事件报告版本与投递审计。

Revision ID: 20260820_0002
Revises: 20260816_0001
Create Date: 2026-08-20

Author: Rahab
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision: str = "20260820_0002"
down_revision: Union[str, Sequence[str], None] = "20260816_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """兼容升级既有报告表，并补建逐收件人投递记录。"""
    bind = op.get_bind()
    inspector = inspect(bind)
    table_names = set(inspector.get_table_names())
    if "reports" not in table_names:
        return

    report_columns = {
        column["name"] for column in inspector.get_columns("reports")
    }
    if "period_key" not in report_columns:
        op.add_column(
            "reports",
            sa.Column("period_key", sa.String(30), nullable=True),
        )
    if "version" not in report_columns:
        op.add_column(
            "reports",
            sa.Column(
                "version",
                sa.Integer(),
                nullable=False,
                server_default="1",
            ),
        )
    if "content_format" not in report_columns:
        op.add_column(
            "reports",
            sa.Column(
                "content_format",
                sa.String(30),
                nullable=False,
                server_default="event_markdown",
            ),
        )
    if "generation_status" not in report_columns:
        op.add_column(
            "reports",
            sa.Column(
                "generation_status",
                sa.String(20),
                nullable=False,
                server_default="ready",
            ),
        )

    report_indexes = {
        index["name"] for index in inspect(bind).get_indexes("reports")
    }
    if "idx_reports_version" not in report_indexes:
        op.create_index(
            "idx_reports_version",
            "reports",
            ["report_type", "period_key", "version"],
            unique=True,
        )

    if "report_deliveries" not in set(inspect(bind).get_table_names()):
        op.create_table(
            "report_deliveries",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column(
                "report_id",
                sa.Integer(),
                sa.ForeignKey("reports.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "recipient_user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("recipient_email", sa.String(200), nullable=False),
            sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
            sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("last_attempt_at", sa.DateTime(), nullable=True),
            sa.Column("sent_at", sa.DateTime(), nullable=True),
            sa.Column("error_message", sa.String(500), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint(
                "report_id",
                "recipient_email",
                name="uq_report_delivery_recipient",
            ),
        )
        op.create_index(
            "idx_report_delivery_status",
            "report_deliveries",
            ["status", "last_attempt_at"],
        )


def downgrade() -> None:
    """投递审计属于永久业务记录，不自动删除。"""
    return None
