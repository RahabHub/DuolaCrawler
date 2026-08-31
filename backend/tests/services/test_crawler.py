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


def test_attention_bucket_growth_requests_ai_reanalysis():
    assert crawler.should_reanalyze_for_engagement(
        old_comments=4,
        new_comments=18,
        old_shares=1,
        new_shares=10,
        old_hot=700,
        new_hot=4047,
    ) is True


def test_minor_metric_change_does_not_request_ai_reanalysis():
    assert crawler.should_reanalyze_for_engagement(
        old_comments=2,
        new_comments=3,
        old_shares=0,
        new_shares=0,
        old_hot=300,
        new_hot=340,
    ) is False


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

    async def fake_sync(
        db,
        post_id,
        expected_count=None,
        reconcile=False,
        **kwargs,
    ):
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


async def test_comment_sync_saves_new_reply_under_a_known_parent(
    db_session,
    monkeypatch,
):
    post = Post(
        id=24,
        user_id=1,
        name="旧评论收到新回复的帖子",
        createtime=datetime(2026, 8, 1),
        commentsum=2,
    )
    db_session.add_all([
        post,
        Comment(id=401, post_id=24, name="已同步的父评论"),
    ])
    await db_session.commit()

    def fake_get(url, *, headers, params, timeout):
        return _FakeResponse({
            "data": {
                "comments": [
                    {
                        "id": 401,
                        "user_id": 7,
                        "username": "父评论者",
                        "name": "已同步的父评论",
                        "comments": [
                            {
                                "id": 402,
                                "user_id": 9,
                                "username": "新回复者",
                                "name": "这是刚出现的嵌套回复",
                                "comments_id": 401,
                                "touser_id": 7,
                                "touser": {"nickname": "父评论者"},
                                "createtime": 1_700_000_100,
                            },
                        ],
                    },
                ],
            },
        })

    monkeypatch.setattr(crawler.requests, "get", fake_get)

    result = await crawler.sync_post_comments(
        db_session,
        post_id=24,
        expected_count=2,
    )

    reply = await db_session.get(Comment, 402)
    parent = await db_session.get(Comment, 401)
    assert result.new_count == 1
    assert result.needs_reconciliation is False
    assert parent is not None
    assert parent.user_id == 7
    assert parent.username == "父评论者"
    assert parent.root_comment_id is None
    assert reply is not None
    assert reply.post_id == 24
    assert reply.name == "这是刚出现的嵌套回复"
    assert reply.root_comment_id == 401
    assert reply.reply_to_user_id == 7
    assert reply.reply_to_username == "父评论者"


async def test_comment_count_growth_scans_past_known_parent_pages(
    db_session,
    monkeypatch,
):
    post = Post(
        id=25,
        user_id=1,
        name="较早父评论收到回复的帖子",
        createtime=datetime(2026, 8, 1),
        commentsum=3,
    )
    db_session.add_all([
        post,
        Comment(id=501, post_id=25, name="第一页父评论"),
        Comment(id=502, post_id=25, name="第二页父评论"),
    ])
    await db_session.commit()
    requested_start_ids = []
    pages = {
        0: [{"id": 501, "name": "第一页父评论"}],
        501: [
            {
                "id": 502,
                "name": "第二页父评论",
                "comments": [
                    {"id": 503, "name": "第二页父评论下的新回复"},
                ],
            },
        ],
    }

    def fake_get(url, *, headers, params, timeout):
        start_id = params["startid"]
        requested_start_ids.append(start_id)
        return _FakeResponse({"data": {"comments": pages[start_id]}})

    monkeypatch.setattr(crawler.requests, "get", fake_get)

    result = await crawler.sync_post_comments(
        db_session,
        post_id=25,
        expected_count=3,
    )

    assert result.new_count == 1
    assert result.needs_reconciliation is False
    assert requested_start_ids == [0, 501]
    assert await db_session.get(Comment, 503) is not None


async def test_list_observation_keeps_remote_count_current_when_sync_fails(
    db_session,
    monkeypatch,
):
    post = Post(
        id=26,
        user_id=1,
        name="评论同步临时失败的帖子",
        createtime=datetime(2026, 8, 1),
        commentsum=2,
        remote_comment_count=2,
    )
    db_session.add_all([
        post,
        Comment(id=601, post_id=26, name="旧评论一"),
        Comment(id=602, post_id=26, name="旧评论二"),
    ])
    await db_session.commit()
    raw = _raw_post(26)
    raw["commentsum"] = 3

    def fake_get(url, *, headers, params, timeout):
        if url.endswith("/user/getHomeFreshkey"):
            return _FakeResponse({"data": {"freshKey": "fresh"}})
        return _FakeResponse({"data": {"posts": [raw]}})

    async def failing_sync(*args, **kwargs):
        raise RuntimeError("上游评论接口暂时不可用")

    monkeypatch.setattr(crawler.requests, "get", fake_get)
    monkeypatch.setattr(crawler, "sync_post_comments", failing_sync)

    await crawler.crawl_posts(db_session, page_size=1, max_pages=1)

    await db_session.refresh(post)
    assert post.commentsum == 3
    assert post.remote_comment_count == 3


