"""
爬虫服务 — 封装 duola_crawler.py 的 API 调用，负责:
- 定时拉取帖子列表、详情、评论、热榜
- 去重 (已有 ID 仅更新计数，新 ID 插入)
- 解密帖子正文
- 判断信科院相关性
- 写入数据库
Author: Rahab
"""

import logging
import re
from datetime import datetime
from typing import Optional

import requests
from sqlalchemy import select, update, exists, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.post import Post, Comment, Topic, HotRankingSnapshot
from app.models.system import CrawlLog
from app.utils.decrypt import decrypt_post_name
from app.utils.keywords import ALL_XINKE_KEYWORDS, STRONG_XINKE_KEYWORDS, AMBIGUOUS_KEYWORDS

logger = logging.getLogger(__name__)

# ============================================================
# API 端点
# ============================================================
BASE_ALI = "https://alipro.dolacc.cn"
BASE_CDN = "https://cdn3.dolacc.com"
BASE_WM = "https://wm.dolacc.com"

HEADERS = {
    "x-token": "x-token",
    "Content-Type": "application/json; charset=UTF-8",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/126.0.0.0 Safari/537.36 "
        "MicroMessenger/7.0.20.1781(0x6700143B) NetType/WIFI "
        "MiniProgramEnv/Windows WindowsWechat/WMPF "
        "WindowsWechat(0x63090a13)XWEB/14057"
    ),
}


def _dt_from_timestamp(ts: int | float) -> datetime:
    """微信小程序时间戳转 datetime (秒或毫秒)。"""
    if ts > 1e12:
        ts = ts / 1000.0
    return datetime.fromtimestamp(ts)


def _check_xinke_relevance(text: str) -> tuple[bool, list[str]]:
    """
    检查文本是否与信息科学学院相关。
    两层匹配:
    1. 强匹配 — 命中学院名/专业名/CS特有课程 → 直接标记信科院
    2. 弱匹配 — 命中教务/排课/活动等泛关键词 → 需同时命中强匹配才标记
    返回 (是否相关, 命中的关键词列表)。
    """
    text_lower = text.lower()
    matched_strong = [kw for kw in STRONG_XINKE_KEYWORDS if kw.lower() in text_lower]
    matched_ambiguous = [kw for kw in AMBIGUOUS_KEYWORDS if kw.lower() in text_lower]

    if matched_strong:
        return True, matched_strong + matched_ambiguous

    # 仅弱匹配: 需要至少 2 个泛关键词同时命中
    if len(matched_ambiguous) >= 2:
        return True, matched_ambiguous

    return False, []


async def _log_crawl(
    db: AsyncSession,
    crawl_type: str,
    status: str = "running",
    **kwargs,
) -> CrawlLog:
    """创建爬取日志记录。"""
    log = CrawlLog(
        crawl_type=crawl_type,
        status=status,
        started_at=kwargs.get("started_at", datetime.now()),
        finished_at=kwargs.get("finished_at"),
        items_processed=kwargs.get("items_processed", 0),
        items_new=kwargs.get("items_new", 0),
        items_updated=kwargs.get("items_updated", 0),
        error_message=kwargs.get("error_message"),
    )
    db.add(log)
    await db.commit()
    return log


# ============================================================
# 核心爬取方法
# ============================================================

