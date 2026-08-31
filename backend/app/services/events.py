"""帖子事件归并、指标刷新与时间线生成。

Author: Rahab
"""

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.event import (
    EventMember,
    EventMetricSnapshot,
    EventTimelineNode,
    PublicOpinionEvent,
)
from app.models.post import Post
from app.models.event_alert import EventAlert
from app.services.event_analysis import calculate_event_metrics, event_similarity
from app.services.event_alerts import upsert_event_alert

_RISK_LEVELS = ["none", "low", "medium", "high", "critical"]


def _risk_level_from_score(score: float) -> str:
    if score >= 0.9:
        return "critical"
    if score >= 0.7:
        return "high"
    if score >= 0.45:
        return "medium"
    if score >= 0.2:
        return "low"
    return "none"


def _event_title(content: str) -> str:
    compact = " ".join((content or "未命名事件").split())
    return compact[:80]


async def merge_duplicate_events(
    db: AsyncSession,
    *,
    now: datetime | None = None,
    similarity_threshold: float = 0.72,
) -> int:
    """保守归并高度相似事件，人工锁定或已形成告警的事件不自动处理。"""
    current = now or datetime.now()
    events_result = await db.execute(
        select(PublicOpinionEvent)
        .where(
            PublicOpinionEvent.status == "active",
            PublicOpinionEvent.is_manually_locked == False,
            PublicOpinionEvent.last_activity_at >= current - timedelta(days=14),
        )
        .order_by(PublicOpinionEvent.first_seen_at.asc(), PublicOpinionEvent.id)
    )
    events = list(events_result.scalars().all())
    alerted_ids = set((await db.execute(select(EventAlert.event_id))).scalars())
    removed_ids: set[int] = set()
    merged = 0

    for target_index, target in enumerate(events):
        if target.id in removed_ids or target.id in alerted_ids:
            continue
        for source in events[target_index + 1:]:
            if source.id in removed_ids or source.id in alerted_ids:
                continue
            similarity = event_similarity(target.title, source.title)
            if similarity < similarity_threshold:
                continue

            member_result = await db.execute(
                select(EventMember).where(EventMember.event_id == source.id)
            )
            moved_post_ids = []
            for member in member_result.scalars().all():
                member.event_id = target.id
                member.merge_source = "auto_merge"
                member.reason = (
                    f"事件主题高度相似，自动归并置信度 {similarity:.2f}"
                )
                moved_post_ids.append(member.post_id)

            for model in (EventMetricSnapshot, EventTimelineNode):
                rows = await db.execute(
                    select(model).where(model.event_id == source.id)
                )
                for row in rows.scalars().all():
                    row.event_id = target.id

            target.first_seen_at = min(target.first_seen_at, source.first_seen_at)
            target.last_activity_at = max(
                target.last_activity_at,
                source.last_activity_at,
            )
            target.college_relevance = max(
                float(target.college_relevance or 0),
                float(source.college_relevance or 0),
            )
            target.heat_score = max(
                float(target.heat_score or 0),
                float(source.heat_score or 0),
            )
            if _RISK_LEVELS.index(source.risk_level or "none") > _RISK_LEVELS.index(
                target.risk_level or "none"
            ):
                target.risk_level = source.risk_level
            db.add(EventTimelineNode(
                event_id=target.id,
                occurred_at=current,
                node_type="auto_merge",
                title="系统合并重复事件",
                summary=f"合并事件“{source.title}”，置信度 {similarity:.2f}。",
                evidence={
                    "merged_event_ids": [source.id],
                    "post_ids": moved_post_ids,
                    "similarity": round(similarity, 4),
                },
            ))
            removed_ids.add(source.id)
            await db.delete(source)
            await db.flush()
            merged += 1

    await db.commit()
    return merged


