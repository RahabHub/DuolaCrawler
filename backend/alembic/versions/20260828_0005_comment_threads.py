"""保存评论串关系并支持历史数据自动续扫。

Revision ID: 20260828_0005
Revises: 20260822_0004
Author: Rahab
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "20260828_0005"
down_revision = "20260822_0004"
branch_labels = None
depends_on = None


def _columns(table_name: str) -> set[str]:
    inspector = inspect(op.get_bind())
    if table_name not in inspector.get_table_names():
        return set()
    return {column["name"] for column in inspector.get_columns(table_name)}


def upgrade() -> None:
    """增量增加评论关系与补齐进度字段，不改写已有评论。"""
    post_columns = _columns("posts")
    if post_columns:
        with op.batch_alter_table("posts") as batch_op:
            if "comment_structure_cursor" not in post_columns:
                batch_op.add_column(sa.Column(
                    "comment_structure_cursor",
                    sa.Integer(),
                    nullable=False,
                    server_default="0",
                ))
            if "comment_structure_synced_at" not in post_columns:
                batch_op.add_column(sa.Column(
                    "comment_structure_synced_at",
                    sa.DateTime(),
                    nullable=True,
                ))

    comment_columns = _columns("comments")
    if not comment_columns:
        return
    with op.batch_alter_table("comments") as batch_op:
        if "root_comment_id" not in comment_columns:
            batch_op.add_column(sa.Column(
                "root_comment_id",
                sa.Integer(),
                nullable=True,
            ))
        if "reply_to_user_id" not in comment_columns:
            batch_op.add_column(sa.Column(
                "reply_to_user_id",
                sa.Integer(),
                nullable=True,
            ))
        if "reply_to_username" not in comment_columns:
            batch_op.add_column(sa.Column(
                "reply_to_username",
                sa.String(length=100),
                nullable=True,
            ))

    index_names = {
        index["name"] for index in inspect(op.get_bind()).get_indexes("comments")
    }
    if "idx_comments_thread" not in index_names:
        op.create_index(
            "idx_comments_thread",
            "comments",
            ["post_id", "root_comment_id"],
        )


def downgrade() -> None:
    """移除评论关系字段，保留帖子和评论主体数据。"""
    comment_columns = _columns("comments")
    if comment_columns:
        index_names = {
            index["name"]
            for index in inspect(op.get_bind()).get_indexes("comments")
        }
        if "idx_comments_thread" in index_names:
            op.drop_index("idx_comments_thread", table_name="comments")
        with op.batch_alter_table("comments") as batch_op:
            for column_name in (
                "reply_to_username",
                "reply_to_user_id",
                "root_comment_id",
            ):
                if column_name in comment_columns:
                    batch_op.drop_column(column_name)

    post_columns = _columns("posts")
    if post_columns:
        with op.batch_alter_table("posts") as batch_op:
            for column_name in (
                "comment_structure_synced_at",
                "comment_structure_cursor",
            ):
                if column_name in post_columns:
                    batch_op.drop_column(column_name)
