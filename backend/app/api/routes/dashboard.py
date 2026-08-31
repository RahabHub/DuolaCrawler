"""
仪表盘 API — 首页概览、实时统计、趋势数据。
Author: Rahab
"""

import logging
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Query
from redis import Redis
from sqlalchemy import select, func, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.post import HotRankingSnapshot, Post
from app.models.alert import Alert
from app.models.system import CrawlLog, HourlyTrend
from app.services.system_health import get_system_health
from app.api.routes.users import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/dashboard",
    tags=["仪表盘"],
    dependencies=[Depends(get_current_user)],
)


def _load_circuit_state():
    """读取 Redis 熔断快照；Redis 短暂不可用时健康接口仍可降级返回。"""
    from app.tasks.monitoring import get_monitoring_circuit_state

    try:
        redis_client = Redis.from_url(
            settings.celery_broker_url,
            socket_connect_timeout=1,
            socket_timeout=1,
        )
        return get_monitoring_circuit_state(redis_client)
    except Exception:
        return None


@router.get("/summary")
async def dashboard_summary(
    period: str = Query("week", description="统计周期: today / week / month"),
    db: AsyncSession = Depends(get_db),
):
    """首页概览数据: KPI 卡片 + 趋势图数据。"""
    now = datetime.now()

    # 计算时间范围
    if period == "today":
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    elif period == "week":
        start = now - timedelta(days=7)
    elif period == "month":
        start = now - timedelta(days=30)
    else:
        start = now - timedelta(days=7)

    # 统计总数
    r = await db.execute(select(func.count(Post.id)))
    total_posts = r.scalar()

    r = await db.execute(
        select(func.count(Post.id)).where(Post.createtime >= start)
    )
    period_posts = r.scalar()

    r = await db.execute(
        select(func.count(Post.id))
        .where(Post.is_xinke_relevant == True)
    )
    xinke_posts = r.scalar()

    r = await db.execute(
        select(func.count(Post.id))
        .where(Post.is_xinke_relevant == True)
        .where(Post.createtime >= start)
    )
    xinke_period = r.scalar()

    # 告警统计
    r = await db.execute(
        select(func.count(Alert.id)).where(Alert.status == "new")
    )
    new_alerts = r.scalar()

    r = await db.execute(
        select(func.count(Alert.id))
        .where(Alert.status == "new")
        .where(Alert.severity.in_(["critical", "high"]))
    )
    high_alerts = r.scalar()

    # 情感分布
    sentiment_rows = await db.execute(
        select(Post.sentiment_label, func.count(Post.id))
        .where(Post.createtime >= start)
        .group_by(Post.sentiment_label)
    )
    sentiment_dist = {row[0]: row[1] for row in sentiment_rows.all()}

    # 每日帖子趋势 (过去 7 天)
    daily_rows = await db.execute(
        text("""
            SELECT DATE(createtime) as day, COUNT(*) as cnt
            FROM posts
            WHERE createtime >= :start
            GROUP BY DATE(createtime)
            ORDER BY day
        """),
        {"start": start},
    )
    daily_trend = [
        {"date": str(row[0]), "count": row[1]}
        for row in daily_rows.all()
    ]

    # 最后爬取时间
    r = await db.execute(
        select(CrawlLog.finished_at)
        .where(CrawlLog.status == "success")
        .order_by(CrawlLog.finished_at.desc())
        .limit(1)
    )
    last_crawl = r.scalar_one_or_none()

    return {
        "code": 0,
        "data": {
            "total_posts": total_posts,
            "period_posts": period_posts,
            "xinke_posts": xinke_posts,
            "xinke_period": xinke_period,
            "new_alerts": new_alerts,
            "high_alerts": high_alerts,
            "sentiment_distribution": sentiment_dist,
            "daily_trend": daily_trend,
            "last_crawl_time": last_crawl.isoformat() if last_crawl else None,
            "period": period,
        },
    }


