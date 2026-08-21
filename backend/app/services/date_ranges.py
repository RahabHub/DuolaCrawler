"""统一的本地日期与快捷周期边界。

Author: Rahab
"""

from datetime import date, datetime, time, timedelta


def inclusive_day_end(value: date | datetime) -> datetime:
    """把日期扩展为当天最后一个可表示的微秒。"""
    day = value.date() if isinstance(value, datetime) else value
    return datetime.combine(day, time.max)


def parse_date_start(value: str) -> datetime:
    """解析 ``YYYY-MM-DD`` 为本地日开始。"""
    return datetime.strptime(value, "%Y-%m-%d")


def parse_date_end(value: str) -> datetime:
    """解析 ``YYYY-MM-DD`` 为包含整日的上界。"""
    return inclusive_day_end(parse_date_start(value))


def period_bounds(
    period: str,
    *,
    now: datetime | None = None,
) -> tuple[datetime, datetime]:
    """返回快捷周期的本地起止时间。"""
    current = now or datetime.now()
    if period == "today":
        start = datetime.combine(current.date(), time.min)
    elif period == "week":
        start = current - timedelta(days=7)
    elif period == "month":
        start = current - timedelta(days=30)
    else:
        raise ValueError("不支持的快捷周期")
    return start, current
