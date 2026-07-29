"""
AI Agent 对话 API — 支持用户认证和对话记忆。
Author: Rahab
"""

import json
import logging
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db, async_session_factory
from app.models.user import User, Conversation, ConversationMessage
from app.api.routes.users import get_current_user
from app.services.agent import AgentSession
from app.api.routes.users import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/agent",
    tags=["AI Agent"],
    dependencies=[Depends(get_current_user)],
)


@router.post("/chat")
async def agent_chat(
    message: str = Query(..., description="用户消息"),
    conversation_id: Optional[int] = Query(None, description="会话 ID"),
    current_user: User = Depends(get_current_user),
):
    """AI Agent 对话，自动保存对话历史。"""
    user_id = current_user.id

    async with async_session_factory() as db:
        conv_id = conversation_id
        if not conv_id:
            conv = Conversation(user_id=user_id, title=message[:50])
            db.add(conv)
            await db.commit()
            conv_id = conv.id

        session = AgentSession(db, user_id=user_id, conversation_id=conv_id)
        reply = await session.chat(message)

        return {
            "code": 0,
            "data": {
                "reply": reply,
                "conversation_id": conv_id,
            },
        }


@router.get("/conversations")
async def list_conversations(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """获取当前用户的对话列表。"""
    r = await db.execute(
        select(Conversation)
        .where(Conversation.user_id == current_user.id)
        .order_by(desc(Conversation.updated_at))
        .limit(30)
    )
    convs = r.scalars().all()

    return {
        "code": 0,
        "data": [
            {
                "id": c.id,
                "title": c.title or "未命名对话",
                "created_at": c.created_at.isoformat() if c.created_at else None,
                "updated_at": c.updated_at.isoformat() if c.updated_at else None,
            }
            for c in convs
        ],
    }


@router.get("/conversations/{conv_id}")
async def get_conversation(
    conv_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """获取对话的完整消息历史。"""
    conv = await db.get(Conversation, conv_id)
    if not conv or conv.user_id != current_user.id:
        raise HTTPException(404, "对话不存在")

    r = await db.execute(
        select(ConversationMessage)
        .where(ConversationMessage.conversation_id == conv_id)
        .order_by(ConversationMessage.created_at)
    )
    messages = r.scalars().all()

    return {
        "code": 0,
        "data": {
            "id": conv.id,
            "title": conv.title,
            "messages": [
                {
                    "role": m.role,
                    "content": m.content,
                    "created_at": m.created_at.isoformat() if m.created_at else None,
                }
                for m in messages
            ],
        },
    }


@router.delete("/conversations/{conv_id}")
async def delete_conversation(
    conv_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """删除对话。"""
    conv = await db.get(Conversation, conv_id)
    if not conv or conv.user_id != current_user.id:
        raise HTTPException(404, "对话不存在")
    await db.delete(conv)
    await db.commit()
    return {"code": 0, "data": None}


@router.get("/suggestions")
async def agent_suggestions():
    """建议问题列表。"""
    return {
        "code": 0,
        "data": {
            "suggestions": [
                "最近一周信科院有什么值得关注的事情？",
                "帮我梳理一下近期食堂/水果店相关的舆情",
                "最近有负面情绪的帖子吗？都是关于什么的？",
                "查看最新的风险告警",
                "信科院最近的舆情趋势怎么样？",
            ],
        },
    }
