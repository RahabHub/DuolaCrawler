"""帖子事件归并、指标刷新与时间线生成。

Author: Rahab
"""

import asyncio
import hashlib
import json
import logging
import math
import time
from collections import OrderedDict
from datetime import datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.event import (
    EventMember,
    EventMetricSnapshot,
    EventTimelineNode,
    PublicOpinionEvent,
)
from app.models.post import Post
from app.models.system import AdminConfig
from app.models.user import Conversation
from app.models.event_alert import EventAlert, EventAlertChange
from app.config import settings
from app.services.event_analysis import (
    calculate_event_metrics,
    event_candidate_score,
    event_similarity,
)
from app.services.event_alerts import event_alert_fingerprint, upsert_event_alert
from app.services.llm import chat_json

_RISK_LEVELS = ["none", "low", "medium", "high", "critical"]
_SEMANTIC_MATCH_PROMPT = """你负责判断两组校园论坛材料是否属于同一具体事件。
综合比较主体、地点、行为、对象、因果关系和时间线；候选材料可以是含蓄回应，
但仅有相同宽泛议题、情绪或风险类别不能视为同一事件。若具体事实相互独立、
指向不同对象或缺少足够证据，应判定为不匹配。不得因为事件看似普通而忽略
真实的延续关系。返回 JSON 对象：matches(boolean)、confidence(0到1)、
reason(30字以内)。"""
_GENERIC_RISK_CATEGORIES = {"normal", "public_opinion"}
_SEMANTIC_REJECTION_TTL_SECONDS = 6 * 60 * 60
_SEMANTIC_FAILURE_TTL_SECONDS = 10 * 60
_SEMANTIC_CACHE_MAX_SIZE = 2048
_EXACT_TEXT_OVERRIDE_THRESHOLD = 0.88
_SEMANTIC_ACCEPTANCE_THRESHOLD = 0.80
_DUPLICATE_MAINTENANCE_CURSOR_KEY = "event_duplicate_maintenance_cursor"
_SEMANTIC_DECISION_CACHE: OrderedDict[str, tuple[float, dict]] = OrderedDict()

logger = logging.getLogger(__name__)


def _semantic_cache_key(candidate: str, event_profile: str) -> str:
    """用双方资料内容生成稳定指纹；新增证据会自然失效旧缓存。"""
    normalized = sorted(
        " ".join(value.split())
        for value in (candidate[:1200], event_profile[:4000])
    )
    return hashlib.sha256("\n---\n".join(normalized).encode("utf-8")).hexdigest()


def _get_cached_semantic_decision(cache_key: str) -> dict | None:
    cached = _SEMANTIC_DECISION_CACHE.get(cache_key)
    if cached is None:
        return None
    expires_at, decision = cached
    if expires_at <= time.monotonic():
        _SEMANTIC_DECISION_CACHE.pop(cache_key, None)
        return None
    _SEMANTIC_DECISION_CACHE.move_to_end(cache_key)
    return dict(decision)


def _cache_semantic_decision(
    cache_key: str,
    decision: dict,
    ttl_seconds: int,
) -> None:
    _SEMANTIC_DECISION_CACHE[cache_key] = (
        time.monotonic() + ttl_seconds,
        dict(decision),
    )
    _SEMANTIC_DECISION_CACHE.move_to_end(cache_key)
    while len(_SEMANTIC_DECISION_CACHE) > _SEMANTIC_CACHE_MAX_SIZE:
        _SEMANTIC_DECISION_CACHE.popitem(last=False)


def _semantic_decision_is_accepted(decision: dict) -> bool:
    """统一两条归并路径的语义接受边界。"""
    confidence = decision.get("confidence")
    return (
        decision.get("matches") is True
        and not isinstance(confidence, bool)
        and isinstance(confidence, (int, float))
        and math.isfinite(float(confidence))
        and _SEMANTIC_ACCEPTANCE_THRESHOLD <= float(confidence) <= 1.0
    )


