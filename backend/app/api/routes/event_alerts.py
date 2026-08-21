"""事件级告警列表、指派与处置 API。

Author: Rahab
"""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes.users import get_current_user, require_analyst
from app.database import get_db
from app.models.event_alert import EventAlert, EventAlertChange
from app.models.event import PublicOpinionEvent
from app.models.user import User

router = APIRouter(
    prefix="/api/v1/event-alerts",
    tags=["事件告警"],
    dependencies=[Depends(get_current_user)],
)

_STATUS_TRANSITIONS = {
    "new": {"acknowledged", "false_positive"},
    "acknowledged": {"resolved", "false_positive"},
    "resolved": set(),
    "false_positive": {"acknowledged"},
}


@router.get("")
async def list_event_alerts(
    status: Optional[str] = Query(None),
    severity: Optional[str] = Query(None),
    owner_user_id: Optional[int] = Query(None),
    college_only: bool = Query(False),
    attention_only: bool = Query(False),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    """返回事件级告警处置队列。"""
    filters = []
    if status:
        filters.append(EventAlert.status == status)
    if severity:
        filters.append(EventAlert.severity == severity)
    if owner_user_id is not None:
        filters.append(EventAlert.owner_user_id == owner_user_id)
    if college_only:
        filters.append(PublicOpinionEvent.college_relevance >= 0.5)
    if attention_only:
        filters.extend([
            EventAlert.status.in_({"new", "acknowledged"}),
            EventAlert.severity.in_({"critical", "high"}),
        ])

    total = await db.scalar(
        select(func.count(EventAlert.id))
        .join(PublicOpinionEvent, PublicOpinionEvent.id == EventAlert.event_id)
        .where(*filters)
    )
    result = await db.execute(
        select(EventAlert, PublicOpinionEvent, User)
        .join(PublicOpinionEvent, PublicOpinionEvent.id == EventAlert.event_id)
        .outerjoin(User, User.id == EventAlert.owner_user_id)
        .where(*filters)
        .order_by(desc(EventAlert.last_updated_at))
        .limit(page_size)
        .offset((page - 1) * page_size)
    )
    return {
        "code": 0,
        "data": {
            "items": [
                {
                    "id": alert.id,
                    "event_id": event.id,
                    "event_title": event.title,
                    "event_summary": event.summary,
                    "college_relevance": event.college_relevance,
                    "severity": alert.severity,
                    "risk_score": alert.risk_score,
                    "status": alert.status,
                    "owner_user_id": alert.owner_user_id,
                    "owner_name": owner.nickname if owner else None,
                    "evidence_count": len(alert.evidence_post_ids or []),
                    "first_triggered_at": alert.first_triggered_at.isoformat(),
                    "last_updated_at": alert.last_updated_at.isoformat(),
                    "last_notified_at": (
                        alert.last_notified_at.isoformat()
                        if alert.last_notified_at else None
                    ),
                }
                for alert, event, owner in result.all()
            ],
            "total": total or 0,
            "page": page,
            "page_size": page_size,
        },
    }


@router.get("/{alert_id}")
async def get_event_alert_detail(
    alert_id: int,
    db: AsyncSession = Depends(get_db),
):
    """返回事件告警、处置记录和可打开的证据链接。"""
    result = await db.execute(
        select(EventAlert, PublicOpinionEvent, User)
        .join(PublicOpinionEvent, PublicOpinionEvent.id == EventAlert.event_id)
        .outerjoin(User, User.id == EventAlert.owner_user_id)
        .where(EventAlert.id == alert_id)
    )
    row = result.one_or_none()
    if row is None:
        raise HTTPException(404, "事件告警不存在")
    alert, event, owner = row
    changes_result = await db.execute(
        select(EventAlertChange)
        .where(EventAlertChange.event_alert_id == alert.id)
        .order_by(EventAlertChange.created_at.asc())
    )
    post_ids = alert.evidence_post_ids or []
    return {
        "code": 0,
        "data": {
            "id": alert.id,
            "event_id": event.id,
            "event_title": event.title,
            "event_summary": event.summary,
            "event_url": f"/events/{event.id}",
            "severity": alert.severity,
            "risk_score": alert.risk_score,
            "status": alert.status,
            "owner_user_id": alert.owner_user_id,
            "owner_name": owner.nickname if owner else None,
            "evidence_post_ids": post_ids,
            "evidence_urls": [f"/posts/{post_id}" for post_id in post_ids],
            "first_triggered_at": alert.first_triggered_at.isoformat(),
            "last_updated_at": alert.last_updated_at.isoformat(),
            "resolution_note": alert.resolution_note,
            "changes": [
                {
                    "id": change.id,
                    "change_type": change.change_type,
                    "previous_severity": change.previous_severity,
                    "current_severity": change.current_severity,
                    "previous_score": change.previous_score,
                    "current_score": change.current_score,
                    "evidence_added": change.evidence_added,
                    "changed_by": change.changed_by,
                    "note": change.note,
                    "created_at": change.created_at.isoformat(),
                }
                for change in changes_result.scalars().all()
            ],
        },
    }


@router.put("/{alert_id}")
async def update_event_alert(
    alert_id: int,
    status: Optional[str] = Query(None),
    owner_user_id: Optional[int] = Query(None),
    resolution_note: Optional[str] = Query(None),
    current_user: User = Depends(require_analyst),
    db: AsyncSession = Depends(get_db),
):
    """领取、转派或更新事件告警处置状态。"""
    alert = await db.get(EventAlert, alert_id)
    if alert is None:
        raise HTTPException(404, "事件告警不存在")
    if status is None and owner_user_id is None and resolution_note is None:
        raise HTTPException(400, "没有需要更新的字段")

    now = datetime.now()
    if owner_user_id is not None and owner_user_id != alert.owner_user_id:
        owner = await db.get(User, owner_user_id)
        if owner is None or not owner.is_active or owner.role not in {"admin", "analyst"}:
            raise HTTPException(400, "负责人必须是有效的管理员或分析员")
        alert.owner_user_id = owner_user_id
        db.add(EventAlertChange(
            event_alert_id=alert.id,
            change_type="owner_assigned",
            changed_by=current_user.id,
            note=f"负责人设为用户 #{owner_user_id}",
            created_at=now,
        ))

    if status is not None and status != alert.status:
        allowed = _STATUS_TRANSITIONS.get(alert.status, set())
        if status not in allowed:
            raise HTTPException(
                400,
                f"不允许从 {alert.status} 变更为 {status}",
            )
        previous_status = alert.status
        alert.status = status
        if status == "acknowledged":
            alert.acknowledged_at = now
        elif status in {"resolved", "false_positive"}:
            alert.resolved_at = now
        db.add(EventAlertChange(
            event_alert_id=alert.id,
            change_type="status_changed",
            changed_by=current_user.id,
            note=f"{previous_status} → {status}",
            created_at=now,
        ))

    if resolution_note is not None:
        alert.resolution_note = resolution_note
    alert.last_updated_at = now
    await db.commit()

    from app.utils.audit import log_action

    await log_action(
        db,
        current_user.id,
        "update_event_alert",
        "event_alert",
        alert.id,
        f"status={alert.status}, owner_user_id={alert.owner_user_id}",
    )
    return {
        "code": 0,
        "data": {
            "id": alert.id,
            "status": alert.status,
            "owner_user_id": alert.owner_user_id,
        },
    }
