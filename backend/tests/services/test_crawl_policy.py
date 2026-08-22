"""爬虫翻页与回访策略测试。

Author: Rahab
"""

from datetime import datetime, timedelta
from types import SimpleNamespace

from app.services.crawl_policy import (
    next_crawl_backoff,
    is_comment_recheck_due,
    next_page_cursor,
)


def test_next_cursor_uses_last_post_id():
    posts = [{"id": 9}, {"id": 7}]

    assert next_page_cursor(posts, current_cursor=-1) == 7


def test_repeated_cursor_stops_pagination():
    assert next_page_cursor([{"id": 7}], current_cursor=7) is None


def test_old_college_risk_post_is_rechecked_daily():
    now = datetime(2026, 8, 16, 12)
    post = SimpleNamespace(
        createtime=now - timedelta(days=30),
        comments_last_checked_at=now - timedelta(hours=25),
        is_xinke_relevant=True,
        risk_level="high",
        hot=80,
    )

    assert is_comment_recheck_due(post, now=now) is True


def test_recent_post_is_not_rechecked_before_eight_minutes():
    now = datetime(2026, 8, 16, 12)
    post = SimpleNamespace(
        createtime=now - timedelta(hours=2),
        comments_last_checked_at=now - timedelta(minutes=5),
        is_xinke_relevant=False,
        risk_level="none",
        hot=1,
    )

    assert is_comment_recheck_due(post, now=now) is False


def test_comment_count_mismatch_is_rechecked_without_waiting_for_interval():
    now = datetime(2026, 8, 16, 12)
    post = SimpleNamespace(
        createtime=now - timedelta(days=30),
        comments_last_checked_at=now - timedelta(minutes=31),
        remote_comment_count=4,
        commentsum=4,
        comments=[object(), object()],
        is_xinke_relevant=False,
        risk_level="none",
        hot=1,
    )

    assert is_comment_recheck_due(post, now=now) is True


def test_crawl_backoff_opens_after_three_failures_and_caps_at_six_hours():
    assert next_crawl_backoff(2) is None
    assert next_crawl_backoff(3) == timedelta(minutes=15)
    assert next_crawl_backoff(4) == timedelta(minutes=30)
    assert next_crawl_backoff(20) == timedelta(hours=6)
