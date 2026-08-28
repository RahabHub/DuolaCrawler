"""
FastAPI 应用入口。
启动时升级数据库结构并初始化必要数据；周期任务由 Celery Worker 与 Beat 执行。
Author: Rahab
"""

import logging
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import Cookie, Depends, FastAPI, Header, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from app.config import settings
from app.database import get_db, init_db, async_session_factory

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """应用生命周期：初始化数据库并写入必要的种子数据。"""
    from app.services.startup import upgrade_database

    logger.info("检查数据库结构版本...")
    await asyncio.to_thread(upgrade_database)
    logger.info("初始化数据库表...")
    await init_db()

    from app.services.alert_engine import seed_default_rules
    from app.api.routes.users import seed_admin
    async with async_session_factory() as db:
        await seed_default_rules(db)
        await seed_admin(db)

    logger.info("应用初始化完成，周期任务由 Celery Worker 与 Beat 执行")

    yield

    logger.info("应用已关闭")


app = FastAPI(
    title="哆啦校圈舆情监测系统",
    description="信息科学学院专用舆情监测与智能分析平台",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(dict.fromkeys([
        settings.FRONTEND_BASE_URL,
        "http://localhost:5173",
        "http://localhost:3000",
    ])),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-Auth-Token"],
)


@app.middleware("http")
async def add_security_headers(request, call_next):
    """为 API 和本地静态资源添加统一的浏览器安全边界。"""
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = (
        "camera=(), microphone=(), geolocation=(), payment=()"
    )
    response.headers["Content-Security-Policy"] = (
        "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    )
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    if settings.AUTH_COOKIE_SECURE:
        response.headers["Strict-Transport-Security"] = (
            "max-age=63072000; includeSubDomains"
        )
    return response

# 静态文件: 本地图片
static_dir = Path(__file__).parent.parent / "static"
static_dir.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

# 注册路由
from app.api.routes.posts import router as posts_router  # noqa: E402
from app.api.routes.dashboard import router as dashboard_router  # noqa: E402
from app.api.routes.alerts import router as alerts_router  # noqa: E402
from app.api.routes.agent import router as agent_router  # noqa: E402
from app.api.routes.reports import router as reports_router  # noqa: E402
from app.api.routes.users import (  # noqa: E402
    get_current_user,
    router as users_router,
    seed_admin,
)
from app.api.routes.search import router as search_router  # noqa: E402
from app.api.routes.rules import router as rules_router  # noqa: E402
from app.api.routes.events import router as events_router  # noqa: E402
from app.api.routes.event_alerts import router as event_alerts_router  # noqa: E402

app.include_router(posts_router)
app.include_router(dashboard_router)
app.include_router(alerts_router)
app.include_router(agent_router)
app.include_router(reports_router)
app.include_router(users_router)
app.include_router(search_router)
app.include_router(rules_router)
app.include_router(events_router)
app.include_router(event_alerts_router)


@app.get("/api/health")
async def health_check():
    return {"status": "ok", "time": datetime.now().isoformat(), "version": "0.1.0"}


@app.get("/api/stats")
async def quick_stats(
    _current_user = Depends(get_current_user),
    db = Depends(get_db),
):
    from sqlalchemy import text

    total = await db.execute(text("SELECT COUNT(*) FROM posts"))
    xinke = await db.execute(
        text("SELECT COUNT(*) FROM posts WHERE is_xinke_relevant = 1")
    )
    alerts = await db.execute(
        text("SELECT COUNT(*) FROM alerts WHERE status = 'new'")
    )
    last = await db.execute(
        text(
            "SELECT MAX(finished_at) FROM crawl_logs "
            "WHERE status = 'success'"
        )
    )
    return {
        "total_posts": total.scalar(),
        "xinke_posts": xinke.scalar(),
        "new_alerts": alerts.scalar(),
        "last_crawl_time": str(last.scalar()) if last.scalar() else None,
    }


@app.post("/api/v1/auth/login")
async def auth_login(
    response: Response,
    x_auth_token: str | None = Header(None),
    duola_session: str | None = Cookie(None),
    current_user = Depends(get_current_user),
    db = Depends(get_db),
):
    """
    验证 X-Auth-Token，并建立 HttpOnly 浏览器会话。
    """
    current_user.updated_at = datetime.now()
    await db.commit()
    response.set_cookie(
        key="duola_session",
        value=x_auth_token or duola_session or "",
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite="strict",
        path="/",
    )

    return {
        "code": 0,
        "data": {
            "id": current_user.id,
            "nickname": current_user.nickname,
            "email": current_user.email,
            "role": current_user.role,
        },
    }


@app.post("/api/v1/auth/logout")
async def auth_logout(response: Response):
    """清理浏览器会话；令牌本身仍可由管理员按需停用。"""
    response.delete_cookie(
        "duola_session",
        path="/",
        secure=settings.AUTH_COOKIE_SECURE,
        httponly=True,
        samesite="strict",
    )
    return {"code": 0, "data": None}
