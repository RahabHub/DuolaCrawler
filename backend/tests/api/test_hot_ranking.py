"""真实热榜接口测试。

Author: Rahab
"""

from datetime import datetime, timedelta

from app.models.post import HotRankingSnapshot, Post
from app.models.user import User
from app.services.auth_tokens import digest_token


async def test_hot_ranking_returns_latest_upstream_snapshot(
    api_client,
    db_session,
):
    token = "hot-ranking-viewer"
    now = datetime(2026, 8, 31, 12)
    db_session.add_all([
        User(token_hash=digest_token(token), role="viewer"),
        Post(
            id=901,
            user_id=1,
            name="数据库中的完整标题",
            createtime=now - timedelta(hours=1),
            hot=6000,
            commentsum=30,
            risk_level="high",
        ),
        HotRankingSnapshot(
            rank_position=1,
            post_id=901,
            post_title="上游截断标题",
            hot_score=6000,
            ranking_type="realtime",
            snapshot_time=now,
        ),
        HotRankingSnapshot(
            rank_position=1,
            post_id=800,
            post_title="过期榜单",
            hot_score=9000,
            ranking_type="realtime",
            snapshot_time=now - timedelta(minutes=5),
        ),
    ])
    await db_session.commit()

    response = await api_client.get(
        "/api/v1/dashboard/hot-ranking",
        headers={"X-Auth-Token": token},
    )

    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["snapshot_time"] == now.isoformat()
    assert payload["items"] == [{
        "rank": 1,
        "post_id": 901,
        "title": "数据库中的完整标题",
        "hot_score": 6000.0,
        "commentsum": 30,
        "risk_level": "high",
        "is_xinke_relevant": False,
    }]
