"""
AI Agent 对话 API — 支持用户认证和对话记忆。
Author: Rahab
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.user import User, Conversation, ConversationMessage
from app.api.routes.users import get_current_user
from app.services.agent import AgentSession
from app.services.event_briefing import build_event_briefing

router = APIRouter(
    prefix="/api/v1/agent",
    tags=["AI Agent"],
    dependencies=[Depends(get_current_user)],
)


class AgentChatRequest(BaseModel):
    """AI 对话请求；正文承载内容，避免敏感问题进入访问日志 URL。"""

    message: str = Field(min_length=1, max_length=4000)
    conversation_id: Optional[int] = Field(None, gt=0)
    event_id: Optional[int] = Field(None, gt=0)


@router.post("/chat")
async def agent_chat(
    payload: AgentChatRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """AI Agent 对话，自动保存对话历史。"""
    message = payload.message.strip()
    if not message:
        raise HTTPException(422, "消息不能为空")
    user_id = current_user.id
    conv_id = payload.conversation_id
    conv = None
    if conv_id:
        result = await db.execute(
            select(Conversation).where(
                Conversation.id == conv_id,
                Conversation.user_id == user_id,
            )
        )
        conv = result.scalar_one_or_none()
        if conv is None:
            raise HTTPException(404, "对话不存在")

    effective_event_id = payload.event_id
    if conv is not None and conv.event_id is not None:
        if payload.event_id is not None and payload.event_id != conv.event_id:
            raise HTTPException(409, "该对话已绑定其他事件，请新建对话")
        effective_event_id = conv.event_id

    event_context = None
    if effective_event_id is not None:
        event_context = await build_event_briefing(db, effective_event_id)
        if event_context is None:
            raise HTTPException(404, "事件不存在")

    if conv is None:
        conv = Conversation(
            user_id=user_id,
            title=message[:50],
            event_id=effective_event_id,
        )
        db.add(conv)
        await db.commit()
        conv_id = conv.id
    elif conv.event_id is None and effective_event_id is not None:
        conv.event_id = effective_event_id
        await db.commit()

    session = AgentSession(db, user_id=user_id, conversation_id=conv_id)
    if event_context is not None:
        reply = await session.chat(message, event_context=event_context)
    else:
        reply = await session.chat(message)

    return {
        "code": 0,
        "data": {
            "reply": reply,
            "conversation_id": conv_id,
            "event_id": effective_event_id,
            "citations": (
                event_context.get("citations", []) if event_context else []
            ),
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
                    "citations": (m.extra_data or {}).get("citations", []),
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
                "帮我梳理近期军训相关争议的起因、发展和各方观点",
                "目前全校热榜上有哪些值得关注的话题？",
                "最近一周全校有哪些正在升温的舆情事件？",
                "最近一周信科院有什么值得关注的事情？",
                "最近有性别或群体对立的话题吗？互动情况如何？",
            ],
        },
    }
