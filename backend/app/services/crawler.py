"""
哆啦校圈数据采集服务，负责:
- 增量拉取帖子、评论、话题和热榜快照
- 更新历史帖互动数据，轮转回访并对账后续评论
- 解密帖子正文
- 判断信科院相关性
- 写入数据库
Author: Rahab
"""

import asyncio
import logging
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

import requests
from sqlalchemy import select, update, exists, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.post import Post, Comment, Topic, HotRankingSnapshot
from app.models.system import CrawlLog
from app.services.crawl_policy import is_comment_recheck_due, next_page_cursor
from app.utils.decrypt import decrypt_post_name
from app.utils.keywords import ALL_XINKE_KEYWORDS, STRONG_XINKE_KEYWORDS, AMBIGUOUS_KEYWORDS

logger = logging.getLogger(__name__)


def _response_items(payload, field: str) -> list:
    """区分真正的空列表与上游错误/协议变更，避免假报采集成功。"""
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict) or not isinstance(data.get(field), list):
        raise ValueError(f"上游响应缺少有效的 {field} 列表")
    return data[field]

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
    2. 泛教务词仅解释上下文，不能独立证明学院归属
    返回 (是否相关, 命中的关键词列表)。
    """
    text_lower = text.lower()
    matched_strong = [
        kw for kw in STRONG_XINKE_KEYWORDS
        if (re.search(r"(?<![a-z])" + re.escape(kw.lower()) + r"(?![a-z])", text_lower)
            if kw.isascii() else kw.lower() in text_lower)
    ]
    matched_ambiguous = [kw for kw in AMBIGUOUS_KEYWORDS if kw.lower() in text_lower]

    if matched_strong:
        return True, matched_strong + matched_ambiguous

    return False, []


def _engagement_attention_bucket(
    comments: int | float,
    shares: int | float,
    hot: int | float,
) -> int:
    """把互动量映射为稳定档位，避免每次轻微波动都重复调用 AI。"""
    comments = max(0, int(comments or 0))
    shares = max(0, int(shares or 0))
    hot = max(0.0, float(hot or 0))
    if comments >= 15 or shares >= 10 or hot >= 3000:
        return 2
    if comments >= 6 or shares >= 4 or hot >= 1200:
        return 1
    return 0


def should_reanalyze_for_engagement(
    *,
    old_comments: int | float,
    new_comments: int | float,
    old_shares: int | float,
    new_shares: int | float,
    old_hot: int | float,
    new_hot: int | float,
) -> bool:
    """判断旧帖是否跨越新的关注档位，或评论增长进入新十位区间。"""
    old_bucket = _engagement_attention_bucket(
        old_comments, old_shares, old_hot
    )
    new_bucket = _engagement_attention_bucket(
        new_comments, new_shares, new_hot
    )
    comments_crossed_decade = (
        int(new_comments or 0) // 10 > int(old_comments or 0) // 10
    )
    return new_bucket > old_bucket or comments_crossed_decade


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
    从第二页开始，整页均为历史帖子时停止；最多不超过最大页数。
    返回 (新帖数, 更新帖数)。
    """
    new_count = 0
    updated_count = 0
    all_new_raw: list[dict] = []  # 记录本轮新增帖子的原始数据，供后续评论抓取
    lastindex = -1

    # 获取首页 freshkey
    fk_url = f"{BASE_WM}/user/getHomeFreshkey"
    fk_resp = await asyncio.to_thread(requests.get, fk_url, headers=HEADERS, params={
        "toId": 0, "scId": settings.SCHOOL_ID,
        "pageSize": page_size, "lastindex": -1, "keyword": "",
    }, timeout=30)
    fk_resp.raise_for_status()
    fresh_key = fk_resp.json()["data"]["freshKey"]

    for page in range(max_pages):
        # 拉帖子列表
        posts_url = f"{BASE_CDN}/index.php/api/Wxpostv2/getPostsCdnpw"
        resp = await asyncio.to_thread(requests.get, posts_url, headers=HEADERS, params={
            "toId": 0, "scId": settings.SCHOOL_ID,
            "pageSize": page_size, "lastindex": lastindex,
            "keyword": "", "freshKey": fresh_key,
        }, timeout=30)
        resp.raise_for_status()
        data = resp.json()

        posts = _response_items(data, "posts")
        if not posts:
            break

        existing_flags = []
        for raw in posts:
            post_id = raw["id"]

            # 检查是否已存在
            stmt = select(
                Post.id,
                Post.commentsum,
                Post.sharenum,
                Post.hot,
            ).where(Post.id == post_id)
            result = await db.execute(stmt)
            existing_post = result.first()
            existing_flags.append(existing_post is not None)

            if existing_post:
                # 更新计数和热度
                old_commentsum = existing_post.commentsum or 0
                old_sharenum = existing_post.sharenum or 0
                old_hot = existing_post.hot or 0
                new_commentsum = raw.get("commentsum", 0)
                new_sharenum = raw.get("sharenum", 0)
                new_hot = raw.get("hot", 0)
                values = {
                    "commentsum": new_commentsum,
                    "remote_comment_count": new_commentsum,
                    "zansum": raw.get("zansum", 0),
                    "sharenum": new_sharenum,
                    "hot": new_hot,
                    "last_updated_at": datetime.now(),
                }
                if should_reanalyze_for_engagement(
                    old_comments=old_commentsum,
                    new_comments=new_commentsum,
                    old_shares=old_sharenum,
                    new_shares=new_sharenum,
                    old_hot=old_hot,
                    new_hot=new_hot,
                ):
                    values["ai_analyzed_at"] = None

                await db.execute(
                    update(Post)
                    .where(Post.id == post_id)
                    .values(**values)
                )

                # 如果评论数增长，增量抓取新评论
                if new_commentsum > old_commentsum:
                    try:
                        sync_result = await sync_post_comments(
                            db,
                            post_id,
                            expected_count=new_commentsum,
                        )
                        new_comment_count = sync_result.new_count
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
                    remote_comment_count=raw.get("commentsum", 0),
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

        next_cursor = next_page_cursor(posts, current_cursor=lastindex)
        if next_cursor is None:
            break
        lastindex = next_cursor

        # 连续翻页进入纯历史区后，本轮已完成这些帖子的评论数检查。
        if page > 0 and all(existing_flags):
            break

    # 批量提交新帖子
    await db.commit()

    # 为新帖子抓取评论 (帖子列表 API 不含评论，需单独拉取)
    for raw in all_new_raw:
        post_id = raw["id"]
        commentsum = raw.get("commentsum", 0)
        if commentsum > 0:
            try:
                sync_result = await sync_post_comments(
                    db,
                    post_id,
                    expected_count=commentsum,
                )
                fetched = sync_result.new_count
                if fetched > 0:
                    logger.debug(f"新帖 {post_id}: 抓取 {fetched} 条评论")
            except Exception as e:
                logger.warning(f"新帖 {post_id} 评论抓取失败: {e}")

    await db.commit()
    return new_count, updated_count


