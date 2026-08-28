"""
帖子相关 API 路由。
提供帖子列表查询、详情查看、评论列表等功能。
Author: Rahab
"""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy import select, func, desc, asc
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.post import Post, Comment, Topic
from app.api.routes.users import get_current_user, require_admin
from app.models.user import User
from app.services.date_ranges import parse_date_end, parse_date_start

router = APIRouter(
    prefix="/api/v1/posts",
    tags=["帖子"],
    dependencies=[Depends(get_current_user)],
)


def _serialize_comment(comment: Comment, post_author_id: int) -> dict:
    """将评论转换为前端稳定使用的数据结构。"""
    reply_to = None
    if comment.reply_to_user_id is not None or comment.reply_to_username:
        reply_to = {
            "user_id": comment.reply_to_user_id,
            "username": comment.reply_to_username,
        }

    return {
        "id": comment.id,
        "user_id": comment.user_id,
        "name": comment.name,
        "username": comment.username,
        "zan": comment.zan,
        "createtime": (
            comment.createtime.isoformat() if comment.createtime else None
        ),
        "sentiment_label": comment.sentiment_label,
        "is_post_author": comment.user_id == post_author_id,
        "reply_to": reply_to,
        "replies": [],
    }


def _build_comment_threads(
    comments: list[Comment],
    post_author_id: int,
) -> list[dict]:
    """按一级评论归并回复；上游根评论缺失时保留孤立回复。"""
    threads = []
    thread_by_id = {}

    for comment in comments:
        if comment.root_comment_id is not None:
            continue
        item = _serialize_comment(comment, post_author_id)
        threads.append(item)
        thread_by_id[comment.id] = item

    for comment in comments:
        if comment.root_comment_id is None:
            continue
        item = _serialize_comment(comment, post_author_id)
        root = thread_by_id.get(comment.root_comment_id)
        if root is None:
            # 历史数据可能尚未补齐根评论，不能因此隐藏已有内容。
            threads.append(item)
            continue
        root["replies"].append(item)

    return threads


@router.get("")
async def list_posts(
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页条数"),
    topic_id: Optional[int] = Query(None, description="话题 ID 筛选"),
    sentiment: Optional[str] = Query(None, description="情感筛选: positive/negative/neutral/urgent"),
    risk_level: Optional[str] = Query(None, description="风险等级: critical/high/medium/low/none"),
    xinke_only: bool = Query(False, description="仅显示信科院相关帖子"),
    keyword: Optional[str] = Query(None, description="正文关键词搜索"),
    date_from: Optional[str] = Query(None, description="开始日期 YYYY-MM-DD"),
    date_to: Optional[str] = Query(None, description="结束日期 YYYY-MM-DD"),
    sort_by: str = Query("createtime", description="排序字段: createtime/hot/commentsum/zansum"),
    db: AsyncSession = Depends(get_db),
):
    """
    帖子列表，支持多维度筛选和排序。
    默认按创建时间倒序，最新帖子在前。
    """
    # 构建基础查询
    stmt = select(Post).where(Post.is_deleted == False)
    count_stmt = select(func.count(Post.id)).where(Post.is_deleted == False)

    # 应用筛选条件
    if topic_id:
        stmt = stmt.where(Post.topic_id == topic_id)
        count_stmt = count_stmt.where(Post.topic_id == topic_id)
    if sentiment:
        stmt = stmt.where(Post.sentiment_label == sentiment)
        count_stmt = count_stmt.where(Post.sentiment_label == sentiment)
    if risk_level:
        stmt = stmt.where(Post.risk_level == risk_level)
        count_stmt = count_stmt.where(Post.risk_level == risk_level)
    if xinke_only:
        stmt = stmt.where(Post.is_xinke_relevant == True)
        count_stmt = count_stmt.where(Post.is_xinke_relevant == True)
    if keyword:
        stmt = stmt.where(Post.name.contains(keyword))
        count_stmt = count_stmt.where(Post.name.contains(keyword))
    if date_from:
        try:
            dt_from = parse_date_start(date_from)
            stmt = stmt.where(Post.createtime >= dt_from)
            count_stmt = count_stmt.where(Post.createtime >= dt_from)
        except ValueError:
            raise HTTPException(400, "date_from 格式错误，应为 YYYY-MM-DD")
    if date_to:
        try:
            dt_to = parse_date_end(date_to)
            stmt = stmt.where(Post.createtime <= dt_to)
            count_stmt = count_stmt.where(Post.createtime <= dt_to)
        except ValueError:
            raise HTTPException(400, "date_to 格式错误，应为 YYYY-MM-DD")

    # 排序
    sort_col = {
        "createtime": Post.createtime,
        "hot": Post.hot,
        "commentsum": Post.commentsum,
        "zansum": Post.zansum,
    }.get(sort_by, Post.createtime)
    stmt = stmt.order_by(desc(sort_col))

    # 分页
    offset = (page - 1) * page_size
    stmt = stmt.limit(page_size).offset(offset)

    # 执行查询
    total = (await db.execute(count_stmt)).scalar()
    posts = (await db.execute(stmt)).scalars().all()

    return {
        "code": 0,
        "data": {
            "items": [
                {
                    "id": p.id,
                    "name": p.name,
                    "nickname": p.nickname,
                    "avatar_url": p.avatar_url,
                    "topic_id": p.topic_id,
                    "topic_name": p.topic_name,
                    "createtime": p.createtime.isoformat() if p.createtime else None,
                    "hot": p.hot,
                    "commentsum": p.commentsum,
                    "zansum": p.zansum,
                    "sharenum": p.sharenum,
                    "images": p.images,
                    "local_images": p.local_images,
                    "is_xinke_relevant": p.is_xinke_relevant,
                    "xinke_match_keywords": p.xinke_match_keywords,
                    "sentiment_label": p.sentiment_label,
                    "sentiment_score": p.sentiment_score,
                    "risk_level": p.risk_level,
                    "risk_summary": p.risk_summary,
                    "user_level": p.user_level,
                    "user_gender": p.user_gender,
                }
                for p in posts
            ],
            "total": total,
            "page": page,
            "page_size": page_size,
        },
    }


