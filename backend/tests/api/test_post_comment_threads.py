"""帖子详情评论线程接口测试。

Author: Rahab
"""

from datetime import datetime, timedelta

from app.models.post import Comment, Post
from app.models.user import User
from app.services.auth_tokens import digest_token


async def test_post_detail_groups_replies_and_marks_post_author(
    api_client,
    db_session,
):
    token = "post-comment-thread-viewer"
    created_at = datetime(2026, 8, 28, 9, 0)
    post = Post(
        id=701,
        user_id=50,
        name="评论线程测试帖",
        createtime=created_at,
        commentsum=3,
    )
    root = Comment(
        id=801,
        post_id=post.id,
        user_id=10,
        username="同学甲",
        name="一级评论",
        createtime=created_at,
    )
    author_reply = Comment(
        id=802,
        post_id=post.id,
        user_id=post.user_id,
        username="发帖同学",
        name="贴主回复",
        root_comment_id=root.id,
        reply_to_user_id=root.user_id,
        reply_to_username=root.username,
        createtime=created_at + timedelta(minutes=1),
    )
    follow_up = Comment(
        id=803,
        post_id=post.id,
        user_id=11,
        username="同学乙",
        name="继续回复贴主",
        root_comment_id=root.id,
        reply_to_user_id=post.user_id,
        reply_to_username=author_reply.username,
        createtime=created_at + timedelta(minutes=2),
    )
    db_session.add_all(
        [
            User(token_hash=digest_token(token), role="viewer"),
            post,
            root,
            author_reply,
            follow_up,
        ]
    )
    await db_session.commit()

    response = await api_client.get(
        "/api/v1/posts/701",
        headers={"X-Auth-Token": token},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["comment_count"] == 3
    assert len(data["comments"]) == 1
    assert data["comments"][0]["id"] == root.id
    assert data["comments"][0]["is_post_author"] is False
    assert [reply["id"] for reply in data["comments"][0]["replies"]] == [
        author_reply.id,
        follow_up.id,
    ]
    assert data["comments"][0]["replies"][0]["is_post_author"] is True
    assert data["comments"][0]["replies"][0]["reply_to"] == {
        "user_id": root.user_id,
        "username": root.username,
    }
    assert data["comments"][0]["replies"][1]["reply_to"]["username"] == (
        author_reply.username
    )