def _semantic_profile_text(
    content: str | None,
    risk_summary: str | None,
    categories: list[str] | None,
    topic_name: str | None,
) -> str:
    """把动态内容、话题和类别整理为统一的事件资料。"""
    lines = [content or ""]
    if risk_summary:
        lines.append(f"风险摘要：{risk_summary}")
    if topic_name:
        lines.append(f"运行时话题：{topic_name}")
    categories = [
        item
        for item in (categories or [])
        if item not in _GENERIC_RISK_CATEGORIES
    ]
    if categories:
        lines.append(f"运行时类别：{','.join(categories)}")
    return "\n".join(line for line in lines if line)


def _post_semantic_profile(post: Post) -> str:
    """整理供语义复核使用的帖子事实，不引入固定事件词。"""
    return _semantic_profile_text(
        post.name,
        post.risk_summary,
        post.risk_categories,
        post.topic_name,
    )[:1200]


def _runtime_signals_compatible(
    left_categories: set[str],
    right_categories: set[str],
    left_topics: set[str],
    right_topics: set[str],
    *,
    text_score: float,
) -> bool:
    """类别冲突时保持保守，仅近乎重复的文本允许覆盖分类差异。"""
    if (
        left_categories
        and right_categories
        and not left_categories & right_categories
        and not left_topics & right_topics
    ):
        return text_score >= _EXACT_TEXT_OVERRIDE_THRESHOLD
    return True


def _needs_semantic_membership(
    post: Post,
    event_profile: str,
    event_categories: set[str] | None = None,
    event_topics: set[str] | None = None,
) -> bool:
    """根据运行时分类、话题和文本信号筛选小模型候选。"""
    post_categories = (
        set(post.risk_categories or []) - _GENERIC_RISK_CATEGORIES
    )
    profile_categories = (
        set(event_categories or []) - _GENERIC_RISK_CATEGORIES
    )
    post_topics = {post.topic_name} if post.topic_name else set()
    profile_topics = set(event_topics or [])
    text_score = event_candidate_score(
        post.name or "",
        event_profile,
        left_categories=post_categories,
        right_categories=profile_categories,
        left_topics=post_topics,
        right_topics=profile_topics,
    )
    if not _runtime_signals_compatible(
        post_categories,
        profile_categories,
        post_topics,
        profile_topics,
        text_score=text_score,
    ):
        return False
    return text_score >= 0.12


def _profiles_need_semantic_compare(
    left: str,
    right: str,
    *,
    left_categories: set[str] | None = None,
    right_categories: set[str] | None = None,
    left_topics: set[str] | None = None,
    right_topics: set[str] | None = None,
) -> bool:
    """用动态文本和类别信号筛选值得小模型复核的事件对。"""
    if not left.strip() or not right.strip():
        return False
    left_category_set = (
        set(left_categories or []) - _GENERIC_RISK_CATEGORIES
    )
    right_category_set = (
        set(right_categories or []) - _GENERIC_RISK_CATEGORIES
    )
    left_topic_names = set(left_topics or [])
    right_topic_names = set(right_topics or [])
    text_score = event_candidate_score(
        left,
        right,
        left_categories=left_category_set,
        right_categories=right_category_set,
        left_topics=left_topic_names,
        right_topics=right_topic_names,
    )
    if not _runtime_signals_compatible(
        left_category_set,
        right_category_set,
        left_topic_names,
        right_topic_names,
        text_score=text_score,
    ):
        return False
    return text_score >= 0.12


async def _merge_event_alert_records(
    db: AsyncSession,
    target: PublicOpinionEvent,
    source: PublicOpinionEvent,
) -> None:
    """合并事件时保留双方告警证据和处置历史。"""
    result = await db.execute(
        select(EventAlert).where(
            EventAlert.event_id.in_([target.id, source.id])
        )
    )
    alerts = {alert.event_id: alert for alert in result.scalars().all()}
    target_alert = alerts.get(target.id)
    source_alert = alerts.get(source.id)
    if source_alert is None:
        return
    if target_alert is None:
        source_alert.event_id = target.id
        source_alert.fingerprint = event_alert_fingerprint(target.id)
        return

    source_changes = await db.execute(
        select(EventAlertChange).where(
            EventAlertChange.event_alert_id == source_alert.id
        )
    )
    for change in source_changes.scalars().all():
        change.event_alert_id = target_alert.id

    target_alert.evidence_post_ids = list(dict.fromkeys(
        (target_alert.evidence_post_ids or [])
        + (source_alert.evidence_post_ids or [])
    ))
    if _RISK_LEVELS.index(source_alert.severity) > _RISK_LEVELS.index(
        target_alert.severity
    ):
        target_alert.severity = source_alert.severity
    target_alert.risk_score = max(
        float(target_alert.risk_score or 0),
        float(source_alert.risk_score or 0),
    )
    target_alert.first_triggered_at = min(
        target_alert.first_triggered_at,
        source_alert.first_triggered_at,
    )
    target_alert.last_updated_at = max(
        target_alert.last_updated_at,
        source_alert.last_updated_at,
    )
    if target_alert.status == "false_positive" and source_alert.status != "false_positive":
        target_alert.status = source_alert.status
        target_alert.resolved_at = source_alert.resolved_at
        target_alert.resolution_note = source_alert.resolution_note
    await db.delete(source_alert)


