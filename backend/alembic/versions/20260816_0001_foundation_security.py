"""建立安全与工程底座。

Revision ID: 20260816_0001
Revises: None
Create Date: 2026-08-16

Author: Rahab
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

from app.services.auth_tokens import digest_token, token_preview

from app.database import Base

# 空库需要完整注册当前模型后一次建表。
import app.models.alert  # noqa: F401, E402
import app.models.audit  # noqa: F401, E402
import app.models.event  # noqa: F401, E402
import app.models.event_alert  # noqa: F401, E402
import app.models.monitor  # noqa: F401, E402
import app.models.post  # noqa: F401, E402
import app.models.system  # noqa: F401, E402
import app.models.user  # noqa: F401, E402

revision: str = "20260816_0001"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """创建空库；已有数据库的兼容升级在同一版本中增量完成。"""
    bind = op.get_bind()
    inspector = inspect(bind)
    if "users" not in inspector.get_table_names():
        Base.metadata.create_all(bind=bind)
        return

    columns = {column["name"] for column in inspector.get_columns("users")}
    if "token_hash" not in columns:
        op.add_column("users", sa.Column("token_hash", sa.String(64), nullable=True))
    if "token_prefix" not in columns:
        op.add_column("users", sa.Column("token_prefix", sa.String(16), nullable=True))

    rows = bind.execute(
        sa.text("SELECT id, token FROM users WHERE token IS NOT NULL")
    ).mappings()
    for row in rows:
        bind.execute(
            sa.text("""
                UPDATE users
                SET token_hash = :token_hash,
                    token_prefix = :token_prefix
                WHERE id = :user_id
            """),
            {
                "token_hash": digest_token(row["token"]),
                "token_prefix": token_preview(row["token"]),
                "user_id": row["id"],
            },
        )

    index_names = {index["name"] for index in inspect(bind).get_indexes("users")}
    if "ix_users_token_hash" not in index_names:
        op.create_index(
            "ix_users_token_hash",
            "users",
            ["token_hash"],
            unique=True,
        )

    with op.batch_alter_table("users") as batch_op:
        batch_op.alter_column(
            "token",
            existing_type=sa.String(64),
            nullable=True,
        )

    bind.execute(sa.text("UPDATE users SET token = NULL WHERE token IS NOT NULL"))

    table_names = set(inspect(bind).get_table_names())
    if "posts" in table_names:
        post_columns = {
            column["name"] for column in inspect(bind).get_columns("posts")
        }
        if "remote_comment_count" not in post_columns:
            op.add_column(
                "posts",
                sa.Column("remote_comment_count", sa.Integer(), nullable=True),
            )
        if "comments_last_checked_at" not in post_columns:
            op.add_column(
                "posts",
                sa.Column("comments_last_checked_at", sa.DateTime(), nullable=True),
            )
        if "comments_last_reconciled_at" not in post_columns:
            op.add_column(
                "posts",
                sa.Column("comments_last_reconciled_at", sa.DateTime(), nullable=True),
            )

    if "rule_match_records" in table_names:
        constraints = {
            item["name"]
            for item in inspect(bind).get_unique_constraints("rule_match_records")
        }
        if "uq_rule_match_post" not in constraints:
            bind.execute(sa.text("""
                DELETE FROM rule_match_records
                WHERE post_id IS NOT NULL
                  AND id NOT IN (
                      SELECT keep_id FROM (
                          SELECT MIN(id) AS keep_id
                          FROM rule_match_records
                          WHERE post_id IS NOT NULL
                          GROUP BY rule_id, post_id
                      ) AS deduplicated
                  )
            """))
            if bind.dialect.name == "sqlite":
                with op.batch_alter_table("rule_match_records") as batch_op:
                    batch_op.create_unique_constraint(
                        "uq_rule_match_post",
                        ["rule_id", "post_id"],
                    )
            else:
                op.create_unique_constraint(
                    "uq_rule_match_post",
                    "rule_match_records",
                    ["rule_id", "post_id"],
                )

    # 旧库可能只包含部分表；补建缺失表，但不修改已有表的数据。
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    """首个基线版本不自动删除业务数据。"""
    return None
