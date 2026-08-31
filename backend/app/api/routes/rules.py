"""
用户自定义监测规则 API。
Author: Rahab
"""

from typing import Optional

from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy import select, desc, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.user import User
from app.models.monitor import UserMonitorRule, RuleMatchRecord
from app.api.routes.users import get_current_user, require_admin, require_analyst

router = APIRouter(
    prefix="/api/v1/rules",
    tags=["用户规则"],
    dependencies=[Depends(get_current_user)],
)


def _clean_optional_text(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _rule_item(rule: UserMonitorRule) -> dict:
    return {
        "id": rule.id,
        "name": rule.name,
        "description": rule.description,
        "keywords": rule.keywords,
        "semantic_rule": rule.semantic_rule,
        "severity": rule.severity,
        "is_enabled": rule.is_enabled,
    }


@router.get("")
async def list_my_rules(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """获取当前用户的所有规则。"""
    r = await db.execute(
        select(UserMonitorRule)
        .where(UserMonitorRule.user_id == current_user.id)
        .order_by(desc(UserMonitorRule.created_at))
    )
    rules = r.scalars().all()
    return {
        "code": 0,
        "data": [
            {
                "id": rule.id,
                "name": rule.name,
                "description": rule.description,
                "keywords": rule.keywords,
                "semantic_rule": rule.semantic_rule,
                "severity": rule.severity,
                "is_enabled": rule.is_enabled,
                "created_at": rule.created_at.isoformat() if rule.created_at else None,
                "updated_at": rule.updated_at.isoformat() if rule.updated_at else None,
            }
            for rule in rules
        ],
    }


@router.post("")
async def create_rule(
    name: str = Query(..., description="规则名称"),
    description: Optional[str] = Query(None, description="规则描述"),
    keywords: Optional[str] = Query(None, description="关键词, 逗号分隔"),
    semantic_rule: Optional[str] = Query(None, description="AI 语义规则描述"),
    severity: str = Query("medium", description="critical / high / medium / low"),
    current_user: User = Depends(require_analyst),
    db: AsyncSession = Depends(get_db),
):
    """创建一条新的监测规则。"""
    kw_list = [k.strip() for k in keywords.split(",") if k.strip()] if keywords else []

    rule = UserMonitorRule(
        user_id=current_user.id,
        name=name,
        description=description,
        keywords=kw_list if kw_list else None,
        semantic_rule=semantic_rule,
        severity=severity,
    )
    db.add(rule)
    await db.commit()

    return {"code": 0, "data": {"id": rule.id, "name": rule.name}}


@router.put("/{rule_id}")
async def update_rule(
    rule_id: int,
    name: Optional[str] = Query(None),
    description: Optional[str] = Query(None),
    keywords: Optional[str] = Query(None),
    semantic_rule: Optional[str] = Query(None),
    severity: Optional[str] = Query(None),
    is_enabled: Optional[bool] = Query(None),
    current_user: User = Depends(require_analyst),
    db: AsyncSession = Depends(get_db),
):
    """更新规则。"""
    rule = await db.get(UserMonitorRule, rule_id)
    if not rule or rule.user_id != current_user.id:
        raise HTTPException(404, "规则不存在")

    if name is not None:
        rule.name = name
    if description is not None:
        rule.description = _clean_optional_text(description)
    if keywords is not None:
        kw_list = [k.strip() for k in keywords.split(",") if k.strip()]
        rule.keywords = kw_list if kw_list else None
    if semantic_rule is not None:
        rule.semantic_rule = _clean_optional_text(semantic_rule)
    if severity is not None:
        rule.severity = severity
    if is_enabled is not None:
        rule.is_enabled = is_enabled

    await db.commit()
    return {"code": 0, "data": _rule_item(rule)}


@router.delete("/{rule_id}")
async def delete_rule(
    rule_id: int,
    current_user: User = Depends(require_analyst),
    db: AsyncSession = Depends(get_db),
):
    """删除规则。"""
    rule = await db.get(UserMonitorRule, rule_id)
    if not rule or rule.user_id != current_user.id:
        raise HTTPException(404, "规则不存在")
    await db.delete(rule)
    await db.commit()
    return {"code": 0, "data": None}


@router.get("/{rule_id}/matches")
async def get_rule_matches(
    rule_id: int,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """查看某条规则的匹配历史。"""
    rule = await db.get(UserMonitorRule, rule_id)
    if not rule or rule.user_id != current_user.id:
        raise HTTPException(404, "规则不存在")

    r = await db.execute(
        select(func.count(RuleMatchRecord.id))
        .where(RuleMatchRecord.rule_id == rule_id)
    )
    total = r.scalar() or 0

    r = await db.execute(
        select(RuleMatchRecord)
        .where(RuleMatchRecord.rule_id == rule_id)
        .order_by(desc(RuleMatchRecord.triggered_at))
        .limit(page_size)
        .offset((page - 1) * page_size)
    )
    matches = r.scalars().all()

    return {
        "code": 0,
        "data": {
            "items": [
                {
                    "id": m.id,
                    "post_id": m.post_id,
                    "post_name": m.post.name[:100] if m.post else None,
                    "matched_keywords": m.matched_keywords,
                    "ai_judgment": m.ai_judgment,
                    "triggered_at": m.triggered_at.isoformat() if m.triggered_at else None,
                }
                for m in matches
            ],
            "total": total,
            "page": page,
            "page_size": page_size,
        },
    }


@router.get("/active/all")
async def get_all_active_rules(
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """供管理员检查所有已启用的用户规则。"""
    r = await db.execute(
        select(UserMonitorRule).where(UserMonitorRule.is_enabled == True)
    )
    rules = r.scalars().all()
    return {
        "code": 0,
        "data": [
            {
                "id": rule.id,
                "user_id": rule.user_id,
                "name": rule.name,
                "keywords": rule.keywords,
                "semantic_rule": rule.semantic_rule,
                "severity": rule.severity,
            }
            for rule in rules
        ],
    }
