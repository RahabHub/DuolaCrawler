"""
告警引擎 — 评估帖子风险，生成告警，触发邮件通知。
结合关键词匹配和 LLM 分类结果。
Author: Rahab
"""

import asyncio
import json
import logging
import math
import re
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.post import Post
from app.models.alert import AlertRule, Alert
from app.utils.keywords import RISK_KEYWORD_MAP
from app.services.email import (
    build_alert_digest_email_html,
    send_email,
)
from app.services.notification_policy import select_alerts_for_notification

logger = logging.getLogger(__name__)

SEVERITY_LABELS = {
    "critical": "严重",
    "high": "高",
    "medium": "中",
    "low": "低",
}


async def evaluate_post_risk(
    db: AsyncSession,
    post: Post,
    rules: Optional[list[AlertRule]] = None,
) -> list[Alert]:
    """
    对单条帖子评估所有告警规则 (含全局规则和用户自定义规则)。
    返回触发的新告警列表。
    """
    if rules is None:
        r = await db.execute(
            select(AlertRule).where(AlertRule.is_enabled == True)
        )
        rules = list(r.scalars().all())

    triggered = []
    content = post.name or ""

    # ── 全局规则评估 ──
    for rule in rules:
        if rule.cooldown_minutes > 0:
            recent = await db.execute(
                select(func.count(Alert.id)).where(
                    Alert.rule_id == rule.id,
                    Alert.post_id == post.id,
                    Alert.triggered_at >= datetime.now() - timedelta(minutes=rule.cooldown_minutes),
                )
            )
            if recent.scalar() > 0:
                continue

        if rule.rule_type == "keyword":
            alert = _evaluate_keyword_rule(rule, post, content)
        elif rule.rule_type == "llm_classified":
            alert = _evaluate_llm_rule(rule, post)
        else:
            continue

        if alert:
            existing = await db.execute(
                select(func.count(Alert.id)).where(
                    Alert.rule_id == rule.id, Alert.post_id == post.id,
                )
            )
            if existing.scalar() > 0:
                continue
            db.add(alert)
            triggered.append(alert)

    # ── 用户自定义规则评估 ──
    user_alerts = await _evaluate_user_rules(db, post)
    triggered.extend(user_alerts)

    if triggered:
        await db.commit()

    return triggered


def _evaluate_keyword_rule(
    rule: AlertRule,
    post: Post,
    content: str,
) -> Optional[Alert]:
    """关键词规则: 正文命中关键词列表中的任意一个即触发。"""
    config = rule.config or {}
    keywords = config.get("keywords", [])
    match_mode = config.get("match_mode", "any")
    search_in = config.get("search_in", ["title", "body"])

    matched = []
    for kw in keywords:
        if kw.lower() in content.lower():
            matched.append(kw)

    if not matched:
        return None

    if match_mode == "all" and len(matched) < len(keywords):
        return None

    return Alert(
        rule_id=rule.id,
        post_id=post.id,
        title=f"[关键词告警] 命中: {', '.join(matched[:5])}",
        description=f"帖子包含敏感关键词: {', '.join(matched)}。\n"
                    f"帖子内容预览: {content[:200]}",
        severity=rule.severity,
        status="new",
        triggered_at=datetime.now(),
    )


def _evaluate_llm_rule(
    rule: AlertRule,
    post: Post,
) -> Optional[Alert]:
    """LLM 分类规则: LLM 风险分类结果命中指定类别。"""
    config = rule.config or {}
    target_categories = config.get("categories", [])
    min_confidence = config.get("min_confidence", 0.7)
    confidence = post.risk_confidence
    if confidence is None or not math.isfinite(confidence) or confidence < min_confidence:
        return None
    # 类别描述议题，不能把低等级心理困扰或咨询自动升级为严重告警。
    ranks = {"none": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}
    if ranks.get(post.risk_level, 0) < ranks.get(rule.severity, 0):
        return None

    risk_categories = post.risk_categories or []
    if not risk_categories or "normal" in risk_categories:
        return None

    matched = [c for c in risk_categories if c in target_categories]
    if not matched:
        return None

    return Alert(
        rule_id=rule.id,
        post_id=post.id,
        title=f"[LLM风险告警] 类别: {', '.join(matched)}",
        description=f"LLM 判定风险类别: {', '.join(matched)}。\n"
                    f"风险摘要: {post.risk_summary}\n"
                    f"风险置信度: {confidence}",
        severity=rule.severity,
        status="new",
        triggered_at=datetime.now(),
    )


