"""安排近期高互动帖子重新执行舆情分析。

Revision ID: 20260831_0006
Revises: 20260828_0005
Author: Rahab
"""

from datetime import datetime, timedelta

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "20260831_0006"
down_revision = "20260828_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """仅清空需要复核的分析时间，不删除或改写帖子与旧结论。"""
    bind = op.get_bind()
    inspector = inspect(bind)
    if "posts" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("posts")}
    if "ai_analyzed_at" not in columns:
        return

    thresholds = {
        "commentsum": 6,
        "sharenum": 4,
        "hot": 1200,
    }
    attention_conditions = [
        f"COALESCE({column}, 0) >= :{column}_threshold"
        for column in thresholds
        if column in columns
    ]
    if not attention_conditions:
        return

    filters = [f"({' OR '.join(attention_conditions)})"]
    params = {
        f"{column}_threshold": threshold
        for column, threshold in thresholds.items()
        if column in columns
    }
    if "createtime" in columns:
        filters.append("createtime >= :cutoff")
        params["cutoff"] = datetime.now() - timedelta(days=21)
    if "is_deleted" in columns:
        filters.append("COALESCE(is_deleted, 0) = 0")

    bind.execute(
        sa.text(
            "UPDATE posts SET ai_analyzed_at = NULL WHERE "
            + " AND ".join(filters)
        ),
        params,
    )


def downgrade() -> None:
    """数据调度迁移不可逆；旧分析结果字段本身仍被保留。"""
    return
