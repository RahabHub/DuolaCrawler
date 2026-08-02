"""
FastAPI 应用入口。
启动时初始化数据库表，注册定时爬虫任务。
爬取间隔动态调整: 白天(7:00-24:00)约5分钟, 夜间约30分钟, ±2分钟随机抖动。
Author: Rahab
"""

import logging
import random
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.cron import CronTrigger

from app.config import settings
from app.database import init_db, async_session_factory
from app.services.crawler import run_crawl_cycle

logger = logging.getLogger(__name__)
scheduler = AsyncIOScheduler()


def _get_next_interval() -> int:
    """
    根据当前时间计算下次爬取间隔 (秒)。
    白天 7:00-24:00: 基础 5 分钟, 夜间 0:00-7:00: 基础 30 分钟。
    ±2 分钟随机抖动，避免机械规律。
    最短不小于 60 秒。
    """
    hour = datetime.now().hour
    base_seconds = 5 * 60 if 7 <= hour < 24 else 30 * 60
    jitter = random.randint(-120, 120)
    return max(60, base_seconds + jitter)


async def _crawl_job():
    """
    定时爬取任务。流程:
    1. 爬取 → 2. AI 分析 → 3. 告警评估 → 4. 邮件通知
    执行完毕后自动计算下次执行时间并重新调度。
    """
    async with async_session_factory() as db:
        # 第一步: 爬取
        logger.info("开始定时爬取...")
        result = await run_crawl_cycle(db)
        logger.info(
            f"爬取完成: 新增 {result['posts_new']} 帖, "
            f"更新 {result['posts_updated']} 帖, "
            f"热榜 {result['hot_snapshots']} 条"
        )

        # 第二步: AI 分析
        if result.get("posts_new", 0) > 0 or result.get("posts_updated", 0) > 0:
            from app.services.sentiment import analyze_unprocessed_posts
            try:
                analyzed = await analyze_unprocessed_posts(db, batch_size=20)
                logger.info(f"AI 分析完成: {analyzed} 条")
            except Exception as e:
                logger.error(f"AI 分析失败: {e}")

        # 第三步: 告警评估
        from app.services.alert_engine import evaluate_post_risk, send_alert_emails
        from sqlalchemy import select as sa_select
        from app.models.post import Post

        triggered_alerts = []
        try:
            r = await db.execute(
                sa_select(Post)
                .where(Post.ai_analyzed_at.isnot(None))
                .order_by(Post.ai_analyzed_at.desc())
                .limit(50)
            )
            for post in r.scalars().all():
                triggered_alerts.extend(await evaluate_post_risk(db, post))
            if triggered_alerts:
                logger.info(f"触发 {len(triggered_alerts)} 条告警")
        except Exception as e:
            logger.error(f"告警评估失败: {e}")

        # 第四步: 邮件通知
        if triggered_alerts:
            critical_high = [a for a in triggered_alerts if a.severity in ("critical", "high")]
            if critical_high:
                try:
                    sent = await send_alert_emails(db, critical_high)
                    logger.info(f"告警邮件已发送: {sent} 封")
                except Exception as e:
                    logger.error(f"邮件发送失败: {e}")

        if result.get("error"):
            logger.error(f"爬取出错: {result['error']}")

    # 重新调度下次执行
    next_interval = _get_next_interval()
    next_run = datetime.now() + timedelta(seconds=next_interval)
    scheduler.add_job(
        _crawl_job,
        trigger=DateTrigger(run_date=next_run),
        id="crawl_posts",
        name="定时爬取帖子",
        replace_existing=True,
    )
    logger.info(
        f"下次爬取: {next_run.strftime('%H:%M:%S')} "
        f"(间隔 {next_interval // 60}分{next_interval % 60}秒)"
    )


