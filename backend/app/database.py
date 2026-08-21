"""
数据库连接管理 (异步 SQLAlchemy 2.0)。
Author: Rahab
"""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import settings

engine = create_async_engine(
    settings.database_url,
    pool_size=10,
    max_overflow=20,
    pool_recycle=3600,
    echo=False,
)

async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    """所有 ORM 模型的基类。"""
    pass


async def get_db() -> AsyncSession:
    """FastAPI 依赖注入: 为每个请求提供数据库会话。"""
    async with async_session_factory() as session:
        try:
            yield session
        finally:
            await session.close()


async def init_db():
    """创建所有表 (开发环境使用，生产环境用 Alembic 迁移)。"""
    # 注册所有模型到 Base.metadata
    import app.models.post  # noqa: F401
    import app.models.alert  # noqa: F401
    import app.models.system  # noqa: F401
    import app.models.user  # noqa: F401
    import app.models.audit  # noqa: F401
    import app.models.monitor  # noqa: F401
    import app.models.event  # noqa: F401
    import app.models.event_alert  # noqa: F401

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