async def crawl_hot_ranking(db: AsyncSession) -> int:
    """抓取实时热榜 Top10 并保存快照。"""
    url = f"{BASE_CDN}/index.php/api/wxPostv2/getTop10v3"
    resp = await asyncio.to_thread(requests.get, url, headers=HEADERS, params={"scid": settings.SCHOOL_ID}, timeout=30)
    resp.raise_for_status()
    data = resp.json()

    top10 = _response_items(data, "top10")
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
    resp = await asyncio.to_thread(requests.get, url, headers=HEADERS, params={
        "schoolid": settings.SCHOOL_ID, "t": int(datetime.now().timestamp()),
    }, timeout=30)
    resp.raise_for_status()
    data = resp.json()

    topics = _response_items(data, "topics")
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


@dataclass(frozen=True)
class CommentSyncResult:
    """单个帖子的评论同步结果。"""

    new_count: int
    pages_fetched: int
    reached_known_comment: bool
    needs_reconciliation: bool


def _iter_comment_tree(
    comment: dict,
    root_comment_id: int | None = None,
):
    """按一级评论、回复顺序展开上游评论，并保留评论串根节点。"""
    yield comment, root_comment_id
    child_root_id = root_comment_id or comment.get("id")
    for reply in comment.get("comments") or []:
        if isinstance(reply, dict):
            yield from _iter_comment_tree(reply, child_root_id)