async def send_alert_emails(
    db: AsyncSession,
    alerts: list[Alert],
    fallback_email: str = "",
    now: datetime | None = None,
    include_system_alerts: bool = True,
) -> int:
    """
    为告警列表发送邮件通知。
    仅发送给系统中已填写邮箱的用户。
    返回成功发送的邮件数。
    """
    from app.models.user import User

    # 查所有填写了邮箱的用户
    r = await db.execute(
        select(User).where(
            User.email.isnot(None),
            User.email != "",
            User.is_active == True,
            User.role.in_({"admin", "analyst"}),
        )
    )
    email_users = r.scalars().all()
    recipients = [u.email for u in email_users if u.email]

    if not recipients and fallback_email:
        recipients = [fallback_email]

    if not recipients:
        return 0

    current = now or datetime.now()
    pending_filters = [
        Alert.email_sent == False,
        Alert.severity.in_(["critical", "high", "medium"]),
    ]
    if not include_system_alerts:
        pending_filters.append(Alert.rule_id.is_(None))
    pending_result = await db.execute(
        select(Alert).where(*pending_filters).order_by(Alert.triggered_at.asc())
    )
    candidates = {alert.id: alert for alert in pending_result.scalars().all()}
    candidates.update({
        alert.id: alert
        for alert in alerts
        if alert.id is not None
        and (include_system_alerts or alert.rule_id is None)
    })
    last_high_sent_at = await db.scalar(
        select(func.max(Alert.email_sent_at)).where(
            Alert.severity == "high",
            Alert.email_sent == True,
        )
    )
    last_medium_sent_at = await db.scalar(
        select(func.max(Alert.email_sent_at)).where(
            Alert.severity == "medium",
            Alert.email_sent == True,
        )
    )
    selected = select_alerts_for_notification(
        list(candidates.values()),
        last_high_sent_at=last_high_sent_at,
        last_medium_sent_at=last_medium_sent_at,
        now=current,
    )
    if not selected:
        return 0

    digest_items = []
    for alert in selected:
        post = await db.get(Post, alert.post_id) if alert.post_id else None
        digest_items.append({
            "severity_label": SEVERITY_LABELS.get(alert.severity, "关注"),
            "title": alert.title,
            "reason": alert.description or "",
            "content": post.name if post and post.name else "(原帖已不可见)",
            "post_id": alert.post_id or 0,
        })
    html = build_alert_digest_email_html(digest_items)
    if any(alert.severity == "critical" for alert in selected):
        subject_prefix = "严重风险"
    elif any(alert.severity == "high" for alert in selected):
        subject_prefix = "高风险摘要"
    else:
        subject_prefix = "中风险摘要"

    sent = 0
    for recipient in recipients:
        success = await send_email(
            to_email=recipient,
            subject=f"[{subject_prefix}] {len(selected)} 条舆情需要关注",
            body_html=html,
        )
        sent += int(success)

    if sent:
        for alert in selected:
            alert.email_sent = True
            alert.email_sent_at = current
        await db.commit()

    return sent


# ============================================================
# 用户自定义规则
# ============================================================

async def _judge_semantic_rule(rule, post: Post, matched_keywords: list[str]) -> dict:
    """确认候选帖子是否真正符合用户用自然语言描述的监测目的。"""
    from app.services.llm import chat_json

    system_prompt = """你是校园舆情监测规则判定器。请严格判断帖子是否符合用户描述的监测目的。
关键词只用于召回候选，命中关键词不代表符合目的。不得把普通通知、无关闲聊或仅出现同名词语判为匹配。
只返回 JSON 对象: {"matches": true/false, "confidence": 0到1, "reason": "不超过30字的依据"}。"""
    payload = {
        "rule_name": rule.name,
        "rule_description": rule.description or "",
        "semantic_intent": rule.semantic_rule,
        "matched_keywords": matched_keywords,
        "post": {
            "content": (post.name or "")[:1200],
            "risk_level": post.risk_level,
            "risk_categories": post.risk_categories or [],
            "risk_summary": post.risk_summary or "",
            "hot": post.hot or 0,
            "comments": post.commentsum or 0,
            "shares": post.sharenum or 0,
        },
    }
    try:
        result = await asyncio.to_thread(
            chat_json,
            system_prompt=system_prompt,
            user_message=json.dumps(payload, ensure_ascii=False),
            model=settings.LLM_MODEL_SIMPLE,
            temperature=0.0,
        )
        if not isinstance(result, dict):
            raise ValueError("语义规则返回格式错误")
        confidence = result.get("confidence")
        if (
            type(result.get("matches")) is not bool
            or type(confidence) not in (int, float)
            or not math.isfinite(confidence)
            or not 0 <= confidence <= 1
        ):
            raise ValueError("语义规则返回类型或置信度无效")
        return {
            "matches": result["matches"],
            "confidence": confidence,
            "reason": str(result.get("reason") or "未提供依据")[:100],
        }
    except Exception as exc:
        logger.warning("用户规则 %s 语义确认失败: %s", rule.id, exc)
        return {
            "matches": False,
            "confidence": 0.0,
            "reason": "语义确认暂时不可用，本次不触发",
        }

