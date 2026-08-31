"""AI 事件工具的证据引用测试。

Author: Rahab
"""

from datetime import datetime

from app.models.event import EventTimelineNode, PublicOpinionEvent
from app.models.post import Post
from app.services.agent import _tool_get_event_timeline, _tool_search_posts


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


async def test_post_search_uses_any_keyword_for_event_discovery(db_session):
    db_session.add_all([
        Post(
            id=511,
            user_id=1,
            name="军训拉歌出现争议",
            createtime=datetime(2026, 8, 30, 10),
        ),
        Post(
            id=512,
            user_id=2,
            name="男女观点冲突仍在发酵",
            createtime=datetime(2026, 8, 30, 11),
        ),
        Post(
            id=513,
            user_id=3,
            name="食堂今日菜单",
            createtime=datetime(2026, 8, 30, 12),
        ),
    ])
    await db_session.commit()

    result = await _tool_search_posts(db_session, keyword="军训 男女")

    assert {item["id"] for item in result["posts"]} == {511, 512}
    assert all(item["post_url"].startswith("/posts/") for item in result["posts"])