async def crawl_posts(
    db: AsyncSession,
    page_size: int = 20,
    max_pages: int = 5,
) -> tuple[int, int]:
    """
    增量爬取帖子列表。
    翻页直到遇到已存在的帖子 ID 或达到最大页数。
    返回 (新帖数, 更新帖数)。
    """
    new_count = 0
    updated_count = 0
    all_new_raw: list[dict] = []  # 记录本轮新增帖子的原始数据，供后续评论抓取
    lastindex = -1

    # 获取首页 freshkey
    fk_url = f"{BASE_WM}/user/getHomeFreshkey"
    fk_resp = requests.get(fk_url, headers=HEADERS, params={
        "toId": 0, "scId": settings.SCHOOL_ID,
        "pageSize": page_size, "lastindex": -1, "keyword": "",
    }, timeout=30)
    fk_resp.raise_for_status()
    fresh_key = fk_resp.json()["data"]["freshKey"]

    for page in range(max_pages):
        # 拉帖子列表
        posts_url = f"{BASE_CDN}/index.php/api/Wxpostv2/getPostsCdnpw"
        resp = requests.get(posts_url, headers=HEADERS, params={
            "toId": 0, "scId": settings.SCHOOL_ID,
            "pageSize": page_size, "lastindex": lastindex,
            "keyword": "", "freshKey": fresh_key,
        }, timeout=30)
        resp.raise_for_status()
        data = resp.json()

        posts = data.get("data", {}).get("posts", [])
        if not posts:
            break

        for raw in posts:
            post_id = raw["id"]

            # 检查是否已存在
            stmt = select(Post.id).where(Post.id == post_id)
            result = await db.execute(stmt)
            existing = result.scalar_one_or_none()

            if existing:
                # 更新计数和热度
                old_commentsum = (
                    (await db.execute(select(Post.commentsum).where(Post.id == post_id)))
                    .scalar_one_or_none()
                ) or 0
                new_commentsum = raw.get("commentsum", 0)

                await db.execute(
                    update(Post)
                    .where(Post.id == post_id)
                    .values(
                        commentsum=new_commentsum,
                        zansum=raw.get("zansum", 0),
                        sharenum=raw.get("sharenum", 0),
                        hot=raw.get("hot", 0),
                        last_updated_at=datetime.now(),
                    )
                )

                # 如果评论数增长，增量抓取新评论
                if new_commentsum > old_commentsum:
                    try:
                        new_comment_count = await _fetch_new_comments(db, post_id)
                        if new_comment_count > 0:
                            logger.debug(f"帖子 {post_id}: 新增 {new_comment_count} 条评论")
                    except Exception as e:
                        logger.warning(f"帖子 {post_id} 评论抓取失败: {e}")

                updated_count += 1
            else:
                # 解密正文
                try:
                    decrypted_name = decrypt_post_name(raw.get("name", ""))
                except Exception:
                    decrypted_name = "[解密失败]"

                # 判断信科院相关性
                is_relevant, matched_kw = _check_xinke_relevance(decrypted_name)

                # 提取用户信息
                user = raw.get("user") or {}

                # 跳过广告账号
                nickname = user.get("nickname", "")
                if nickname == "热搜助手":
                    continue
                topic = raw.get("topic") or {}

                # 提取图片
                images_str = raw.get("myimages", "")
                images = [u for u in images_str.split(",") if u.strip()] if images_str else []
                # 下载图片到本地
                local_imgs = []
                if images:
                    from app.services.images import download_post_images
                    local_imgs = download_post_images(images)

                post = Post(
                    id=post_id,
                    user_id=raw.get("user_id", 0),
                    name=decrypted_name,
                    topic_id=topic.get("id") if topic else None,
                    topic_name=topic.get("name") if topic else None,
                    createtime=_dt_from_timestamp(raw.get("createtime", 0)),
                    updatetime=_dt_from_timestamp(raw["updatetime"]) if raw.get("updatetime") else None,
                    hot=raw.get("hot", 0),
                    commentsum=raw.get("commentsum", 0),
                    zansum=raw.get("zansum", 0),
                    sharenum=raw.get("sharenum", 0),
                    nickname=user.get("nickname"),
                    avatar_url=user.get("avatar"),
                    user_level=user.get("level", 0),
                    user_gender=user.get("gender", 0),
                    images=images if images else None,
                    local_images=local_imgs if local_imgs else None,
                    is_xinke_relevant=is_relevant,
                    xinke_match_keywords=matched_kw if matched_kw else None,
                    xinke_match_method="keyword" if is_relevant else None,
                )
                db.add(post)
                all_new_raw.append(raw)
                new_count += 1

    # 批量提交新帖子
    await db.commit()

    # 为新帖子抓取评论 (帖子列表 API 不含评论，需单独拉取)
    for raw in all_new_raw:
        post_id = raw["id"]
        commentsum = raw.get("commentsum", 0)
        if commentsum > 0:
            try:
                fetched = await _fetch_new_comments(db, post_id)
                if fetched > 0:
                    logger.debug(f"新帖 {post_id}: 抓取 {fetched} 条评论")
            except Exception as e:
                logger.warning(f"新帖 {post_id} 评论抓取失败: {e}")

            lastindex = post_id

        # 如果本页全部是已存在的帖子，后续页大概率也都是旧的
        existing_flags = []
        for p in posts:
            stmt = select(Post.id).where(Post.id == p["id"])
            result = await db.execute(stmt)
            existing_flags.append(result.scalar_one_or_none() is not None)
        if all(existing_flags) and page > 0:
            break

    await db.commit()
    return new_count, updated_count


