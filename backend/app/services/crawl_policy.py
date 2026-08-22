"""爬虫翻页与历史回访策略。

策略函数保持无网络、无数据库依赖，便于验证游标边界与调度规则。

Author: Rahab
"""

from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any


def next_crawl_backoff(failure_count: int) -> timedelta | None:
    """返回连续失败后的熔断时长，前三次以内保持正常调度。"""
    if failure_count < 3:
        return None
    minutes = min(15 * (2 ** (failure_count - 3)), 6 * 60)
    return timedelta(minutes=minutes)


def next_page_cursor(
    posts: Sequence[Mapping[str, Any]],
    current_cursor: int,
) -> int | None:
    """返回下一页游标；响应为空、缺少 ID 或游标未前进时停止。"""
    if not posts:
        return None

    last_post_id = posts[-1].get("id")
    if not isinstance(last_post_id, int) or last_post_id == current_cursor:
        return None
    return last_post_id


def comment_recheck_interval(post: Any, *, now: datetime) -> timedelta:
    """根据帖子年龄、学院关联和风险决定评论回访间隔。"""
    created_at = getattr(post, "createtime", now) or now
    age = max(now - created_at, timedelta())
    if age <= timedelta(days=1):
        return timedelta(minutes=8)
    if age <= timedelta(days=7):
        return timedelta(hours=1)
    important = (
        bool(getattr(post, "is_xinke_relevant", False))
        or getattr(post, "risk_level", "none") in {"critical", "high", "medium"}
        or float(getattr(post, "hot", 0) or 0) >= 50
    )
    return timedelta(days=1) if important else timedelta(days=7)


def is_comment_recheck_due(post: Any, *, now: datetime | None = None) -> bool:
    """判断帖子是否进入本轮历史评论回访预算。"""
    current = now or datetime.now()
    checked_at = getattr(post, "comments_last_checked_at", None)
    if checked_at is None:
        return True
    interval = comment_recheck_interval(post, now=current)
    expected_count = getattr(post, "remote_comment_count", None)
    if expected_count is None:
        expected_count = getattr(post, "commentsum", None)
    local_comments = getattr(post, "comments", None)
    if (
        expected_count is not None
        and local_comments is not None
        and len(local_comments) < int(expected_count)
    ):
        # 存在数量缺口时加快对账，但保留最小间隔以控制上游请求频率。
        interval = min(interval, timedelta(minutes=30))
    return current - checked_at >= interval