async def _report_job(report_type: str):
    """定时生成报告并邮件通知用户。"""
    from app.services.reports import generate_report
    from app.services.email import send_email
    from app.models.user import User
    from sqlalchemy import select as sa_select

    async with async_session_factory() as db:
        try:
            label = "周报" if report_type == "weekly" else "月报"
            logger.info(f"开始生成{label}...")
            report = await generate_report(db, report_type)
            logger.info(f"{label}已生成: {report.title}")

            r = await db.execute(
                sa_select(User).where(
                    User.email.isnot(None), User.email != "", User.is_active == True
                )
            )
            users = r.scalars().all()
            for u in users:
                await send_email(
                    to_email=u.email,
                    subject=f"[哆啦舆情] {report.title}",
                    body_html=f"""
                    <h2>{report.title}</h2>
                    <p><strong>摘要:</strong> {report.summary}</p>
                    <p>完整报告请登录系统下载 Word 或 PDF。</p>
                    <p style="color:#999;font-size:12px;">哆啦校圈舆情监测系统 · 自动发送</p>
                    """,
                )
            logger.info(f"{label}通知已发送给 {len(users)} 位用户")
        except Exception as e:
            logger.error(f"{label}生成失败: {e}")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """应用生命周期: 初始化 → 种子规则 → 启动调度 → 首次爬取。"""
    logger.info("初始化数据库表...")
    await init_db()

    from app.services.alert_engine import seed_default_rules
    from app.api.routes.users import seed_admin
    async with async_session_factory() as db:
        await seed_default_rules(db)
        await seed_admin(db)

    first_run = datetime.now() + timedelta(seconds=3)
    scheduler.add_job(
        _crawl_job,
        trigger=DateTrigger(run_date=first_run),
        id="crawl_posts",
        name="定时爬取帖子",
    )

    # 周报: 每周一 08:00
    scheduler.add_job(
        _report_job,
        trigger=CronTrigger(day_of_week="mon", hour=8, minute=0),
        args=["weekly"],
        id="weekly_report",
        name="周报生成",
    )

    # 月报: 每月1日 08:00
    scheduler.add_job(
        _report_job,
        trigger=CronTrigger(day=1, hour=8, minute=0),
        args=["monthly"],
        id="monthly_report",
        name="月报生成",
    )

    scheduler.start()
    logger.info("动态爬虫调度已启动 (白天~5分钟, 夜间~30分钟, ±2分钟抖动)")
    logger.info("报告调度: 周报 每周一08:00, 月报 每月1日08:00")

    yield

    scheduler.shutdown()
    logger.info("应用已关闭")


app = FastAPI(
    title="哆啦校圈舆情监测系统",
    description="信息科学学院专用舆情监测与智能分析平台",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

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
from app.api.routes.users import router as users_router, seed_admin  # noqa: E402
from app.api.routes.search import router as search_router  # noqa: E402
from app.api.routes.rules import router as rules_router  # noqa: E402

app.include_router(posts_router)
app.include_router(dashboard_router)
app.include_router(alerts_router)
app.include_router(agent_router)
app.include_router(reports_router)
app.include_router(users_router)
app.include_router(search_router)
app.include_router(rules_router)


@app.get("/api/health")
async def health_check():
    return {"status": "ok", "time": datetime.now().isoformat(), "version": "0.1.0"}


@app.get("/api/stats")
async def quick_stats():
    from sqlalchemy import text
    async with async_session_factory() as db:
        total = await db.execute(text("SELECT COUNT(*) FROM posts"))
        xinke = await db.execute(text("SELECT COUNT(*) FROM posts WHERE is_xinke_relevant = 1"))
        alerts = await db.execute(text("SELECT COUNT(*) FROM alerts WHERE status = 'new'"))
        last = await db.execute(text("SELECT MAX(finished_at) FROM crawl_logs WHERE status = 'success'"))
        return {
            "total_posts": total.scalar(),
            "xinke_posts": xinke.scalar(),
            "new_alerts": alerts.scalar(),
            "last_crawl_time": str(last.scalar()) if last.scalar() else None,
        }


@app.post("/api/v1/auth/login")
async def auth_login(x_auth_token: str = Header(...)):
    """
    登录 — 唯一不需要认证的接口。
    提交 X-Auth-Token，验证有效后返回用户信息。
    """
    from app.models.user import User
    from sqlalchemy import select
    async with async_session_factory() as db:
        r = await db.execute(
            select(User).where(User.token == x_auth_token, User.is_active == True)
        )
        user = r.scalar_one_or_none()
        if not user:
            raise HTTPException(401, "无效的认证凭证")

        # 更新最后登录时间
        user.updated_at = datetime.now()
        await db.commit()

        return {
            "code": 0,
            "data": {
                "id": user.id,
                "nickname": user.nickname,
                "email": user.email,
                "role": user.role,
            },
        }
