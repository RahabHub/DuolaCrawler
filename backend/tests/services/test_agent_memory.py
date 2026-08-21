"""AI 长对话压缩记忆与消息证据测试。

Author: Rahab
"""

from datetime import datetime, timedelta

from sqlalchemy import select

from app.models.user import Conversation, ConversationMessage, User
from app.services.agent import AgentSession


async def test_agent_compacts_old_history_and_persists_message_citations(
    db_session,
):
    user = User(role="analyst")
    db_session.add(user)
    await db_session.flush()
    conversation = Conversation(user_id=user.id, title="长期事件跟踪")
    db_session.add(conversation)
    await db_session.flush()
    started_at = datetime(2026, 8, 1, 8)
    db_session.add_all([
        ConversationMessage(
            conversation_id=conversation.id,
            role="user" if index % 2 == 0 else "assistant",
            content=f"历史问题 {index}",
            created_at=started_at + timedelta(minutes=index),
        )
        for index in range(22)
    ])
    await db_session.commit()

    session = AgentSession.__new__(AgentSession)
    session.db = db_session
    session.user_id = user.id
    session.conversation_id = conversation.id
    session.messages = []
    await session._save_message(
        "assistant",
        "最新回答",
        extra_data={"citations": [{"post_id": 801, "url": "/posts/801"}]},
    )

    await db_session.refresh(conversation)
    saved = await db_session.scalar(
        select(ConversationMessage)
        .where(ConversationMessage.content == "最新回答")
    )
    assert "历史问题 2" in conversation.context_summary
    assert saved.extra_data["citations"][0]["post_id"] == 801

    resumed = AgentSession.__new__(AgentSession)
    resumed.db = db_session
    resumed.user_id = user.id
    resumed.conversation_id = conversation.id
    resumed.messages = []
    await resumed._load_history()

    assert resumed.messages[0]["role"] == "system"
    assert "历史对话摘要" in resumed.messages[0]["content"]
    assert len(resumed.messages) == 21
    assert resumed.messages[-1]["content"] == "最新回答"
