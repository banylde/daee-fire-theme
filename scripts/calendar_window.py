"""滚动两个自然月窗口。含起止日，交易日按 A 股日历，不固定 40/60 个交易日。"""
from __future__ import annotations
import datetime as dt


def add_calendar_months(day, months):
    """按日历加减整月。目标月没有同一日时，落到该月最后一天。"""
    if not isinstance(day, dt.date):
        day = dt.date.fromisoformat(str(day)[:10])
    months = int(months)
    y = day.year
    m = day.month + months
    while m <= 0:
        m += 12
        y -= 1
    while m > 12:
        m -= 12
        y += 1
    if m == 12:
        last = dt.date(y + 1, 1, 1) - dt.timedelta(days=1)
    else:
        last = dt.date(y, m + 1, 1) - dt.timedelta(days=1)
    return dt.date(y, m, min(day.day, last.day))


def rolling_n_calendar_months(asof, months=2):
    """截至 asof（最近已收盘交易日）往回滚动 months 个自然月，起止日均含。"""
    if not isinstance(asof, dt.date):
        asof = dt.date.fromisoformat(str(asof)[:10])
    start = add_calendar_months(asof, -int(months))
    return {
        "asof": asof.isoformat(),
        "start": start.isoformat(),
        "end": asof.isoformat(),
        "inclusive": True,
        "unit": "calendar_months",
        "months": int(months),
        "note": "滚动两个自然月，起止日均含；落在窗口内的交易日由 A 股日历决定，不预先固定 40 或 60 个交易日。",
    }


def sessions_in_window(calendar, start, end):
    start = str(start)[:10]
    end = str(end)[:10]
    out = []
    seen = set()
    for d in calendar or []:
        day = str(d)[:10]
        if len(day) != 10:
            continue
        if start <= day <= end and day not in seen:
            seen.add(day)
            out.append(day)
    return out