@router.get("/system-health")
async def system_health(db: AsyncSession = Depends(get_db)):
    """返回采集新鲜度、连续失败和熔断恢复时间。"""
    health = await get_system_health(
        db,
        circuit=_load_circuit_state(),
    )
    return {"code": 0, "data": health}


@router.get("/hot-posts")
async def hot_posts(
    limit: int = Query(10, ge=1, le=50),
    xinke_only: bool = Query(False),
    db: AsyncSession = Depends(get_db),
):
    """当前热帖排行 (按热度分降序)。"""
    stmt = select(Post).order_by(Post.hot.desc()).limit(limit)
    if xinke_only:
        stmt = stmt.where(Post.is_xinke_relevant == True)

    posts = (await db.execute(stmt)).scalars().all()

    return {
        "code": 0,
        "data": [
            {
                "id": p.id,
                "name": p.name[:120] if p.name else "",
                "nickname": p.nickname,
                "topic_name": p.topic_name,
                "hot": p.hot,
                "commentsum": p.commentsum,
                "zansum": p.zansum,
                "is_xinke_relevant": p.is_xinke_relevant,
                "risk_level": p.risk_level,
            }
            for p in posts
        ],
    }


@router.get("/hot-ranking")
async def hot_ranking(db: AsyncSession = Depends(get_db)):
    """返回上游最近一次实时热榜，而不是按本地热度重新排序。"""
    snapshot_time = await db.scalar(
        select(func.max(HotRankingSnapshot.snapshot_time)).where(
            HotRankingSnapshot.ranking_type == "realtime"
        )
    )
    if snapshot_time is None:
        return {"code": 0, "data": {"snapshot_time": None, "items": []}}

    result = await db.execute(
        select(HotRankingSnapshot, Post)
        .outerjoin(Post, Post.id == HotRankingSnapshot.post_id)
        .where(
            HotRankingSnapshot.ranking_type == "realtime",
            HotRankingSnapshot.snapshot_time == snapshot_time,
        )
        .order_by(HotRankingSnapshot.rank_position.asc())
    )
    items = []
    for snapshot, post in result.all():
        items.append({
            "rank": snapshot.rank_position,
            "post_id": post.id if post else None,
            "title": (
                post.name if post and post.name else snapshot.post_title or "未命名帖子"
            ),
            "hot_score": snapshot.hot_score,
            "commentsum": post.commentsum if post else None,
            "risk_level": post.risk_level if post else "none",
            "is_xinke_relevant": bool(post and post.is_xinke_relevant),
        })
    return {
        "code": 0,
        "data": {
            "snapshot_time": snapshot_time.isoformat(),
            "items": items,
        },
    }


@router.get("/latest-alerts")
async def latest_alerts(
    limit: int = Query(5, ge=1, le=20),
    db: AsyncSession = Depends(get_db),
):
    """最新告警列表 (供首页实时展示)。"""
    stmt = (
        select(Alert)
        .order_by(Alert.triggered_at.desc())
        .limit(limit)
    )
    alerts = (await db.execute(stmt)).scalars().all()

    return {
        "code": 0,
        "data": [
            {
                "id": a.id,
                "title": a.title,
                "severity": a.severity,
                "status": a.status,
                "triggered_at": a.triggered_at.isoformat() if a.triggered_at else None,
                "post_title": a.post.name[:100] if a.post else None,
                "post_id": a.post_id,
            }
            for a in alerts
        ],
    }


