"""Alembic 迁移运行环境。

Author: Rahab
"""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.config import alembic_option_value, settings
from app.database import Base

# 注册全部模型，供空库初始化和后续自动生成迁移使用。
import app.models.alert  # noqa: F401, E402
import app.models.audit  # noqa: F401, E402
import app.models.monitor  # noqa: F401, E402
import app.models.post  # noqa: F401, E402
import app.models.system  # noqa: F401, E402
import app.models.user  # noqa: F401, E402

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

if not config.get_main_option("sqlalchemy.url"):
    config.set_main_option(
        "sqlalchemy.url",
        alembic_option_value(settings.database_url_sync),
    )

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """以 SQL 输出模式运行迁移。"""
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """连接目标数据库并运行迁移。"""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            render_as_batch=connection.dialect.name == "sqlite",
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