async def _judge_event_membership(candidate: str, event_profile: str) -> dict:
    """使用已配置的小模型复核文字差异较大的疑似事件续帖。"""
    cache_key = _semantic_cache_key(candidate, event_profile)
    cached = _get_cached_semantic_decision(cache_key)
    if cached is not None:
        return cached
    payload = json.dumps(
        {
            "candidate": candidate[:1200],
            "event_evidence": event_profile[:4000],
        },
        ensure_ascii=False,
    )
    try:
        result = await asyncio.to_thread(
            chat_json,
            _SEMANTIC_MATCH_PROMPT,
            payload,
            model=settings.LLM_MODEL_SIMPLE,
            timeout=30.0,
        )
    except Exception as exc:
        logger.warning("事件语义归并复核失败: %s", exc)
        decision = {
            "matches": False,
            "confidence": 0.0,
            "reason": "模型复核失败",
        }
        _cache_semantic_decision(
            cache_key,
            decision,
            _SEMANTIC_FAILURE_TTL_SECONDS,
        )
        return decision
    if not isinstance(result, dict):
        decision = {
            "matches": False,
            "confidence": 0.0,
            "reason": "响应格式异常",
        }
        _cache_semantic_decision(
            cache_key,
            decision,
            _SEMANTIC_FAILURE_TTL_SECONDS,
        )
        return decision
    matches = result.get("matches")
    confidence = result.get("confidence")
    if (
        type(matches) is not bool
        or isinstance(confidence, bool)
        or not isinstance(confidence, (int, float))
        or not math.isfinite(float(confidence))
        or not 0.0 <= float(confidence) <= 1.0
    ):
        decision = {
            "matches": False,
            "confidence": 0.0,
            "reason": "响应格式异常",
        }
        _cache_semantic_decision(
            cache_key,
            decision,
            _SEMANTIC_FAILURE_TTL_SECONDS,
        )
        return decision
    decision = {
        "matches": matches,
        "confidence": max(0.0, min(1.0, float(confidence))),
        "reason": str(result.get("reason") or "语义复核")[:100],
    }
    if not matches:
        _cache_semantic_decision(
            cache_key,
            decision,
            _SEMANTIC_REJECTION_TTL_SECONDS,
        )
    return decision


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