@router.get("/word-cloud")
async def word_cloud(
    days: int = Query(7, ge=1, le=30),
    limit: int = Query(60, ge=10, le=120),
    xinke_only: bool = Query(False),
    db: AsyncSession = Depends(get_db),
):
    """
    词云数据 — 用 jieba 分词后统计高频词。
    过滤单字词、纯数字/标点、停用词。
    """
    import jieba

    since = datetime.now() - timedelta(days=days)

    base_where = (Post.createtime >= since) & (Post.is_deleted == False)
    if xinke_only:
        base_where = base_where & (Post.is_xinke_relevant == True)

    r = await db.execute(select(Post.name).where(base_where).limit(500))
    texts = [row[0] for row in r.all() if row[0]]

    stopwords = {
        # ── 代词/称呼 ──
        "我", "你", "他", "她", "它", "我们", "你们", "他们", "她们",
        "自己", "别人", "人家", "大家", "有人", "某人", "任何人",
        "这个", "那个", "哪个", "这边", "那边", "这里", "那里",
        "这位", "那位", "各位", "每个人",
        # ── 判断动词 ──
        "是", "不是", "也是", "就是", "还是", "才是", "算是",
        "有", "没有", "有没有", "在", "不在",
        # ── 能愿动词 ──
        "会", "能", "可以", "要", "想", "应该", "可能", "愿意",
        "敢", "肯", "该", "得", "必须", "需要", "需要",
        # ── 趋向动词 ──
        "来", "去", "上", "下", "进", "出", "过", "回", "开", "起",
        "上来", "下来", "进来", "出来", "过来", "回来", "起来",
        "上去", "下去", "进去", "出去", "过去", "回去", "看去",
        # ── 副词 ──
        "很", "太", "更", "最", "极", "挺", "非常", "特别", "十分",
        "比较", "稍微", "有点", "不太", "不怎么",
        "都", "全", "只", "光", "就", "才", "刚", "刚刚",
        "已经", "曾经", "正在", "马上", "立刻", "忽然", "突然",
        "一直", "永远", "从来", "始终", "仍然", "还是",
        "又", "再", "还", "也", "另", "另外",
        "不", "没", "别", "勿", "莫", "休",
        "几乎", "简直", "大约", "大概", "也许", "或许",
        "可", "却", "倒", "并", "决", "绝", "偏", "明明",
        # ── 连词 ──
        "和", "与", "跟", "同", "及", "以及",
        "或者", "还是", "要么", "不是", "而是",
        "而且", "并且", "况且", "何况", "再说",
        "然后", "接着", "于是", "因此", "所以",
        "不过", "只是", "可是", "然而", "但是", "虽然", "尽管",
        # ── 介词 ──
        "把", "被", "让", "叫", "给", "替", "为",
        "对", "对于", "关于", "至于", "跟", "和", "与",
        "在", "从", "到", "由", "向", "朝", "往",
        "按照", "根据", "通过", "经过", "由于", "为了",
        # ── 助词/语气 ──
        "的", "地", "得", "所", "之",
        "了", "着", "过", "呢", "吗", "吧", "啊", "呀", "嘛",
        "而已", "罢了", "的话", "似的", "一般",
        # ── 数量/时间 ──
        "一", "二", "三", "四", "五", "六", "七", "八", "九", "十",
        "百", "千", "万", "亿", "第", "几", "多少", "很多", "一些",
        "年", "月", "日", "时", "分", "秒", "点", "号",
        "今天", "昨天", "明天", "前天", "后天", "每天", "天天",
        "今年", "去年", "明年", "这个月", "上个月", "下个月",
        "现在", "刚才", "以前", "以后", "之前", "之后", "当时",
        "最近", "近来", "平时", "以前", "以往", "将来", "未来",
        "上午", "下午", "晚上", "早上", "中午", "半夜",
        "周", "星期", "周一", "周二", "周三", "周四", "周五", "周末",
        # ── 方位 ──
        "前面", "后面", "上面", "下面", "里面", "外面",
        "左边", "右边", "旁边", "中间", "对面", "附近",
        # ── 疑问词 ──
        "什么", "怎么", "怎样", "怎么样", "为什么", "干嘛",
        "哪儿", "哪里", "哪个", "哪些", "谁", "什么时候", "多少",
        "请问", "想问", "问一下", "求问", "求教", "求助",
        "有没有人", "有没有", "会不会", "能不能", "可不可以",
        # ── 口语废话 ──
        "觉得", "感觉", "认为", "以为", "知道", "了解", "明白",
        "看到", "看见", "听到", "听说", "据说",
        "说一下", "讲一下", "问一下", "问一问",
        "事情", "东西", "问题", "情况", "方面", "原因",
        "帮忙", "推荐", "建议", "介绍", "分享一下",
        "请问", "谢谢", "请问", "麻烦", "不好意思",
        "同学", "朋友", "小伙伴", "哥们", "姐妹",
        "放假", "开学", "上课", "下课", "考试",
        "真的", "确实", "实在", "简直", "明明",
        "一起", "一块", "共同", "互相", "互相",
        "过来", "过去", "出来", "进去", "起来", "下来",
        "请勿", "禁止", "不要", "别去", "要么",
        "啊啊", "啊啊啊", "哈哈哈哈", "呜呜", "卧槽", "牛逼",
        "233", "666", "呵呵", "哈哈",
        # ── 官方/运营词 ──
        "官方", "公告", "通知", "发布", "置顶",
    }

    word_freq: dict[str, int] = {}
    for text in texts:
        text = text.strip()
        words = jieba.cut(text)
        for w in words:
            w = w.strip()
            if len(w) < 2:
                continue
            if w in stopwords:
                continue
            # 过滤纯标点/数字
            if all(c in "，。！？、；：""''（）…—·,./?!;:()[]{}<>0123456789" for c in w):
                continue
            word_freq[w] = word_freq.get(w, 0) + 1

    sorted_words = sorted(word_freq.items(), key=lambda x: x[1], reverse=True)[:limit]
    if not sorted_words:
        return {"code": 0, "data": []}

    # LLM 语义过滤
    filtered = await _llm_filter_words(sorted_words)
    if not filtered:
        return {"code": 0, "data": []}

    max_freq = filtered[0][1]
    return {
        "code": 0,
        "data": [
            {"word": w, "count": c, "weight": round(c / max_freq, 2)}
            for w, c in filtered
        ],
    }


