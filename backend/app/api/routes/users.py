"""
用户管理与认证。
Author: Rahab
"""

import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Query, HTTPException, Header
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db, async_session_factory
from app.models.user import User


# ============================================================
# 认证工具 (必须在 router 之前定义)
# ============================================================

async def get_current_user(
    x_auth_token: Optional[str] = Header(None),
    db: AsyncSession = Depends(get_db),
) -> User:
    """从请求头 X-Auth-Token 获取当前用户，无效 token 则抛出 401。"""
    if not x_auth_token:
        raise HTTPException(401, "缺少认证凭证，请在请求头中提供 X-Auth-Token")
    r = await db.execute(
        select(User).where(User.token == x_auth_token, User.is_active == True)
    )
    user = r.scalar_one_or_none()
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
            "created_at": current_user.created_at.isoformat() if current_user.created_at else None,
        },
    }


@router.put("/update")
async def update_me(
    nickname: Optional[str] = Query(None),
    email: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """更新自己的昵称或邮箱。"""
    if nickname is not None:
        current_user.nickname = nickname
    if email is not None:
        current_user.email = email
    await db.commit()
    return {"code": 0, "data": {"nickname": current_user.nickname, "email": current_user.email}}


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
                "token": u.token,
                "token_preview": u.token[:8] + "..." if u.token else None,
            }
            for u in users
        ],
    }


@router.post("/create")
async def create_user(
    role: str = Query("user", description="admin / user"),
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """管理员生成新用户的邀请 token。"""
    token = uuid.uuid4().hex
    user = User(
        token=token,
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
    """启动时确保存在管理员，并打印当前所有管理员 token。"""
    r = await db.execute(select(func.count(User.id)))
    if r.scalar() == 0:
        admin_token = uuid.uuid4().hex
        admin = User(
            token=admin_token, nickname="管理员", role="admin",
            email="330607200@qq.com",
        )
        db.add(admin)
        await db.commit()

    r = await db.execute(
        select(User).where(User.role == "admin", User.is_active == True)
    )
    admins = r.scalars().all()
    print(f"\n{'='*60}")
    for a in admins:
        print(f"  管理员: {a.nickname or '未命名'}  |  Token: {a.token}")
    print(f"{'='*60}\n")
