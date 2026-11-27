"""保存独立的风险分类置信度。

Author: Rahab
"""

from alembic import op
import sqlalchemy as sa

revision = "20261127_0008"
down_revision = "20260831_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "posts" in inspector.get_table_names() and "risk_confidence" not in {
        column["name"] for column in inspector.get_columns("posts")
    }:
        op.add_column("posts", sa.Column("risk_confidence", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("posts", "risk_confidence")