async def sync_post_comments(
    db: AsyncSession,
    post_id: int,
    expected_count: int | None = None,
    max_pages: int = 10,
    reconcile: bool = False,
    start_id: int = 0,
    structure_backfill: bool = False,
) -> CommentSyncResult:
    """
    从最新评论方向增量同步；普通模式遇到本地已知评论后停止。

    对账模式会穿过已知评论继续翻页，用于补齐短期失败或分页边界造成的
    历史缺口，但仍受最大页数与上游总数约束。关系补齐模式会从持久化
    游标继续扫描，直到上游返回空页后标记完成。
    """
    r = await db.execute(select(Comment).where(Comment.post_id == post_id))
    known_comments = {comment.id: comment for comment in r.scalars().all()}
    known_ids = set(known_comments)
    initial_local_count = len(known_ids)

    new_count = 0
    pages_fetched = 0
    reached_known = False
    seen_remote_ids: set[int] = set()
    structure_complete = False

    for _ in range(max_pages):
        url = f"{BASE_ALI}/api/Wxpostv2/getCommentByPagev2"
        resp = await asyncio.to_thread(requests.get, url, headers=HEADERS, params={
            "startid": start_id,
            "pId": post_id,
            "orderType": 0,
        }, timeout=30)
        resp.raise_for_status()
        data = resp.json()

        comments = _response_items(data, "comments")
        pages_fetched += 1
        if not comments:
            structure_complete = structure_backfill
            break

        for top_level_comment in comments:
            top_level_id = top_level_comment["id"]
            top_level_known = top_level_id in known_ids
            for c, root_comment_id in _iter_comment_tree(top_level_comment):
                comment_id = c.get("id")
                if comment_id is None:
                    continue
                if comment_id in seen_remote_ids:
                    continue
                seen_remote_ids.add(comment_id)

                raw_root_id = c.get("comments_id")
                resolved_root_id = (
                    None
                    if root_comment_id is None
                    else raw_root_id or root_comment_id
                )
                reply_to = c.get("touser") or {}
                metadata = {
                    "user_id": c.get("user_id"),
                    "username": c.get("username"),
                    "root_comment_id": resolved_root_id,
                    "reply_to_user_id": (
                        c.get("touser_id")
                        if resolved_root_id is not None
                        else None
                    ),
                    "reply_to_username": (
                        reply_to.get("nickname")
                        if resolved_root_id is not None
                        else None
                    ),
                }

                existing_comment = known_comments.get(comment_id)
                if existing_comment is not None:
                    for field, value in metadata.items():
                        if value is not None or field.startswith("reply_to"):
                            setattr(existing_comment, field, value)
                    continue

                comment = Comment(
                    id=comment_id,
                    post_id=post_id,
                    name=c.get("name", ""),
                    zan=c.get("zan", 0),
                    createtime=(
                        _dt_from_timestamp(c["createtime"])
                        if c.get("createtime")
                        else None
                    ),
                    **metadata,
                )
                db.add(comment)
                known_comments[comment_id] = comment
                new_count += 1

            if top_level_known:
                reached_known = True
                if (
                    not reconcile
                    and not structure_backfill
                    and (
                        expected_count is None
                        or initial_local_count + new_count >= expected_count
                    )
                ):
                    break

        if (
            reached_known
            and not reconcile
            and not structure_backfill
            and (
                expected_count is None
                or initial_local_count + new_count >= expected_count
            )
        ):
            break

        if (
            expected_count is not None
            and initial_local_count + new_count >= expected_count
            and not structure_backfill
        ):
            break

        next_start_id = comments[-1]["id"]
        if next_start_id == start_id:
            break
        start_id = next_start_id

    post = await db.get(Post, post_id)
    now = datetime.now()
    local_count = initial_local_count + new_count
    needs_reconciliation = (
        expected_count is not None and local_count < expected_count
    )
    if post is not None:
        if new_count > 0 and not structure_backfill:
            post.ai_analyzed_at = None
        post.remote_comment_count = expected_count
        post.comments_last_checked_at = now
        # 本地永久存档可能包含上游后来删除的评论，数量不少于上游即完成对账。
        if expected_count is not None and local_count >= expected_count:
            post.comments_last_reconciled_at = now
        if structure_backfill:
            post.comment_structure_cursor = 0 if structure_complete else start_id
            if structure_complete:
                post.comment_structure_synced_at = now

    await db.commit()
    return CommentSyncResult(
        new_count=new_count,
        pages_fetched=pages_fetched,
        reached_known_comment=reached_known,
        needs_reconciliation=needs_reconciliation,
    )


async def _fetch_new_comments(db: AsyncSession, post_id: int) -> int:
    """兼容旧调用点，返回新增评论数量。"""
    result = await sync_post_comments(db, post_id)
    return result.new_count