async def test_historical_recheck_caps_total_comment_page_requests(
    db_session,
    monkeypatch,
):
    posts = [
        Post(
            id=post_id,
            user_id=1,
            name=f"待对账帖子 {post_id}",
            createtime=datetime(2026, 7, 1),
            commentsum=10,
            remote_comment_count=10,
        )
        for post_id in (27, 28)
    ]
    db_session.add_all(posts)
    await db_session.commit()
    requested_pages = []
    page_numbers = {27: 0, 28: 0}

    def fake_get(url, *, headers, params, timeout):
        post_id = params["pId"]
        page_numbers[post_id] += 1
        page_number = page_numbers[post_id]
        requested_pages.append((post_id, params["startid"]))
        return _FakeResponse({
            "data": {
                "comments": [
                    {
                        "id": post_id * 100 + page_number,
                        "name": f"第 {page_number} 页评论",
                    },
                ],
            },
        })

    monkeypatch.setattr(crawler.requests, "get", fake_get)

    await crawler.recheck_historical_comments(db_session, request_budget=3)

    assert len(requested_pages) == 3


async def test_comment_structure_backfill_resumes_from_persisted_cursor(
    db_session,
    monkeypatch,
):
    post = Post(
        id=29,
        user_id=88,
        name="需要自动补齐评论关系的帖子",
        createtime=datetime(2026, 7, 1),
        commentsum=2,
    )
    db_session.add_all([
        post,
        Comment(id=701, post_id=29, name="已有一级评论"),
        Comment(id=702, post_id=29, name="已有回复"),
    ])
    await db_session.commit()
    requested_start_ids = []
    pages = {
        0: [
            {
                "id": 701,
                "user_id": 31,
                "username": "一级评论者",
                "name": "已有一级评论",
                "comments": [
                    {
                        "id": 702,
                        "user_id": 88,
                        "username": "贴主昵称",
                        "name": "已有回复",
                        "comments_id": 701,
                        "touser_id": 31,
                        "touser": {"nickname": "一级评论者"},
                    },
                ],
            },
        ],
        701: [],
    }

    def fake_get(url, *, headers, params, timeout):
        start_id = params["startid"]
        requested_start_ids.append(start_id)
        return _FakeResponse({"data": {"comments": pages[start_id]}})

    monkeypatch.setattr(crawler.requests, "get", fake_get)

    first = await crawler.backfill_comment_structures(
        db_session,
        request_budget=1,
    )
    await db_session.refresh(post)
    assert first == (1, 1)
    assert post.comment_structure_cursor == 701
    assert post.comment_structure_synced_at is None

    second = await crawler.backfill_comment_structures(
        db_session,
        request_budget=1,
    )
    await db_session.refresh(post)
    reply = await db_session.get(Comment, 702)
    assert second == (1, 1)
    assert requested_start_ids == [0, 701]
    assert post.comment_structure_cursor == 0
    assert post.comment_structure_synced_at is not None
    assert reply is not None
    assert reply.root_comment_id == 701
    assert reply.reply_to_username == "一级评论者"


async def test_crawl_cycle_shares_comment_budget_with_structure_backfill(
    db_session,
    monkeypatch,
):
    budgets = {}

    async def no_topics(db):
        return 0

    async def no_posts(db):
        return 0, 0

    async def no_hot_ranking(db):
        return 0

    async def fake_backfill(db, *, request_budget):
        budgets["structure"] = request_budget
        return 2, 3

    async def fake_recheck(db, *, request_budget):
        budgets["recheck"] = request_budget
        return 4, 1

    monkeypatch.setattr(crawler, "crawl_topics", no_topics)
    monkeypatch.setattr(crawler, "crawl_posts", no_posts)
    monkeypatch.setattr(crawler, "crawl_hot_ranking", no_hot_ranking)
    monkeypatch.setattr(crawler, "backfill_comment_structures", fake_backfill)
    monkeypatch.setattr(crawler, "recheck_historical_comments", fake_recheck)

    result = await crawler.run_crawl_cycle(db_session)

    assert budgets == {"structure": 3, "recheck": 7}
    assert result["comment_structures_rechecked"] == 2
    assert result["comment_structure_pages"] == 3
    assert result["comments_rechecked"] == 4
    assert result["comments_new"] == 1