async def refresh_events(
    db: AsyncSession,
    *,
    lookback_days: int = 14,
    similarity_threshold: float = 0.24,
    now: datetime | None = None,
) -> dict[str, int]:
    """把尚未归并的近期帖子加入事件，并生成指标快照与证据节点。"""
    current = now or datetime.now()
    assigned_posts = select(EventMember.post_id)
    result = await db.execute(
        select(Post)
        .where(
            Post.is_deleted == False,
            Post.createtime >= current - timedelta(days=lookback_days),
            ~Post.id.in_(assigned_posts),
        )
        .order_by(Post.createtime.asc())
    )
    candidates = list(result.scalars().all())
    active_result = await db.execute(
        select(PublicOpinionEvent).where(
            PublicOpinionEvent.status == "active",
            PublicOpinionEvent.last_activity_at >= current - timedelta(days=7),
        )
    )
    active_events = list(active_result.scalars().all())
    touched_ids: set[int] = set()
    created = 0

    latest_analysis_result = await db.execute(
        select(EventMember.event_id, func.max(Post.ai_analyzed_at))
        .join(Post, Post.id == EventMember.post_id)
        .where(Post.ai_analyzed_at.is_not(None))
        .group_by(EventMember.event_id)
    )
    latest_analysis = dict(latest_analysis_result.all())
    latest_snapshot_result = await db.execute(
        select(
            EventMetricSnapshot.event_id,
            func.max(EventMetricSnapshot.snapshot_at),
        ).group_by(EventMetricSnapshot.event_id)
    )
    latest_snapshots = dict(latest_snapshot_result.all())
    for event in active_events:
        analyzed_at = latest_analysis.get(event.id)
        snapshot_at = latest_snapshots.get(event.id)
        if analyzed_at and (snapshot_at is None or analyzed_at > snapshot_at):
            touched_ids.add(event.id)

    for post in candidates:
        best_event = None
        best_score = 0.0
        for event in active_events:
            score = event_similarity(post.name or "", event.title)
            if post.topic_name and post.topic_name in event.title:
                score = min(1.0, score + 0.12)
            if score > best_score:
                best_event = event
                best_score = score

        is_new_event = best_event is None or best_score < similarity_threshold
        if is_new_event:
            best_event = PublicOpinionEvent(
                title=_event_title(post.name),
                summary=(post.risk_summary or post.name or "")[:300],
                risk_level=post.risk_level or "none",
                college_relevance=1.0 if post.is_xinke_relevant else 0.0,
                first_seen_at=post.createtime,
                last_activity_at=post.createtime,
            )
            db.add(best_event)
            await db.flush()
            active_events.append(best_event)
            created += 1
            best_score = 1.0
            db.add(EventTimelineNode(
                event_id=best_event.id,
                occurred_at=post.createtime,
                node_type="first_seen",
                title="事件首次出现",
                summary=(post.name or "")[:300],
                evidence={"post_ids": [post.id]},
            ))
        else:
            best_event.last_activity_at = max(
                best_event.last_activity_at,
                post.createtime,
            )
            if _RISK_LEVELS.index(post.risk_level or "none") > _RISK_LEVELS.index(
                best_event.risk_level
            ):
                best_event.risk_level = post.risk_level
                db.add(EventTimelineNode(
                    event_id=best_event.id,
                    occurred_at=post.createtime,
                    node_type="risk_escalation",
                    title="风险等级上升",
                    summary=post.risk_summary or (post.name or "")[:200],
                    evidence={"post_ids": [post.id]},
                ))

        db.add(EventMember(
            event_id=best_event.id,
            post_id=post.id,
            similarity=best_score,
            reason=(
                "首条证据，建立事件"
                if is_new_event
                else f"文本与事件主题相似度 {best_score:.2f}"
            ),
        ))
        touched_ids.add(best_event.id)

    await db.flush()
    for event_id in touched_ids:
        event = await db.get(PublicOpinionEvent, event_id)
        posts_result = await db.execute(
            select(Post)
            .join(EventMember, EventMember.post_id == Post.id)
            .where(EventMember.event_id == event_id)
        )
        event_posts = list(posts_result.scalars().all())
        metrics = calculate_event_metrics(event_posts, now=current)
        event.heat_score = metrics["heat_score"]
        event.burst_score = metrics["burst_score"]
        event.controversy_score = metrics["controversy_score"]
        event.college_relevance = metrics["college_relevance"]
        event.participant_count = metrics["participant_count"]
        event.risk_level = _risk_level_from_score(metrics["risk_score"])
        db.add(EventMetricSnapshot(
            event_id=event_id,
            snapshot_at=current,
            post_count=len(event_posts),
            comment_count=sum(post.commentsum or 0 for post in event_posts),
            heat_score=metrics["heat_score"],
            burst_score=metrics["burst_score"],
            controversy_score=metrics["controversy_score"],
            risk_score=metrics["risk_score"],
            college_relevance=metrics["college_relevance"],
            sentiment_distribution=metrics["sentiment_distribution"],
        ))
        if metrics["risk_score"] >= 0.45:
            await upsert_event_alert(
                db,
                event,
                risk_score=metrics["risk_score"],
                evidence_post_ids=[post.id for post in event_posts],
                now=current,
            )

    await db.commit()
    await merge_duplicate_events(db, now=current)
    return {"events_created": created, "posts_assigned": len(candidates)}
