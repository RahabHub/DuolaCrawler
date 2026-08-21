"""后端测试公共夹具。

测试使用独立的内存数据库，不进入应用生命周期，避免连接真实数据库、
Redis 或上游接口。

Author: Rahab
"""

from collections.abc import AsyncIterator

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db

# 模型必须在建表前导入，确保全部表已注册到 metadata。
import app.models.alert  # noqa: F401, E402
import app.models.audit  # noqa: F401, E402
import app.models.event  # noqa: F401, E402
import app.models.event_alert  # noqa: F401, E402
import app.models.monitor  # noqa: F401, E402
import app.models.post  # noqa: F401, E402
import app.models.system  # noqa: F401, E402
import app.models.user  # noqa: F401, E402
from app.main import app  # noqa: E402


@pytest_asyncio.fixture
async def db_session() -> AsyncIterator[AsyncSession]:
    """为单个测试创建隔离数据库会话。"""
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
    )
    session_factory = async_sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async with session_factory() as session:
        yield session

    await engine.dispose()


@pytest_asyncio.fixture
async def api_client(db_session: AsyncSession) -> AsyncIterator[AsyncClient]:
    """创建使用测试数据库的 ASGI 客户端。"""

    async def override_get_db() -> AsyncIterator[AsyncSession]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    app.dependency_overrides.clear()
