"""AI 事件工具的证据引用测试。

Author: Rahab
"""

from datetime import datetime

from app.models.event import EventTimelineNode, PublicOpinionEvent
from app.services.agent import _tool_get_event_timeline


async def test_event_timeline_tool_returns_clickable_evidence(db_session):
    event = PublicOpinionEvent(
        title="课程调整事件",
        first_seen_at=datetime(2026, 8, 16, 10),
        last_activity_at=datetime(2026, 8, 16, 11),
    )
    db_session.add(event)
    await db_session.flush()
    db_session.add(EventTimelineNode(
        event_id=event.id,
        occurred_at=datetime(2026, 8, 16, 10),
        node_type="first_seen",
        title="首次出现",
        evidence={"post_ids": [501]},
    ))
    await db_session.commit()

    result = await _tool_get_event_timeline(db_session, event.id)

    assert result["event_url"] == f"/events/{event.id}"
    assert result["timeline"][0]["evidence_urls"] == ["/posts/501"]