async def _store_event_metrics(
    db: AsyncSession,
    event_id: int,
    *,
    now: datetime,
) -> None:
    """按当前全部成员重算事件指标、快照和稳定告警。"""
    event = await db.get(PublicOpinionEvent, event_id)
    if event is None:
        return
    posts_result = await db.execute(
        select(Post)
        .join(EventMember, EventMember.post_id == Post.id)
        .where(EventMember.event_id == event_id)
    )
    event_posts = list(posts_result.scalars().all())
    metrics = calculate_event_metrics(event_posts, now=now)
    event.heat_score = metrics["heat_score"]
    event.burst_score = metrics["burst_score"]
    event.controversy_score = metrics["controversy_score"]
    event.college_relevance = metrics["college_relevance"]
    event.participant_count = metrics["participant_count"]
    event.risk_level = _risk_level_from_score(metrics["risk_score"])
    db.add(EventMetricSnapshot(
        event_id=event_id,
        snapshot_at=now,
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
            now=now,
        )


def _prioritized_duplicate_pairs(
    events: list[PublicOpinionEvent],
    candidate_event_ids: set[int] | None,
    max_pair_checks: int,
) -> list[tuple[PublicOpinionEvent, PublicOpinionEvent]]:
    """按变化事件和活动时间组织有限的去重候选对。"""
    anchors = [
        event
        for event in events
        if candidate_event_ids is None or event.id in candidate_event_ids
    ]
    anchors.sort(key=lambda event: event.last_activity_at, reverse=True)
    pair_groups: list[list[tuple[PublicOpinionEvent, PublicOpinionEvent]]] = []
    seen_pairs: set[tuple[int, int]] = set()
    ordered_events = sorted(
        events,
        key=lambda event: (event.last_activity_at, event.id),
    )
    event_positions = {
        event.id: index for index, event in enumerate(ordered_events)
    }

    anchor_budget = max(1, math.ceil(max_pair_checks / max(1, len(anchors))))
    for anchor in anchors:
        anchor_position = event_positions[anchor.id]
        left = anchor_position - 1
        right = anchor_position + 1
        anchor_pairs: list[tuple[PublicOpinionEvent, PublicOpinionEvent]] = []
        while left >= 0 or right < len(ordered_events):
            if left < 0:
                counterpart = ordered_events[right]
                right += 1
            elif right >= len(ordered_events):
                counterpart = ordered_events[left]
                left -= 1
            else:
                left_distance = (
                    anchor.last_activity_at
                    - ordered_events[left].last_activity_at
                )
                right_distance = (
                    ordered_events[right].last_activity_at
                    - anchor.last_activity_at
                )
                if right_distance <= left_distance:
                    counterpart = ordered_events[right]
                    right += 1
                else:
                    counterpart = ordered_events[left]
                    left -= 1
            pair_key = tuple(sorted((anchor.id, counterpart.id)))
            if pair_key in seen_pairs:
                continue
            seen_pairs.add(pair_key)
            target, source = sorted(
                (anchor, counterpart),
                key=lambda event: (event.first_seen_at, event.id),
            )
            anchor_pairs.append((target, source))
            if len(anchor_pairs) >= anchor_budget:
                break
        pair_groups.append(anchor_pairs)

    pairs: list[tuple[PublicOpinionEvent, PublicOpinionEvent]] = []
    max_group_size = max((len(group) for group in pair_groups), default=0)
    for pair_index in range(max_group_size):
        for group in pair_groups:
            if pair_index < len(group):
                pairs.append(group[pair_index])
                if len(pairs) >= max_pair_checks:
                    return pairs
    return pairs


async def _next_duplicate_maintenance_event_id(
    db: AsyncSession,
    *,
    now: datetime,
) -> int | None:
    """用数据库游标轮换全部有效事件，不受实时匹配候选池限制。"""
    event_result = await db.execute(
        select(PublicOpinionEvent.id)
        .where(
            PublicOpinionEvent.status == "active",
            PublicOpinionEvent.is_manually_locked == False,
            PublicOpinionEvent.last_activity_at >= now - timedelta(days=14),
        )
        .order_by(PublicOpinionEvent.id)
    )
    event_ids = list(event_result.scalars().all())
    if not event_ids:
        return None
    cursor_row = await db.scalar(
        select(AdminConfig).where(
            AdminConfig.config_key == _DUPLICATE_MAINTENANCE_CURSOR_KEY
        )
    )
    try:
        cursor = max(0, int(cursor_row.config_value)) if cursor_row else 0
    except (TypeError, ValueError):
        cursor = 0
    event_id = event_ids[cursor % len(event_ids)]
    if cursor_row is None:
        db.add(AdminConfig(
            config_key=_DUPLICATE_MAINTENANCE_CURSOR_KEY,
            config_value=str(cursor + 1),
            description="重复事件后台轮换巡检游标",
        ))
    else:
        cursor_row.config_value = str(cursor + 1)
    return event_id


async def merge_duplicate_events(
    db: AsyncSession,
    *,
    now: datetime | None = None,
    similarity_threshold: float = 0.72,
    semantic_budget: int = 12,
    candidate_event_ids: set[int] | None = None,
    max_pair_checks: int = 2000,
) -> int:
    """保守归并近期相似事件，仅复核指定的新增或变更事件。"""
    if (
        candidate_event_ids is not None
        and not candidate_event_ids
    ) or max_pair_checks <= 0:
        return 0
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
    event_profiles = {event.id: event.title for event in events}
    event_categories = {event.id: set() for event in events}
    event_topics = {event.id: set() for event in events}
    if event_profiles:
        profile_result = await db.execute(
            select(
                EventMember.event_id,
                Post.name,
                Post.risk_summary,
                Post.risk_categories,
                Post.topic_name,
            )
            .join(Post, Post.id == EventMember.post_id)
            .where(EventMember.event_id.in_(event_profiles))
            .order_by(Post.createtime.desc())
        )
        for (
            event_id,
            content,
            risk_summary,
            categories,
            topic_name,
        ) in profile_result.all():
            addition = _semantic_profile_text(
                content,
                risk_summary,
                categories,
                topic_name,
            )
            if addition and len(event_profiles[event_id]) < 4000:
                event_profiles[event_id] = (
                    event_profiles[event_id] + "\n" + addition
                )[:4000]
            event_categories[event_id].update(categories or [])
            if topic_name:
                event_topics[event_id].add(topic_name)
    removed_ids: set[int] = set()
    recalculate_ids: set[int] = set()
    merged = 0
    pairs = _prioritized_duplicate_pairs(
        events,
        candidate_event_ids,
        max_pair_checks,
    )

    for target, source in pairs:
        if target.id in removed_ids or source.id in removed_ids:
            continue
        target_profile = event_profiles.get(target.id, target.title)
        source_profile = event_profiles.get(source.id, source.title)
        similarity = event_similarity(target_profile, source_profile)
        semantic_reason = None
        if not _runtime_signals_compatible(
            event_categories.get(target.id, set())
            - _GENERIC_RISK_CATEGORIES,
            event_categories.get(source.id, set())
            - _GENERIC_RISK_CATEGORIES,
            event_topics.get(target.id, set()),
            event_topics.get(source.id, set()),
            text_score=similarity,
        ):
            continue
        if similarity < similarity_threshold and (
            abs(target.last_activity_at - source.last_activity_at)
            <= timedelta(hours=72)
            and _profiles_need_semantic_compare(
                target_profile,
                source_profile,
                left_categories=event_categories.get(target.id),
                right_categories=event_categories.get(source.id),
                left_topics=event_topics.get(target.id),
                right_topics=event_topics.get(source.id),
            )
        ):
            cached_decision = _get_cached_semantic_decision(
                _semantic_cache_key(source_profile, target_profile)
            )
            decision = cached_decision
            if decision is None and semantic_budget > 0:
                semantic_budget -= 1
                decision = await _judge_event_membership(
                    source_profile,
                    target_profile,
                )
            if decision is not None:
                confidence = float(decision.get("confidence") or 0)
                if _semantic_decision_is_accepted(decision):
                    similarity = max(similarity, confidence)
                    semantic_reason = str(
                        decision.get("reason") or "语义复核通过"
                    )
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
        await _merge_event_alert_records(db, target, source)
        await db.execute(
            update(Conversation)
            .where(Conversation.event_id == source.id)
            .values(event_id=target.id)
        )
        db.add(EventTimelineNode(
            event_id=target.id,
            occurred_at=current,
            node_type="auto_merge",
            title="系统合并重复事件",
            summary=(
                f"合并事件“{source.title}”，置信度 {similarity:.2f}。"
                + (f" 小模型依据：{semantic_reason}。" if semantic_reason else "")
            ),
            evidence={
                "merged_event_ids": [source.id],
                "post_ids": moved_post_ids,
                "similarity": round(similarity, 4),
            },
        ))
        event_profiles[target.id] = (
            target_profile + "\n" + source_profile
        )[:4000]
        event_categories[target.id].update(
            event_categories.get(source.id, set())
        )
        event_topics[target.id].update(event_topics.get(source.id, set()))
        removed_ids.add(source.id)
        recalculate_ids.add(target.id)
        await db.delete(source)
        await db.flush()
        merged += 1

    await db.flush()
    for event_id in recalculate_ids:
        await _store_event_metrics(db, event_id, now=current)
    await db.commit()
    return merged


async def backfill_event_timelines(
    db: AsyncSession,
    *,
    now: datetime | None = None,
    lookback_days: int = 14,
) -> int:
    """为近期事件补齐尚未出现在时间线中的成员证据。"""
    current = now or datetime.now()
    events_result = await db.execute(
        select(PublicOpinionEvent.id).where(
            PublicOpinionEvent.status == "active",
            PublicOpinionEvent.last_activity_at
            >= current - timedelta(days=lookback_days),
        )
    )
    event_ids = list(events_result.scalars().all())
    if not event_ids:
        return 0

    timeline_result = await db.execute(
        select(EventTimelineNode).where(
            EventTimelineNode.event_id.in_(event_ids)
        )
    )
    covered_posts: dict[int, set[int]] = {
        event_id: set() for event_id in event_ids
    }
    for node in timeline_result.scalars().all():
        evidence = node.evidence or {}
        covered_posts[node.event_id].update(evidence.get("post_ids") or [])

    member_result = await db.execute(
        select(EventMember.event_id, Post)
        .join(Post, Post.id == EventMember.post_id)
        .where(EventMember.event_id.in_(event_ids))
        .order_by(Post.createtime.asc())
    )
    added = 0
    for event_id, post in member_result.all():
        if post.id in covered_posts[event_id]:
            continue
        db.add(EventTimelineNode(
            event_id=event_id,
            occurred_at=post.createtime,
            node_type="evidence_backfill",
            title="补充历史关联证据",
            summary=(post.name or "")[:300],
            evidence={"post_ids": [post.id]},
        ))
        covered_posts[event_id].add(post.id)
        added += 1
    if added:
        await db.commit()
    return added


async def refresh_events(
    db: AsyncSession,
    *,
    lookback_days: int = 14,
    similarity_threshold: float = 0.24,
    now: datetime | None = None,
    semantic_budget: int = 12,
    duplicate_semantic_budget: int = 4,
    candidate_batch_size: int = 50,
    event_candidate_pool_size: int = 300,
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
        .limit(max(1, candidate_batch_size))
    )
    candidates = list(result.scalars().all())
    active_result = await db.execute(
        select(PublicOpinionEvent)
        .where(
            PublicOpinionEvent.status == "active",
            PublicOpinionEvent.last_activity_at >= current - timedelta(days=7),
        )
        .order_by(PublicOpinionEvent.last_activity_at.desc())
        .limit(max(1, event_candidate_pool_size))
    )
    active_events = list(active_result.scalars().all())
    event_profiles = {event.id: event.title for event in active_events}
    event_categories = {event.id: set() for event in active_events}
    event_topics = {event.id: set() for event in active_events}
    if event_profiles:
        profile_result = await db.execute(
            select(
                EventMember.event_id,
                Post.name,
                Post.risk_summary,
                Post.risk_categories,
                Post.topic_name,
            )
            .join(Post, Post.id == EventMember.post_id)
            .where(EventMember.event_id.in_(event_profiles))
            .order_by(Post.createtime.desc())
        )
        for (
            event_id,
            content,
            risk_summary,
            categories,
            topic_name,
        ) in profile_result.all():
            current_profile = event_profiles[event_id]
            addition = _semantic_profile_text(
                content,
                risk_summary,
                categories,
                topic_name,
            )
            if addition and len(current_profile) < 4000:
                event_profiles[event_id] = (
                    current_profile + "\n" + addition
                )[:4000]
            event_categories[event_id].update(categories or [])
            if topic_name:
                event_topics[event_id].add(topic_name)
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
        scored_events: list[tuple[PublicOpinionEvent, float]] = []
        for event in active_events:
            score = event_candidate_score(
                post.name or "",
                event_profiles.get(event.id, event.title),
                left_categories=post.risk_categories or [],
                right_categories=event_categories.get(event.id, set()),
                left_topics=[post.topic_name] if post.topic_name else [],
                right_topics=event_topics.get(event.id, set()),
            )
            if not _runtime_signals_compatible(
                set(post.risk_categories or []) - _GENERIC_RISK_CATEGORIES,
                event_categories.get(event.id, set())
                - _GENERIC_RISK_CATEGORIES,
                {post.topic_name} if post.topic_name else set(),
                event_topics.get(event.id, set()),
                text_score=score,
            ):
                continue
            scored_events.append((event, score))
            if score > best_score:
                best_event = event
                best_score = score

        semantic_reason = None
        if semantic_budget > 0 and (
            best_event is None or best_score < similarity_threshold
        ):
            semantic_candidates = [
                event
                for event, score in sorted(
                    scored_events,
                    key=lambda item: (item[1], item[0].last_activity_at),
                    reverse=True,
                )
                if score >= 0.12
                and current - event.last_activity_at <= timedelta(hours=72)
            ][:5]
            best_semantic_confidence = 0.0
            for event in semantic_candidates:
                candidate_profile = _post_semantic_profile(post)
                event_profile = event_profiles.get(event.id, event.title)
                decision = _get_cached_semantic_decision(
                    _semantic_cache_key(candidate_profile, event_profile)
                )
                if decision is None:
                    if semantic_budget <= 0:
                        break
                    semantic_budget -= 1
                    decision = await _judge_event_membership(
                        candidate_profile,
                        event_profile,
                    )
                confidence = float(decision.get("confidence") or 0)
                if (
                    _semantic_decision_is_accepted(decision)
                    and confidence > best_semantic_confidence
                ):
                    best_event = event
                    best_semantic_confidence = confidence
                    best_score = max(best_score, confidence)
                    semantic_reason = str(decision.get("reason") or "语义复核通过")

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
            event_profiles[best_event.id] = _post_semantic_profile(post)
            event_categories[best_event.id] = set(post.risk_categories or [])
            event_topics[best_event.id] = (
                {post.topic_name} if post.topic_name else set()
            )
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
            risk_escalated = False
            if _RISK_LEVELS.index(post.risk_level or "none") > _RISK_LEVELS.index(
                best_event.risk_level
            ):
                best_event.risk_level = post.risk_level
                risk_escalated = True
                db.add(EventTimelineNode(
                    event_id=best_event.id,
                    occurred_at=post.createtime,
                    node_type="risk_escalation",
                    title="风险等级上升",
                    summary=post.risk_summary or (post.name or "")[:200],
                    evidence={"post_ids": [post.id]},
                ))
            if not risk_escalated:
                db.add(EventTimelineNode(
                    event_id=best_event.id,
                    occurred_at=post.createtime,
                    node_type="evidence_added",
                    title="发现新的关联证据",
                    summary=(post.name or "")[:300],
                    evidence={"post_ids": [post.id]},
                ))

        db.add(EventMember(
            event_id=best_event.id,
            post_id=post.id,
            similarity=best_score,
            reason=(
                "首条证据，建立事件"
                if is_new_event
                else (
                    f"小模型语义复核：{semantic_reason}，置信度 {best_score:.2f}"
                    if semantic_reason
                    else f"文本与事件主题相似度 {best_score:.2f}"
                )
            ),
            merge_source="semantic" if semantic_reason else "algorithm",
        ))
        if not is_new_event:
            event_profiles[best_event.id] = (
                event_profiles.get(best_event.id, best_event.title)
                + "\n"
                + _post_semantic_profile(post)
            )[:4000]
            event_categories[best_event.id].update(post.risk_categories or [])
            if post.topic_name:
                event_topics[best_event.id].add(post.topic_name)
        touched_ids.add(best_event.id)

    await db.flush()
    for event_id in touched_ids:
        await _store_event_metrics(db, event_id, now=current)

    duplicate_candidate_ids = set(touched_ids)
    maintenance_event_id = await _next_duplicate_maintenance_event_id(
        db,
        now=current,
    )
    if maintenance_event_id is not None:
        duplicate_candidate_ids.add(maintenance_event_id)
    await db.commit()
    await merge_duplicate_events(
        db,
        now=current,
        semantic_budget=duplicate_semantic_budget,
        candidate_event_ids=duplicate_candidate_ids,
    )
    await backfill_event_timelines(db, now=current, lookback_days=lookback_days)
    return {"events_created": created, "posts_assigned": len(candidates)}
