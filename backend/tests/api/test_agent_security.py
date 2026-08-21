"""AI 会话权限测试。

Author: Rahab
"""

from app.api.routes import agent as agent_routes
from sqlalchemy import func, select

from app.models.user import Conversation, ConversationMessage, User
from app.services.auth_tokens import digest_token


async def test_chat_cannot_append_to_another_users_conversation(
    api_client,
    db_session,
    monkeypatch,
):
    owner = User(
        token_hash=digest_token("owner-token"),
        token_prefix="owner-to...",
        role="analyst",
    )
    attacker_token = "attacker-token"
    attacker = User(
        token_hash=digest_token(attacker_token),
        token_prefix="attacker...",
        role="analyst",
    )
    db_session.add_all([owner, attacker])
    await db_session.flush()
    conversation = Conversation(user_id=owner.id, title="私有会话")
    db_session.add(conversation)
    await db_session.commit()

    class UnexpectedAgentSession:
        def __init__(self, *args, **kwargs):
            pass

        async def chat(self, message):
            return "不应执行"

    monkeypatch.setattr(agent_routes, "AgentSession", UnexpectedAgentSession)

    response = await api_client.post(
        "/api/v1/agent/chat",
        json={"message": "越权写入", "conversation_id": conversation.id},
        headers={"X-Auth-Token": attacker_token},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "对话不存在"


async def test_deleting_conversation_removes_its_messages(api_client, db_session):
    token = "conversation-owner-token"
    owner = User(
        token_hash=digest_token(token),
        token_prefix="conversa...",
        role="analyst",
    )
    db_session.add(owner)
    await db_session.flush()
    conversation = Conversation(user_id=owner.id, title="待删除会话")
    db_session.add(conversation)
    await db_session.flush()
    db_session.add(ConversationMessage(
        conversation_id=conversation.id,
        role="user",
        content="测试消息",
    ))
    await db_session.commit()

    response = await api_client.delete(
        f"/api/v1/agent/conversations/{conversation.id}",
        headers={"X-Auth-Token": token},
    )

    assert response.status_code == 200
    count = await db_session.scalar(select(func.count(ConversationMessage.id)))
    assert count == 0