import hashlib
import json as _json
import time as _time

_llm_word_cache: dict[str, list[tuple[str, int]]] = {}
_llm_cache_time: dict[str, float] = {}


async def _llm_filter_words(
    words: list[tuple[str, int]],
) -> list[tuple[str, int]]:
    """用 LLM 过滤无意义词。结果缓存 1 小时。"""
    cache_key = hashlib.sha256(
        _json.dumps([w for w, _ in words[:40]], ensure_ascii=False).encode()
    ).hexdigest()

    now = _time.time()
    if cache_key in _llm_word_cache and (now - _llm_cache_time.get(cache_key, 0)) < 3600:
        return _llm_word_cache[cache_key]

    from app.services.llm import _chat

    word_list = [w for w, _ in words[:60]]
    prompt = f"""从校园论坛高频词中挑出有实质意义的词。

保留: 具体事物(水果店/快递/打印店/图书馆)、专业术语(数据结构/算法)、课程名、地点、明确动作(吐槽/推荐)
去掉: 泛指代词(同学/学校/有人)、无指向时间(最近/今天/放假)、程度词(特别/超级)、通用动词(需要/觉得/看到)

输入: {_json.dumps(word_list, ensure_ascii=False)}

只返回JSON数组: ["词1","词2"]"""

    try:
        raw = _chat(
            system_prompt="只返回JSON数组，不要解释。",
            user_message=prompt,
            max_tokens=400,
            temperature=0.0,
        )
        raw = raw.strip().strip("```json").strip("```").strip()
        keep_words = _json.loads(raw)
        if isinstance(keep_words, list):
            keep_set = set(keep_words)
            filtered = [(w, c) for w, c in words if w in keep_set]
            _llm_word_cache[cache_key] = filtered
            _llm_cache_time[cache_key] = now
            return filtered
    except Exception as exc:
        logger.debug("高频词智能过滤失败，使用原始结果: %s", exc)

    return words  # 降级: 返回原始数据