@router.get("/{post_id}")
async def get_post_detail(
    post_id: int,
    db: AsyncSession = Depends(get_db),
):
    """帖子详情，包含评论列表。"""
    stmt = select(Post).where(Post.id == post_id, Post.is_deleted == False)
    result = await db.execute(stmt)
    post = result.scalar_one_or_none()

    if not post:
        raise HTTPException(404, "帖子不存在")

    # 评论已在 relationship 中预加载 (selectin)
    comments = post.comments or []
    comment_threads = _build_comment_threads(comments, post.user_id)

    return {
        "code": 0,
        "data": {
            "id": post.id,
            "name": post.name,
            "nickname": post.nickname,
            "avatar_url": post.avatar_url,
            "topic_id": post.topic_id,
            "topic_name": post.topic_name,
            "createtime": post.createtime.isoformat() if post.createtime else None,
            "hot": post.hot,
            "commentsum": post.commentsum,
            "zansum": post.zansum,
            "sharenum": post.sharenum,
            "images": post.images,
            "local_images": post.local_images,
            "is_xinke_relevant": post.is_xinke_relevant,
            "xinke_match_keywords": post.xinke_match_keywords,
            "xinke_match_method": post.xinke_match_method,
            "sentiment_label": post.sentiment_label,
            "sentiment_score": post.sentiment_score,
            "risk_level": post.risk_level,
            "risk_categories": post.risk_categories,
            "risk_summary": post.risk_summary,
            "user_level": post.user_level,
            "user_gender": post.user_gender,
            "comment_count": len(comments),
            "comments": comment_threads,
        },
    }


@router.delete("/{post_id}")
async def soft_delete_post(
    post_id: int,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """管理员软删除帖子；原始数据仍保留，可随时恢复。"""
    post = await db.get(Post, post_id)
    if post is None or post.is_deleted:
        raise HTTPException(404, "帖子不存在")
    post.is_deleted = True
    await db.commit()

    from app.utils.audit import log_action

    await log_action(
        db,
        current_user.id,
        "soft_delete_post",
        "post",
        post_id,
        "帖子已从业务视图隐藏，原始数据保留",
    )
    return {"code": 0, "data": {"id": post_id, "is_deleted": True}}


@router.post("/{post_id}/restore")
async def restore_post(
    post_id: int,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """恢复被软删除的帖子。"""
    post = await db.get(Post, post_id)
    if post is None or not post.is_deleted:
        raise HTTPException(404, "待恢复帖子不存在")
    post.is_deleted = False
    await db.commit()

    from app.utils.audit import log_action

    await log_action(
        db,
        current_user.id,
        "restore_post",
        "post",
        post_id,
        "帖子已恢复到业务视图",
    )
    return {"code": 0, "data": {"id": post_id, "is_deleted": False}}


@router.get("/{post_id}/comments")
async def get_post_comments(
    post_id: int,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    """获取指定帖子的评论分页列表。"""
    count_stmt = (
        select(func.count(Comment.id))
        .where(Comment.post_id == post_id)
    )
    total = (await db.execute(count_stmt)).scalar()

    stmt = (
        select(Comment)
        .where(Comment.post_id == post_id)
        .order_by(asc(Comment.createtime))
        .limit(page_size)
        .offset((page - 1) * page_size)
    )
    comments = (await db.execute(stmt)).scalars().all()

    return {
        "code": 0,
        "data": {
            "items": [
                {
                    "id": c.id,
                    "name": c.name,
                    "username": c.username,
                    "zan": c.zan,
                    "createtime": c.createtime.isoformat() if c.createtime else None,
                    "sentiment_label": c.sentiment_label,
                }
                for c in comments
            ],
            "total": total,
            "page": page,
            "page_size": page_size,
        },
    }


@router.get("/stats/topics")
async def topic_stats(db: AsyncSession = Depends(get_db)):
    """按话题统计帖子数。"""
    stmt = (
        select(Post.topic_id, Post.topic_name, func.count(Post.id))
        .where(Post.topic_id.isnot(None))
        .group_by(Post.topic_id, Post.topic_name)
        .order_by(desc(func.count(Post.id)))
    )
    rows = (await db.execute(stmt)).all()

    return {
        "code": 0,
        "data": [
            {"topic_id": r[0], "topic_name": r[1], "count": r[2]}
            for r in rows
        ],
    }
