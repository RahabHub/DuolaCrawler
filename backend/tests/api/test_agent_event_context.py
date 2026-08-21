"""AI 指定事件问答接口测试。

Author: Rahab
"""

from datetime import datetime

from app.api.routes import agent as agent_routes
from app.models.event import EventMember, PublicOpinionEvent
from app.models.post import Post
from app.models.user import User
from app.services.auth_tokens import digest_token


async def test_agent_chat_injects_event_evidence_and_returns_citations(
    api_client,
    db_session,
    monkeypatch,
):
    token = "agent-event-analyst"
    event = PublicOpinionEvent(
        title="学院课程容量讨论",
        risk_level="high",
        college_relevance=0.9,
        first_seen_at=datetime(2026, 8, 20, 9),
        last_activity_at=datetime(2026, 8, 20, 10),
    )
    post = Post(
        id=951,
        user_id=1,
        name="课程容量不足，希望学院说明安排。",
        createtime=datetime(2026, 8, 20, 9),
        risk_level="high",
    )
    db_session.add_all([
        User(token_hash=digest_token(token), role="analyst"),
        event,
        post,
    ])
    await db_session.flush()
    db_session.add(EventMember(
        event_id=event.id,
        post_id=post.id,
        similarity=0.9,
        reason="课程容量主题一致",
    ))
    await db_session.commit()

    class CapturingAgentSession:
        event_context = None

        def __init__(self, *args, **kwargs):
            pass

        async def chat(self, message, *, event_context=None):
            CapturingAgentSession.event_context = event_context
            return "基于事件证据的回答"

    monkeypatch.setattr(agent_routes, "AgentSession", CapturingAgentSession)

    response = await api_client.post(
        "/api/v1/agent/chat",
        json={"message": "请梳理风险依据", "event_id": event.id},
        headers={"X-Auth-Token": token},
    )

    assert response.status_code == 200
    payload = response.json()["data"]
    assert CapturingAgentSession.event_context["event_id"] == event.id
    assert payload["event_id"] == event.id
    assert payload["citations"][0]["post_id"] == 951
    assert payload["citations"][0]["url"] == "/posts/951"


async def test_event_context_persists_when_conversation_is_resumed(
    api_client,
    db_session,
    monkeypatch,
):
    token = "agent-persistent-event"
    event = PublicOpinionEvent(
        title="学院培养方案讨论",
        risk_level="medium",
        college_relevance=1,
        first_seen_at=datetime(2026, 8, 20, 9),
        last_activity_at=datetime(2026, 8, 20, 10),
    )
    post = Post(
        id=952,
        user_id=2,
        name="信息科学学院培养方案调整讨论。",
        createtime=datetime(2026, 8, 20, 9),
    )
    db_session.add_all([
        User(token_hash=digest_token(token), role="analyst"),
        event,
        post,
    ])
    await db_session.flush()
    db_session.add(EventMember(
        event_id=event.id,
        post_id=post.id,
        similarity=0.9,
        reason="培养方案主题一致",
    ))
    await db_session.commit()

    class CapturingAgentSession:
        contexts = []

        def __init__(self, *args, **kwargs):
            pass

        async def chat(self, message, *, event_context=None):
            CapturingAgentSession.contexts.append(event_context)
            return "持续跟踪回答"

    monkeypatch.setattr(agent_routes, "AgentSession", CapturingAgentSession)
    first = await api_client.post(
        "/api/v1/agent/chat",
        json={"message": "开始研判", "event_id": event.id},
        headers={"X-Auth-Token": token},
    )
    conversation_id = first.json()["data"]["conversation_id"]

    resumed = await api_client.post(
        "/api/v1/agent/chat",
        json={"message": "继续说说", "conversation_id": conversation_id},
        headers={"X-Auth-Token": token},
    )

    assert resumed.status_code == 200
    assert resumed.json()["data"]["event_id"] == event.id
    assert [item["event_id"] for item in CapturingAgentSession.contexts] == [
        event.id,
        event.id,
    ]
