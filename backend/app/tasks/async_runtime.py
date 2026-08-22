"""Celery 同步任务调用异步业务逻辑的统一入口。

Author: Rahab
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import TypeVar

from app.database import engine


ResultT = TypeVar("ResultT")
logger = logging.getLogger(__name__)


def run_async_task(factory: Callable[[], Awaitable[ResultT]]) -> ResultT:
    """运行异步任务，并在关闭事件循环前释放数据库连接池。"""
    async def run_and_dispose() -> ResultT:
        try:
            result = await factory()
        except BaseException:
            try:
                await engine.dispose()
            except Exception:
                logger.exception("Celery 异步任务失败后，数据库连接池释放失败")
            raise

        await engine.dispose()
        return result

    return asyncio.run(run_and_dispose())
