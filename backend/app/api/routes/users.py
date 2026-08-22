"""
用户管理与认证。
Author: Rahab
"""

from typing import Optional

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.user import User
from app.services.auth_tokens import (
    digest_token,
    generate_token,
    token_preview,
)


# ============================================================
# 认证工具 (必须在 router 之前定义)
# ============================================================

async def get_current_user(
    x_auth_token: Optional[str] = Header(None),
    duola_session: Optional[str] = Cookie(None),
    db: AsyncSession = Depends(get_db),
) -> User:
    """优先读取请求头，并兼容浏览器的 HttpOnly 会话 Cookie。"""
    credential = x_auth_token or duola_session
    if not credential:
        raise HTTPException(401, "缺少认证凭证")
    token_hash = digest_token(credential)
    r = await db.execute(
        select(User).where(
            User.token_hash == token_hash,
            User.is_active == True,
        )
    )
    user = r.scalar_one_or_none()
    if not user:
        legacy_result = await db.execute(
            select(User).where(
                User.token == credential,
                User.is_active == True,
            )
        )
        user = legacy_result.scalar_one_or_none()
        if user:
            user.token_hash = token_hash
            user.token_prefix = token_preview(credential)
            user.token = None
            await db.commit()
    if not user:
        raise HTTPException(401, "无效的认证凭证")
    return user


async def require_admin(
    current_user: User = Depends(get_current_user),
) -> User:
    """要求管理员权限。"""
    if current_user.role != "admin":
        raise HTTPException(403, "需要管理员权限")
    return current_user


async def require_analyst(
    current_user: User = Depends(get_current_user),
) -> User:
    """要求分析员或管理员权限。"""
    if current_user.role not in {"admin", "analyst"}:
        raise HTTPException(403, "需要分析员权限")
    return current_user


# ============================================================
# 路由 (所有接口需要登录)
# ============================================================

router = APIRouter(
    prefix="/api/v1/users",
    tags=["用户"],
    dependencies=[Depends(get_current_user)],
)


@router.get("/me")
async def get_me(current_user: User = Depends(get_current_user)):
    """获取当前登录用户信息。"""
    return {
        "code": 0,
        "data": {
            "id": current_user.id,
            "nickname": current_user.nickname,
            "email": current_user.email,
            "role": current_user.role,
            "daily_report_enabled": current_user.daily_report_enabled,
            "weekly_report_enabled": current_user.weekly_report_enabled,
            "monthly_report_enabled": current_user.monthly_report_enabled,
            "created_at": current_user.created_at.isoformat() if current_user.created_at else None,
        },
    }


@router.put("/update")
async def update_me(
    nickname: Optional[str] = Query(None, min_length=1, max_length=100),
    email: Optional[str] = Query(
        None,
        max_length=200,
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
    ),
    daily_report_enabled: Optional[bool] = Query(None),
    weekly_report_enabled: Optional[bool] = Query(None),
    monthly_report_enabled: Optional[bool] = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """更新自己的资料与报告邮件订阅设置。"""
    if nickname is not None:
        current_user.nickname = nickname
    if email is not None:
        current_user.email = email
    if daily_report_enabled is not None:
        current_user.daily_report_enabled = daily_report_enabled
    if weekly_report_enabled is not None:
        current_user.weekly_report_enabled = weekly_report_enabled
    if monthly_report_enabled is not None:
        current_user.monthly_report_enabled = monthly_report_enabled
    await db.commit()
    return {
        "code": 0,
        "data": {
            "id": current_user.id,
            "nickname": current_user.nickname,
            "email": current_user.email,
            "role": current_user.role,
            "daily_report_enabled": current_user.daily_report_enabled,
            "weekly_report_enabled": current_user.weekly_report_enabled,
            "monthly_report_enabled": current_user.monthly_report_enabled,
        },
    }


# ============================================================
# 管理员接口
# ============================================================

@router.get("/list")
async def list_users(
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """管理员查看所有用户。"""
    r = await db.execute(select(User).order_by(User.created_at.desc()))
    users = r.scalars().all()
    return {
        "code": 0,
        "data": [
            {
                "id": u.id,
                "nickname": u.nickname,
                "email": u.email,
                "role": u.role,
                "is_active": u.is_active,
                "created_at": u.created_at.isoformat() if u.created_at else None,
                "token_preview": u.token_prefix,
            }
            for u in users
        ],
    }


@router.post("/create")
async def create_user(
    role: str = Query("viewer", description="admin / analyst / viewer"),
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """管理员生成新用户的邀请 token。"""
    if role not in {"admin", "analyst", "viewer"}:
        raise HTTPException(400, "不支持的用户角色")

    token = generate_token()
    user = User(
        token_hash=digest_token(token),
        token_prefix=token_preview(token),
        role=role,
        created_by=admin.id,
    )
    db.add(user)
    await db.commit()

    from app.utils.audit import log_action
    await log_action(db, admin.id, "create_user", "user", user.id, f"创建 {role} 用户 token={token[:8]}...")
    return {"code": 0, "data": {"id": user.id, "token": token, "role": role}}


@router.put("/{user_id}/deactivate")
async def deactivate_user(
    user_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """管理员停用用户 (不能停用自己)。"""
    if user_id == admin.id:
        raise HTTPException(400, "不能停用自己的账户")
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(404, "用户不存在")
    user.is_active = False
    await db.commit()

    from app.utils.audit import log_action
    await log_action(db, admin.id, "deactivate_user", "user", user_id, f"停用用户 {user_id}")
    return {"code": 0, "data": {"id": user_id, "is_active": False}}


@router.get("/audit-logs")
async def get_audit_logs(
    limit: int = Query(50, ge=1, le=200),
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """管理员查看操作审计日志。"""
    from app.models.audit import AuditLog
    r = await db.execute(
        select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)
    )
    logs = r.scalars().all()
    return {
        "code": 0,
        "data": [
            {
                "id": l.id,
                "user_id": l.user_id,
                "action": l.action,
                "target_type": l.target_type,
                "target_id": l.target_id,
                "detail": l.detail,
                "created_at": l.created_at.isoformat() if l.created_at else None,
            }
            for l in logs
        ],
    }


# ============================================================
# 初始化
# ============================================================

async def seed_admin(db: AsyncSession):
    """确保系统至少存在一个启用的管理员。

    仅在首次创建管理员时返回并输出原始凭证；后续启动无法从数据库
    还原凭证，也不会重复泄露已有管理员身份信息。
    """
    result = await db.execute(
        select(User.id).where(
            User.role == "admin",
            User.is_active == True,
        ).limit(1)
    )
    if result.scalar_one_or_none() is not None:
        return None

    admin_token = generate_token()
    admin = User(
        token_hash=digest_token(admin_token),
        token_prefix=token_preview(admin_token),
        nickname="管理员",
        role="admin",
    )
    db.add(admin)
    await db.commit()

    print("\n系统已创建初始管理员，登录凭证仅显示本次：")
    print(admin_token)
    return admin_token
