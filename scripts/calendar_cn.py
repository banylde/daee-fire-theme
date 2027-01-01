# A 股交易日：周末休市，并叠加上交所公布的节假日休市。
# 2026 年依据上证公告〔2025〕45 号；2027 年依据上交所 2026-12-23 通知。
# 周末补班若未出现在休市表里，仍按周末休市，不把普通工作日猜成开市。
import datetime as dt

# 上交所节假日休市（含连休日，不含普通周末）。来源见文件头。
SSE_CLOSED = {
    # 2026
    "2026-01-01", "2026-01-02", "2026-01-03",
    "2026-02-15", "2026-02-16", "2026-02-17", "2026-02-18", "2026-02-19",
    "2026-02-20", "2026-02-21", "2026-02-22", "2026-02-23",
    "2026-04-04", "2026-04-05", "2026-04-06",
    "2026-05-01", "2026-05-02", "2026-05-03", "2026-05-04", "2026-05-05",
    "2026-06-19", "2026-06-20", "2026-06-21",
    "2026-09-25", "2026-09-26", "2026-09-27",
    "2026-10-01", "2026-10-02", "2026-10-03", "2026-10-04", "2026-10-05",
    "2026-10-06", "2026-10-07",
    # 2027
    "2027-01-01", "2027-01-02", "2027-01-03",
    "2027-02-05", "2027-02-06", "2027-02-07", "2027-02-08", "2027-02-09",
    "2027-02-10", "2027-02-11", "2027-02-12", "2027-02-13",
    "2027-04-03", "2027-04-04", "2027-04-05",
    "2027-05-01", "2027-05-02", "2027-05-03", "2027-05-04", "2027-05-05",
    "2027-06-09",
    "2027-09-15",
    "2027-10-01", "2027-10-02", "2027-10-03", "2027-10-04", "2027-10-05",
    "2027-10-06", "2027-10-07",
}


def parse_day(value):
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    return dt.date.fromisoformat(str(value)[:10])


def is_weekend(day):
    return parse_day(day).weekday() >= 5


def is_holiday(day):
    return parse_day(day).isoformat() in SSE_CLOSED


def is_trading_day(day):
    """交易日：非周末且不在上交所节假日休市表。"""
    d = parse_day(day)
    return d.weekday() < 5 and d.isoformat() not in SSE_CLOSED


def next_session(iso, inclusive=False):
    """iso 之后（或含当日）的下一个 A 股交易日。落入休市则顺延。"""
    d = parse_day(iso)
    if not inclusive:
        d += dt.timedelta(days=1)
    for _ in range(40):
        if is_trading_day(d):
            return d.isoformat()
        d += dt.timedelta(days=1)
    raise RuntimeError("40 日内找不到下一个交易日：%s" % iso)


def next_weekday(iso):
    """兼容旧名：已改为跳过周末和上交所休市日。"""
    return next_session(iso)
