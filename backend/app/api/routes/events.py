"""事件中心 API。

Author: Rahab
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import case, desc, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes.users import get_current_user, require_admin
from app.database import get_db
from app.models.event import (
    EventMember,
    EventMetricSnapshot,
    EventTimelineNode,
    PublicOpinionEvent,
)
from app.models.event_alert import EventAlert
from app.models.post import Post
from app.models.user import User
from app.services.event_briefing import build_event_briefing

router = APIRouter(
    prefix="/api/v1/events",
    tags=["舆情事件"],
    dependencies=[Depends(get_current_user)],
)


def _event_item(event: PublicOpinionEvent) -> dict:
    return {
        "id": event.id,
        "title": event.title,
        "summary": event.summary,
        "status": event.status,
        "handling_status": event.handling_status,
        "risk_level": event.risk_level,
        "college_relevance": event.college_relevance,
        "heat_score": event.heat_score,
        "burst_score": event.burst_score,
        "controversy_score": event.controversy_score,
        "participant_count": event.participant_count,
        "first_seen_at": event.first_seen_at.isoformat(),
        "last_activity_at": event.last_activity_at.isoformat(),
    }


@router.get("")
async def list_events(
    status: Optional[str] = Query("active"),
    risk_level: Optional[str] = Query(None),
    college_only: bool = Query(False),
    attention_only: bool = Query(False),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    """按活跃度、风险和学院相关度筛选事件。"""
    filters = [
        ~exists().where(
            EventAlert.event_id == PublicOpinionEvent.id,
            EventAlert.status == "false_positive",
        ),
    ]
    if status:
        filters.append(PublicOpinionEvent.status == status)
    if risk_level:
        filters.append(PublicOpinionEvent.risk_level == risk_level)
    if college_only:
        filters.append(PublicOpinionEvent.college_relevance >= 0.5)
    if attention_only:
        filters.append(or_(
            PublicOpinionEvent.risk_level != "none",
            PublicOpinionEvent.controversy_score >= 0.55,
            PublicOpinionEvent.burst_score >= 2,
        ))

    risk_rank = case(
        (PublicOpinionEvent.risk_level == "critical", 4),
        (PublicOpinionEvent.risk_level == "high", 3),
        (PublicOpinionEvent.risk_level == "medium", 2),
        (PublicOpinionEvent.risk_level == "low", 1),
        else_=0,
    )

    total = await db.scalar(
        select(func.count(PublicOpinionEvent.id)).where(*filters)
    )
    result = await db.execute(
        select(PublicOpinionEvent)
        .where(*filters)
        .order_by(
            desc(risk_rank),
            desc(PublicOpinionEvent.controversy_score),
            desc(PublicOpinionEvent.burst_score),
            desc(PublicOpinionEvent.heat_score),
            desc(PublicOpinionEvent.last_activity_at),
        )
        .limit(page_size)
        .offset((page - 1) * page_size)
    )
    return {
        "code": 0,
        "data": {
            "items": [_event_item(event) for event in result.scalars().all()],
            "total": total or 0,
            "page": page,
            "page_size": page_size,
        },
    }


@router.get("/{event_id}")
async def get_event_detail(
    event_id: int,
    db: AsyncSession = Depends(get_db),
):
    """返回事件、证据帖子、指标曲线和时间线。"""
    event = await db.get(PublicOpinionEvent, event_id)
    if event is None:
        raise HTTPException(404, "事件不存在")

    members = await db.execute(
        select(EventMember, Post)
        .join(Post, Post.id == EventMember.post_id)
        .where(EventMember.event_id == event_id)
        .order_by(Post.createtime.asc())
    )
    metrics = await db.execute(
        select(EventMetricSnapshot)
        .where(EventMetricSnapshot.event_id == event_id)
        .order_by(EventMetricSnapshot.snapshot_at.asc())
    )
    timeline = await db.execute(
        select(EventTimelineNode)
        .where(EventTimelineNode.event_id == event_id)
        .order_by(EventTimelineNode.occurred_at.asc())
    )
    return {
        "code": 0,
        "data": {
            **_event_item(event),
            "members": [
                {
                    "post_id": post.id,
                    "content": post.name,
                    "createtime": post.createtime.isoformat(),
                    "similarity": member.similarity,
                    "reason": member.reason,
                    "sentiment_label": post.sentiment_label,
                    "risk_level": post.risk_level,
                    "commentsum": post.commentsum,
                    "hot": post.hot,
                }
                for member, post in members.all()
            ],
            "metrics": [
                {
                    "snapshot_at": item.snapshot_at.isoformat(),
                    "post_count": item.post_count,
                    "comment_count": item.comment_count,
                    "heat_score": item.heat_score,
                    "burst_score": item.burst_score,
                    "controversy_score": item.controversy_score,
                    "risk_score": item.risk_score,
                    "sentiment_distribution": item.sentiment_distribution,
                }
                for item in metrics.scalars().all()
            ],
            "timeline": [
                {
                    "id": node.id,
                    "occurred_at": node.occurred_at.isoformat(),
                    "node_type": node.node_type,
                    "title": node.title,
                    "summary": node.summary,
                    "metric_changes": node.metric_changes,
                    "evidence": node.evidence,
                }
                for node in timeline.scalars().all()
            ],
        },
    }


@router.get("/{event_id}/briefing")
async def get_event_briefing(
    event_id: int,
    db: AsyncSession = Depends(get_db),
):
    """返回本地生成的事件研判摘要和可追溯证据包。"""
    briefing = await build_event_briefing(db, event_id)
    if briefing is None:
        raise HTTPException(404, "事件不存在")
    return {"code": 0, "data": briefing}


@router.post("/refresh")
async def trigger_event_refresh(
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """管理员手动执行一次近期帖子事件归并。"""
    from app.services.events import refresh_events

    return {"code": 0, "data": await refresh_events(db)}
