"""单机启动前的数据库结构升级。

Author: Rahab
"""

from pathlib import Path

from alembic import command
from alembic.config import Config

from app.config import alembic_option_value, settings


def upgrade_database(*, database_url: str | None = None) -> None:
    """升级到当前 Alembic 版本；失败时阻止应用带旧结构启动。"""
    backend_dir = Path(__file__).resolve().parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    config.set_main_option(
        "sqlalchemy.url",
        alembic_option_value(database_url or settings.database_url_sync),
    )
    command.upgrade(config, "head")
