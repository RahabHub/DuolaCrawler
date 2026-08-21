"""
告警管理 API — 告警列表、状态管理、规则 CRUD。
Author: Rahab
"""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy import select, func, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.alert import AlertRule, Alert
from app.models.post import Post
from app.api.routes.users import get_current_user, require_admin, require_analyst

router = APIRouter(
    prefix="/api/v1/alerts",
    tags=["告警管理"],
    dependencies=[Depends(get_current_user)],
)


@router.get("")
async def list_alerts(
    status: Optional[str] = Query(None, description="new / acknowledged / resolved / false_positive"),
    severity: Optional[str] = Query(None, description="critical / high / medium / low"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    """告警列表，支持按状态和严重程度筛选。"""
    stmt = select(Alert)
    count_stmt = select(func.count(Alert.id))

    if status:
        stmt = stmt.where(Alert.status == status)
        count_stmt = count_stmt.where(Alert.status == status)
    if severity:
        stmt = stmt.where(Alert.severity == severity)
        count_stmt = count_stmt.where(Alert.severity == severity)

    stmt = stmt.order_by(desc(Alert.triggered_at))
    stmt = stmt.limit(page_size).offset((page - 1) * page_size)

    total = (await db.execute(count_stmt)).scalar()
    alerts = (await db.execute(stmt)).scalars().all()

    return {
        "code": 0,
        "data": {
            "items": [
                {
                    "id": a.id,
                    "title": a.title,
                    "severity": a.severity,
                    "status": a.status,
                    "description": a.description,
                    "triggered_at": a.triggered_at.isoformat() if a.triggered_at else None,
                    "email_sent": a.email_sent,
                    "post_id": a.post_id,
                    "post_title": a.post.name[:100] if a.post else None,
                    "post_nickname": a.post.nickname if a.post else None,
                }
                for a in alerts
            ],
            "total": total,
            "page": page,
            "page_size": page_size,
        },
    }


@router.get("/{alert_id}")
async def get_alert_detail(alert_id: int, db: AsyncSession = Depends(get_db)):
    """告警详情，包含关联帖子信息。"""
    alert = await db.get(Alert, alert_id)
    if not alert:
        raise HTTPException(404, "告警不存在")

    post = alert.post or (await db.get(Post, alert.post_id)) if alert.post_id else None

    return {
        "code": 0,
        "data": {
            "id": alert.id,
            "title": alert.title,
            "description": alert.description,
            "severity": alert.severity,
            "status": alert.status,
            "triggered_at": alert.triggered_at.isoformat() if alert.triggered_at else None,
            "email_sent": alert.email_sent,
            "post": {
                "id": post.id,
                "name": post.name[:200] if post else None,
                "nickname": post.nickname,
                "createtime": post.createtime.isoformat() if post and post.createtime else None,
                "risk_level": post.risk_level if post else None,
                "risk_summary": post.risk_summary if post else None,
            } if post else None,
        },
    }


@router.put("/{alert_id}")
async def update_alert_status(
    alert_id: int,
    status: str = Query(..., description="acknowledged / resolved / false_positive"),
    resolution_note: Optional[str] = Query(None, description="处理备注"),
    current_user = Depends(require_analyst),
    db: AsyncSession = Depends(get_db),
):
    """更新告警状态 (确认/解决/误报)。"""
    alert = await db.get(Alert, alert_id)
    if not alert:
        raise HTTPException(404, "告警不存在")

    valid_statuses = ["acknowledged", "resolved", "false_positive"]
    if status not in valid_statuses:
        raise HTTPException(400, f"无效状态: {status}，有效值: {valid_statuses}")

    alert.status = status
    alert.resolution_note = resolution_note
    if status == "acknowledged":
        alert.acknowledged_at = datetime.now()
    await db.commit()

    from app.utils.audit import log_action
    await log_action(db, current_user.id, "update_alert", "alert", alert_id,
                     f"告警状态 → {status}" + (f" ({resolution_note})" if resolution_note else ""))

    return {"code": 0, "data": {"id": alert_id, "status": status}}


@router.get("/rules/list")
async def list_rules(db: AsyncSession = Depends(get_db)):
    """告警规则列表。"""
    stmt = select(AlertRule).order_by(AlertRule.severity.desc(), AlertRule.id)
    rules = (await db.execute(stmt)).scalars().all()

    return {
        "code": 0,
        "data": [
            {
                "id": r.id,
                "name": r.name,
                "description": r.description,
                "rule_type": r.rule_type,
                "severity": r.severity,
                "config": r.config,
                "is_enabled": r.is_enabled,
                "cooldown_minutes": r.cooldown_minutes,
            }
            for r in rules
        ],
    }


@router.put("/rules/{rule_id}")
async def update_rule(
    rule_id: int,
    is_enabled: Optional[bool] = Query(None, description="启用/禁用"),
    cooldown_minutes: Optional[int] = Query(None, description="冷却时间(分钟)"),
    _admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """更新告警规则。"""
    rule = await db.get(AlertRule, rule_id)
    if not rule:
        raise HTTPException(404, "规则不存在")

    if is_enabled is not None:
        rule.is_enabled = is_enabled
    if cooldown_minutes is not None:
        rule.cooldown_minutes = cooldown_minutes

    await db.commit()
    return {"code": 0, "data": {"id": rule_id, "is_enabled": rule.is_enabled}}
