"""事件研判摘要与可追溯证据包。

服务只使用本地事件、指标和原帖数据，保证模型不可用时仍能提供稳定结论；
语言模型可以在此证据包上组织表达，但不能绕过引用自行补充事实。

Author: Rahab
"""

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.event import (
    EventMember,
    EventMetricSnapshot,
    EventTimelineNode,
    PublicOpinionEvent,
)
from app.models.post import Post
from app.services.event_analysis import analyze_event_structure

_RISK_LABELS = {
    "critical": "严重",
    "high": "高风险",
    "medium": "中风险",
    "low": "低风险",
    "none": "常规",
}
_RISK_ORDER = {
    "critical": 4,
    "high": 3,
    "medium": 2,
    "low": 1,
    "none": 0,
}
_STAGE_LABELS = {
    "resolved": "已结束",
    "escalating": "快速升温",
    "high_attention": "高位关注",
    "developing": "持续发展",
    "quiet": "趋于平稳",
}


def _compact(value: str | None, limit: int = 180) -> str:
    return " ".join((value or "").split())[:limit]


def _event_stage(event: PublicOpinionEvent, *, now: datetime) -> str:
    if event.status != "active":
        return "resolved"
    if float(event.burst_score or 0) >= 2:
        return "escalating"
    if now - event.last_activity_at >= timedelta(hours=72):
        return "quiet"
    if event.risk_level in {"critical", "high"}:
        return "high_attention"
    return "developing"


async def build_event_briefing(
    db: AsyncSession,
    event_id: int,
    *,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    """生成事件阶段判断、关键转折和按风险排序的原帖引用。"""
    current = now or datetime.now()
    event = await db.get(PublicOpinionEvent, event_id)
    if event is None:
        return None

    members_result = await db.execute(
        select(EventMember, Post)
        .join(Post, Post.id == EventMember.post_id)
        .where(EventMember.event_id == event_id)
        .order_by(Post.createtime.asc())
    )
    member_rows = list(members_result.all())
    timeline_result = await db.execute(
        select(EventTimelineNode)
        .where(EventTimelineNode.event_id == event_id)
        .order_by(EventTimelineNode.occurred_at.asc())
    )
    timeline = list(timeline_result.scalars().all())
    latest_metric = await db.scalar(
        select(EventMetricSnapshot)
        .where(EventMetricSnapshot.event_id == event_id)
        .order_by(desc(EventMetricSnapshot.snapshot_at))
        .limit(1)
    )

    ranked_rows = sorted(
        member_rows,
        key=lambda row: (
            _RISK_ORDER.get(row[1].risk_level or "none", 0),
            float(row[1].hot or 0),
            int(row[1].commentsum or 0),
            row[1].createtime,
        ),
        reverse=True,
    )
    citations = [
        {
            "post_id": post.id,
            "url": f"/posts/{post.id}",
            "occurred_at": post.createtime.isoformat(),
            "excerpt": _compact(post.name),
            "risk_level": post.risk_level or "none",
            "sentiment": post.sentiment_label or "unknown",
            "hot": float(post.hot or 0),
            "comment_count": int(post.commentsum or 0),
            "association_reason": member.reason,
        }
        for member, post in ranked_rows[:12]
    ]
    key_turning_points = []
    for node in timeline:
        post_ids = list((node.evidence or {}).get("post_ids", []))
        key_turning_points.append({
            "occurred_at": node.occurred_at.isoformat(),
            "type": node.node_type,
            "title": node.title,
            "summary": node.summary,
            "evidence_post_ids": post_ids,
            "evidence_urls": [f"/posts/{post_id}" for post_id in post_ids],
        })

    stage = _event_stage(event, now=current)
    risk_label = _RISK_LABELS.get(event.risk_level, "常规")
    conclusion = (
        f"事件现有 {len(member_rows)} 条原帖证据，处于“{_STAGE_LABELS[stage]}”阶段；"
        f"当前为{risk_label}，热度 {float(event.heat_score or 0):.1f}，"
        f"突发倍数 {float(event.burst_score or 0):.1f}×。"
    )
    negative_count = sum(
        post.sentiment_label in {"negative", "urgent"}
        for _, post in member_rows
    )
    structure = analyze_event_structure([post for _, post in member_rows])
    return {
        "event_id": event.id,
        "event_url": f"/events/{event.id}",
        "title": event.title,
        "conclusion": conclusion,
        "stage": stage,
        "stage_label": _STAGE_LABELS[stage],
        "risk_level": event.risk_level,
        "risk_label": risk_label,
        "key_findings": [
            {
                "label": "学院关联",
                "value": f"{float(event.college_relevance or 0) * 100:.0f}%",
                "basis": f"{len(member_rows)} 条事件成员证据",
            },
            {
                "label": "负向及紧急表达",
                "value": str(negative_count),
                "basis": "按原帖情感标记统计",
            },
            {
                "label": "争议度",
                "value": f"{float(event.controversy_score or 0) * 100:.0f}%",
                "basis": "根据观点分布与极性分化计算",
            },
        ],
        "key_turning_points": key_turning_points,
        **structure,
        "citations": citations,
        "latest_metrics": (
            {
                "snapshot_at": latest_metric.snapshot_at.isoformat(),
                "post_count": latest_metric.post_count,
                "comment_count": latest_metric.comment_count,
                "risk_score": latest_metric.risk_score,
                "sentiment_distribution": latest_metric.sentiment_distribution,
            }
            if latest_metric is not None
            else None
        ),
        "generated_at": current.isoformat(),
        "generated_by": "local_evidence_engine",
    }
