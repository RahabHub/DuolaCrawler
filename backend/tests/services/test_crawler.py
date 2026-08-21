"""爬虫请求序列与增量同步测试。

Author: Rahab
"""

from datetime import datetime

from app.models.post import Comment, Post
from app.services import crawler


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


def _raw_post(post_id: int) -> dict:
    return {
        "id": post_id,
        "user_id": post_id,
        "name": "测试帖子",
        "createtime": 1_700_000_000,
        "commentsum": 0,
        "user": {"nickname": "同学"},
    }


async def test_crawl_posts_advances_lastindex_for_each_page(
    db_session,
    monkeypatch,
):
    requested_cursors = []
    pages = {
        -1: [_raw_post(9), _raw_post(8)],
        8: [_raw_post(7), _raw_post(6)],
        6: [],
    }

    def fake_get(url, *, headers, params, timeout):
        if url.endswith("/user/getHomeFreshkey"):
            return _FakeResponse({"data": {"freshKey": "fresh"}})
        cursor = params["lastindex"]
        requested_cursors.append(cursor)
        return _FakeResponse({"data": {"posts": pages[cursor]}})

    monkeypatch.setattr(crawler.requests, "get", fake_get)

    await crawler.crawl_posts(db_session, page_size=2, max_pages=3)

    assert requested_cursors == [-1, 8, 6]


async def test_comment_sync_starts_from_latest_and_stops_at_known_comment(
    db_session,
    monkeypatch,
):
    post = Post(
        id=20,
        user_id=1,
        name="需要回访的历史帖子",
        createtime=datetime(2026, 8, 1),
        commentsum=3,
    )
    db_session.add_all([
        post,
        Comment(id=101, post_id=20, name="已同步评论"),
    ])
    await db_session.commit()
    requested_start_ids = []

    def fake_get(url, *, headers, params, timeout):
        requested_start_ids.append(params["startid"])
        return _FakeResponse({
            "data": {
                "comments": [
                    {"id": 103, "name": "新评论三"},
                    {"id": 102, "name": "新评论二"},
                    {"id": 101, "name": "已同步评论"},
                ],
            },
        })

    monkeypatch.setattr(crawler.requests, "get", fake_get)

    result = await crawler.sync_post_comments(
        db_session,
        post_id=20,
        expected_count=3,
    )

    assert result.new_count == 2
    assert result.reached_known_comment is True
    assert result.needs_reconciliation is False
    assert requested_start_ids == [0]
    await db_session.refresh(post)
    assert post.remote_comment_count == 3
    assert post.comments_last_checked_at is not None


async def test_comment_reconciliation_scans_past_known_comment_to_fill_gap(
    db_session,
    monkeypatch,
):
    post = Post(
        id=21,
        user_id=1,
        name="存在历史缺口的帖子",
        createtime=datetime(2026, 8, 1),
        commentsum=5,
    )
    db_session.add_all([
        post,
        Comment(id=104, post_id=21, name="已同步的较新评论"),
        Comment(id=101, post_id=21, name="已同步的较早评论"),
    ])
    await db_session.commit()
    requested_start_ids = []
    pages = {
        0: [
            {"id": 105, "name": "最新评论"},
            {"id": 104, "name": "已同步的较新评论"},
            {"id": 103, "name": "此前遗漏的评论"},
        ],
        103: [
            {"id": 102, "name": "此前遗漏的更早评论"},
            {"id": 101, "name": "已同步的较早评论"},
        ],
    }

    def fake_get(url, *, headers, params, timeout):
        start_id = params["startid"]
        requested_start_ids.append(start_id)
        return _FakeResponse({"data": {"comments": pages[start_id]}})

    monkeypatch.setattr(crawler.requests, "get", fake_get)

    result = await crawler.sync_post_comments(
        db_session,
        post_id=21,
        expected_count=5,
        reconcile=True,
    )

    assert result.new_count == 3
    assert result.needs_reconciliation is False
    assert requested_start_ids == [0, 103]
    await db_session.refresh(post)
    assert post.comments_last_reconciled_at is not None


async def test_historical_recheck_enables_reconciliation_for_count_mismatch(
    db_session,
    monkeypatch,
):
    post = Post(
        id=22,
        user_id=1,
        name="评论数需要对账的帖子",
        createtime=datetime(2026, 7, 1),
        commentsum=3,
        remote_comment_count=3,
        is_xinke_relevant=True,
    )
    db_session.add_all([
        post,
        Comment(id=201, post_id=22, name="本地仅有一条"),
    ])
    await db_session.commit()
    calls = []

    async def fake_sync(db, post_id, expected_count=None, reconcile=False):
        calls.append((post_id, expected_count, reconcile))
        return crawler.CommentSyncResult(0, 1, False, True)

    monkeypatch.setattr(crawler, "sync_post_comments", fake_sync)

    await crawler.recheck_historical_comments(db_session, request_budget=1)

    assert calls == [(22, 3, True)]


async def test_comment_sync_accepts_local_archive_when_upstream_count_shrinks(
    db_session,
    monkeypatch,
):
    post = Post(
        id=23,
        user_id=1,
        name="上游评论被删除的帖子",
        createtime=datetime(2026, 8, 1),
        commentsum=1,
    )
    db_session.add_all([
        post,
        Comment(id=301, post_id=23, name="永久保留评论一"),
        Comment(id=302, post_id=23, name="永久保留评论二"),
    ])
    await db_session.commit()

    def fake_get(url, *, headers, params, timeout):
        return _FakeResponse({"data": {"comments": []}})

    monkeypatch.setattr(crawler.requests, "get", fake_get)

    result = await crawler.sync_post_comments(
        db_session,
        post_id=23,
        expected_count=1,
    )

    assert result.needs_reconciliation is False
    await db_session.refresh(post)
    assert post.comments_last_reconciled_at is not None
