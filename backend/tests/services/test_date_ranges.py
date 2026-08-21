"""日期边界规则测试。

Author: Rahab
"""

from datetime import date, datetime

from app.services.date_ranges import inclusive_day_end, period_bounds


def test_date_only_upper_bound_includes_the_whole_day():
    assert inclusive_day_end(date(2026, 8, 16)) == datetime(
        2026,
        8,
        16,
        23,
        59,
        59,
        999_999,
    )


def test_today_period_starts_at_local_midnight():
    now = datetime(2026, 8, 16, 14, 30, 12)

    start, end = period_bounds("today", now=now)

    assert start == datetime(2026, 8, 16)
    assert end == now