async def backfill_comment_structures(
    db: AsyncSession,
    *,
    request_budget: int = 3,
) -> tuple[int, int]:
    """在固定页请求预算内自动续扫尚未补齐关系的历史评论。"""
    if request_budget <= 0:
        return 0, 0

    result = await db.execute(
        select(Post)
        .where(
            Post.is_deleted == False,
            Post.commentsum > 0,
            Post.comment_structure_synced_at.is_(None),
        )
        .order_by(Post.first_crawled_at.asc(), Post.id.asc())
        .limit(request_budget)
    )
    posts = list(result.scalars().all())
    checked = 0
    pages_fetched = 0
    remaining_requests = request_budget

    for post in posts:
        if remaining_requests <= 0:
            break
        sync_result = await sync_post_comments(
            db,
            post.id,
            expected_count=(
                post.remote_comment_count
                if post.remote_comment_count is not None
                else post.commentsum
            ),
            max_pages=remaining_requests,
            start_id=post.comment_structure_cursor or 0,
            structure_backfill=True,
        )
        checked += 1
        consumed = max(sync_result.pages_fetched, 1)
        pages_fetched += consumed
        remaining_requests -= consumed

    return checked, pages_fetched


async def recheck_historical_comments(
    db: AsyncSession,
    *,
    request_budget: int = 10,
) -> tuple[int, int]:
    """在全局页请求预算内轮转回访历史帖子。"""
    result = await db.execute(
        select(Post)
        .where(Post.is_deleted == False)
        .order_by(
            Post.comments_last_checked_at.asc(),
            Post.last_updated_at.desc(),
        )
        .limit(max(request_budget * 20, 100))
    )
    now = datetime.now()
    due_posts = [
        post for post in result.scalars().all()
        if is_comment_recheck_due(post, now=now)
    ][:request_budget]

    checked = 0
    new_comments = 0
    remaining_requests = request_budget
    for post in due_posts:
        if remaining_requests <= 0:
            break
        try:
            expected_count = (
                post.remote_comment_count
                if post.remote_comment_count is not None
                else post.commentsum
            )
            sync_result = await sync_post_comments(
                db,
                post.id,
                expected_count=expected_count,
                max_pages=remaining_requests,
                reconcile=(
                    expected_count is not None
                    and len(post.comments) < expected_count
                ),
            )
            checked += 1
            new_comments += sync_result.new_count
            remaining_requests -= max(sync_result.pages_fetched, 1)
        except Exception as exc:
            await db.rollback()
            logger.warning("历史帖子 %s 评论回访失败: %s", post.id, exc)
            # 失败同步最多已使用全部剩余预算，本轮不再请求其他帖子。
            break
    return checked, new_comments


# ============================================================
# 定时任务包装函数
# ============================================================

async def run_crawl_cycle(db: AsyncSession) -> dict:
    """
    执行一轮完整爬取：话题 → 帖子 → 热榜 → 评论关系补齐 → 历史回访。
    每步独立提交，单步失败不影响其他步骤。
    """
    comment_request_budget = 10
    structure_request_budget = 3
    result = {
        "posts_new": 0,
        "posts_updated": 0,
        "hot_snapshots": 0,
        "topics": 0,
        "comment_structures_rechecked": 0,
        "comment_structure_pages": 0,
        "comments_rechecked": 0,
        "comments_new": 0,
        "error": None,
    }

    # 第一步: 同步话题 (必须在帖子之前，帖子有 topic_id 外键)
    try:
        result["topics"] = await crawl_topics(db)
    except Exception as e:
        logger.error(f"话题同步失败: {e}")
        result["error"] = "话题同步失败"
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
        result["error"] = (result["error"] or "") + "；热榜爬取失败"
        await db.rollback()

    # 第四步: 先用小部分评论请求预算自动续扫历史关系。
    structure_pages = 0
    try:
        structure_checked, structure_pages = await backfill_comment_structures(
            db,
            request_budget=structure_request_budget,
        )
        result["comment_structures_rechecked"] = structure_checked
        result["comment_structure_pages"] = structure_pages
    except Exception as e:
        logger.error(f"历史评论关系补齐失败: {e}")
        result["error"] = (result["error"] or "") + "；历史评论关系补齐失败"
        await db.rollback()
        # 异常前可能已发完预留请求，按上限扣减以维持全局预算。
        structure_pages = structure_request_budget

    # 第五步: 将剩余预算用于常规历史评论回访。
    try:
        remaining_budget = max(comment_request_budget - structure_pages, 0)
        checked, comments_new = await recheck_historical_comments(
            db,
            request_budget=remaining_budget,
        )
        result["comments_rechecked"] = checked
        result["comments_new"] = comments_new
    except Exception as e:
        logger.error(f"历史评论回访失败: {e}")
        result["error"] = (result["error"] or "") + "；历史评论回访失败"
        await db.rollback()

    await db.commit()
    return result
