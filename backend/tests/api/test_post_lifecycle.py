"""帖子长期保留、软删除与恢复测试。

Author: Rahab
"""

from datetime import datetime

from app.models.post import Post
from app.models.user import User
from app.services.auth_tokens import digest_token


async def test_admin_can_soft_delete_and_restore_post(api_client, db_session):
    token = "post-lifecycle-admin"
    admin = User(token_hash=digest_token(token), role="admin")
    post = Post(
        id=601,
        user_id=1,
        name="保留原始数据的帖子",
        createtime=datetime(2026, 8, 16),
    )
    db_session.add_all([admin, post])
    await db_session.commit()
    headers = {"X-Auth-Token": token}

    deleted = await api_client.delete("/api/v1/posts/601", headers=headers)
    hidden = await api_client.get("/api/v1/posts/601", headers=headers)
    restored = await api_client.post("/api/v1/posts/601/restore", headers=headers)
    visible = await api_client.get("/api/v1/posts/601", headers=headers)

    assert deleted.status_code == 200
    assert hidden.status_code == 404
    assert restored.status_code == 200
    assert visible.status_code == 200