async def crawl_hot_ranking(db: AsyncSession) -> int:
    """抓取实时热榜 Top10 并保存快照。"""
    url = f"{BASE_CDN}/index.php/api/wxPostv2/getTop10v3"
    resp = requests.get(url, headers=HEADERS, params={"scid": settings.SCHOOL_ID}, timeout=30)
    resp.raise_for_status()
    data = resp.json()

    top10 = data.get("data", {}).get("top10", [])
    now = datetime.now()
    count = 0

    for item in top10:
        rank = top10.index(item) + 1
        snapshot = HotRankingSnapshot(
            rank_position=rank,
            post_id=item.get("id"),
            post_title=item.get("name", "")[:500],
            hot_score=item.get("hots"),
            ranking_type="realtime",
            snapshot_time=now,
        )
        db.add(snapshot)
        count += 1

    await db.commit()
    return count


async def crawl_topics(db: AsyncSession) -> int:
    """同步话题列表到数据库。"""
    url = f"{BASE_CDN}/index.php/api/Wxpostv2/getAllv2Topic"
    resp = requests.get(url, headers=HEADERS, params={
        "schoolid": settings.SCHOOL_ID, "t": int(datetime.now().timestamp()),
    }, timeout=30)
    resp.raise_for_status()
    data = resp.json()

    topics = data.get("data", {}).get("topics", [])
    count = 0

    for t in topics:
        existing = await db.get(Topic, t["id"])
        if existing:
            existing.name = t["name"]
            existing.order = t.get("order", 0)
            existing.post_count = t.get("post_count", 0)
        else:
            db.add(Topic(
                id=t["id"],
                name=t["name"],
                order=t.get("order", 0),
                post_count=t.get("post_count", 0),
            ))
        count += 1

    await db.commit()
    return count


# ============================================================
# 评论增量抓取
# ============================================================

async def _fetch_new_comments(db: AsyncSession, post_id: int) -> int:
    """
    为已有帖子抓取新评论。
    从服务端评论 API 拉取，跳过本地已存在的评论 ID。
    返回新增的评论数。
    """
    # 查本地已有最新评论 ID 作为分页起点
    r = await db.execute(
        select(func.max(Comment.id)).where(Comment.post_id == post_id)
    )
    max_local_id = r.scalar_one_or_none() or 0
    start_id = max_local_id + 1 if max_local_id > 0 else 0

    new_count = 0
    for _ in range(3):  # 最多翻 3 页
        url = f"{BASE_ALI}/api/Wxpostv2/getCommentByPagev2"
        resp = requests.get(url, headers=HEADERS, params={
            "startid": start_id,
            "pId": post_id,
            "orderType": 0,
        }, timeout=30)
        resp.raise_for_status()
        data = resp.json()

        comments = data.get("data", {}).get("comments", [])
        if not comments:
            break

        for c in comments:
            # 跳过已存在的评论
            existing = await db.get(Comment, c["id"])
            if existing:
                continue

            comment = Comment(
                id=c["id"],
                post_id=post_id,
                user_id=c.get("user_id"),
                name=c.get("name", ""),
                username=c.get("username"),
                zan=c.get("zan", 0),
                createtime=_dt_from_timestamp(c.get("createtime", 0)) if c.get("createtime") else None,
            )
            db.add(comment)
            new_count += 1

        start_id = comments[-1]["id"]

    if new_count > 0:
        await db.commit()
    return new_count


# ============================================================
# 定时任务包装函数
# ============================================================

async def run_crawl_cycle(db: AsyncSession) -> dict:
    """
    执行一轮完整爬取。顺序: 话题同步 → 帖子采集 → 热榜快照。
    每步独立提交，单步失败不影响其他步骤。
    """
    result = {
        "posts_new": 0,
        "posts_updated": 0,
        "hot_snapshots": 0,
        "topics": 0,
        "error": None,
    }

    # 第一步: 同步话题 (必须在帖子之前，帖子有 topic_id 外键)
    try:
        result["topics"] = await crawl_topics(db)
    except Exception as e:
        logger.error(f"话题同步失败: {e}")
        await db.rollback()

    # 第二步: 爬帖子
    try:
        await db.commit()  # 确保话题已提交
        new_posts, updated_posts = await crawl_posts(db)
        result["posts_new"] = new_posts
        result["posts_updated"] = updated_posts
    except Exception as e:
        logger.error(f"帖子爬取失败: {e}")
        result["error"] = str(e)
        await db.rollback()

    # 第三步: 热榜快照
    try:
        await db.commit()  # 确保前面的事务已清
        result["hot_snapshots"] = await crawl_hot_ranking(db)
    except Exception as e:
        logger.error(f"热榜爬取失败: {e}")
        await db.rollback()

    await db.commit()
    return result
