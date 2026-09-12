"""安排近期被高估风险的普通信息重新分析。

Revision ID: 20260831_0007
Revises: 20260831_0006
Author: Rahab
"""

import json
from datetime import datetime, timedelta

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "20260831_0007"
down_revision = "20260831_0006"
branch_labels = None
depends_on = None


def _categories(value) -> set[str]:
    """兼容 MySQL JSON 与 SQLite 文本形式的风险类别。"""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (TypeError, ValueError, json.JSONDecodeError):
            return set()
    if not isinstance(value, (list, tuple, set)):
        return set()
    return {str(item) for item in value if item}


def upgrade() -> None:
    """仅重置普通信息的分析时间，保留既有结论供审计追溯。"""
    bind = op.get_bind()
    inspector = inspect(bind)
    if "posts" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("posts")}
    required = {
        "id", "createtime", "sentiment_label", "risk_level",
        "risk_categories", "ai_analyzed_at",
    }
    if not required.issubset(columns):
        return

    filters = [
        "createtime >= :cutoff",
        "risk_level IN ('medium', 'high')",
        "ai_analyzed_at IS NOT NULL",
    ]
    if "is_deleted" in columns:
        filters.append("COALESCE(is_deleted, 0) = 0")
    rows = bind.execute(
        sa.text(
            "SELECT id, sentiment_label, risk_categories FROM posts WHERE "
            + " AND ".join(filters)
        ),
        {"cutoff": datetime.now() - timedelta(days=30)},
    ).mappings().all()

    post_ids = []
    for row in rows:
        categories = _categories(row["risk_categories"])
        substantive = categories - {"normal", "public_opinion"}
        sentiment = str(row["sentiment_label"] or "unknown")
        if not substantive and sentiment in {"positive", "neutral", "unknown"}:
            post_ids.append(row["id"])
    if post_ids:
        bind.execute(
            sa.text(
                "UPDATE posts SET ai_analyzed_at = NULL WHERE id = :post_id"
            ),
            [{"post_id": post_id} for post_id in post_ids],
        )


def downgrade() -> None:
    """数据调度迁移不可逆；迁移没有删除或覆盖业务数据。"""
    return