async def _evaluate_user_rules(db: AsyncSession, post: Post) -> list[Alert]:
    """评估用户规则：关键词召回候选，语义描述负责最终确认。"""
    from app.models.monitor import UserMonitorRule

    r = await db.execute(
        select(UserMonitorRule).where(UserMonitorRule.is_enabled == True)
    )
    user_rules = r.scalars().all()
    if not user_rules:
        return []

    triggered = []
    content = post.name or ""

    for rule in user_rules:
        from app.models.monitor import RuleMatchRecord

        # 已确认的规则匹配不重复消耗模型请求预算。
        if await db.scalar(select(RuleMatchRecord.id).where(
            RuleMatchRecord.rule_id == rule.id,
            RuleMatchRecord.post_id == post.id,
        )) is not None:
            continue
        match_keywords = []

        if rule.keywords:
            for kw in rule.keywords:
                if kw.lower() in content.lower():
                    match_keywords.append(kw)

        if rule.keywords and not match_keywords:
            continue

        if rule.semantic_rule:
            semantic = await _judge_semantic_rule(rule, post, match_keywords)
            if not semantic["matches"] or semantic["confidence"] < 0.6:
                continue
        else:
            if not match_keywords:
                continue
            semantic = {
                "matches": True,
                "confidence": 1.0,
                "reason": "关键词规则命中",
            }

        alert = await ensure_user_rule_alert(
            db,
            rule,
            post,
            {
                "matched_keywords": match_keywords,
                "ai_match": bool(rule.semantic_rule),
                "confidence": semantic["confidence"],
                "reason": semantic["reason"],
            },
        )
        if alert is not None:
            triggered.append(alert)

    return triggered


async def ensure_user_rule_alert(
    db: AsyncSession,
    rule,
    post: Post,
    judgment: dict,
) -> Alert | None:
    """幂等创建用户规则匹配及其告警；已记录时返回 ``None``。"""
    from app.models.monitor import RuleMatchRecord

    existing = await db.execute(
        select(RuleMatchRecord.id).where(
            RuleMatchRecord.rule_id == rule.id,
            RuleMatchRecord.post_id == post.id,
        )
    )
    if existing.scalar_one_or_none() is not None:
        return None

    matched_keywords = judgment.get("matched_keywords") or []
    ai_match = bool(judgment.get("ai_match"))
    reason_parts = []
    if matched_keywords:
        reason_parts.append(f"命中关键词: {', '.join(matched_keywords)}")
    if ai_match:
        reason_parts.append(f"AI语义确认: {judgment.get('reason')}")

    alert = Alert(
        rule_id=None,
        post_id=post.id,
        title=f"[自定义规则] {rule.name}",
        description=(
            f"触发用户「{rule.name}」监测规则\n"
            f"{'；'.join(reason_parts)}\n内容: {(post.name or '')[:200]}"
        ),
        severity=rule.severity,
        status="new",
        triggered_at=datetime.now(),
    )
    db.add_all([
        alert,
        RuleMatchRecord(
            rule_id=rule.id,
            post_id=post.id,
            matched_keywords=matched_keywords or None,
            ai_judgment={
                "matches": True,
                "confidence": judgment.get("confidence"),
                "reason": judgment.get("reason"),
                "risk_level": post.risk_level,
                "summary": post.risk_summary,
            } if ai_match else None,
        ),
    ])
    return alert


async def seed_default_rules(db: AsyncSession):
    """数据库首次启动时预置默认告警规则。"""
    existing = await db.execute(select(func.count(AlertRule.id)))
    if existing.scalar() > 0:
        return

    default_rules = [
        AlertRule(
            name="紧急安全关键词",
            description="命中人身安全相关关键词",
            rule_type="keyword",
            severity="critical",
            config={
                "keywords": RISK_KEYWORD_MAP["critical"],
                "match_mode": "any",
                "search_in": ["title", "body"],
            },
            cooldown_minutes=30,
        ),
        AlertRule(
            name="学院投诉与声誉风险",
            description="命中学院投诉、声誉相关关键词",
            rule_type="keyword",
            severity="high",
            config={
                "keywords": RISK_KEYWORD_MAP["high"],
                "match_mode": "any",
                "search_in": ["title", "body"],
            },
            cooldown_minutes=60,
        ),
        AlertRule(
            name="LLM-严重风险分类",
            description="LLM 判定为 critical 级别的风险",
            rule_type="llm_classified",
            severity="critical",
            config={
                "categories": ["safety", "mental_health"],
                "min_confidence": 0.8,
            },
            cooldown_minutes=30,
        ),
        AlertRule(
            name="LLM-学院声誉风险",
            description="LLM 判定为学院投诉、声誉相关",
            rule_type="llm_classified",
            severity="high",
            config={
                "categories": ["school_complaint", "reputation"],
                "min_confidence": 0.7,
            },
            cooldown_minutes=60,
        ),
    ]

    for rule in default_rules:
        db.add(rule)
    await db.commit()
    logger.info(f"已预置 {len(default_rules)} 条默认告警规则")
