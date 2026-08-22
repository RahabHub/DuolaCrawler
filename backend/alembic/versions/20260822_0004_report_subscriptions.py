"""增加用户报告邮件订阅设置。

Revision ID: 20260822_0004
Revises: 20260820_0003
Author: Rahab
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "20260822_0004"
down_revision = "20260820_0003"
branch_labels = None
depends_on = None


PREFERENCE_COLUMNS = (
    "daily_report_enabled",
    "weekly_report_enabled",
    "monthly_report_enabled",
)


def _columns(table_name: str) -> set[str]:
    inspector = inspect(op.get_bind())
    if table_name not in inspector.get_table_names():
        return set()
    return {column["name"] for column in inspector.get_columns(table_name)}


def upgrade() -> None:
    """为既有用户开启三类报告邮件，后续可由用户自行关闭。"""
    columns = _columns("users")
    if not columns:
        return
    with op.batch_alter_table("users") as batch_op:
        for column_name in PREFERENCE_COLUMNS:
            if column_name not in columns:
                batch_op.add_column(sa.Column(
                    column_name,
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.true(),
                ))


def downgrade() -> None:
    """删除订阅设置，不影响用户和报告业务数据。"""
    columns = _columns("users")
    if not columns:
        return
    with op.batch_alter_table("users") as batch_op:
        for column_name in reversed(PREFERENCE_COLUMNS):
            if column_name in columns:
                batch_op.drop_column(column_name)
