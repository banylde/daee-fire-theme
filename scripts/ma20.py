"""20 日收盘简单均线。前复权，停牌缺K不填补。"""
from __future__ import annotations


ADJ = "前复权"
WINDOW = 20


def bars_to_map(bars):
    out = {}
    for b in bars or []:
        if not isinstance(b, dict):
            continue
        day = str(b.get("date") or "")[:10]
        try:
            close = float(b.get("close"))
        except (TypeError, ValueError):
            continue
        if len(day) == 10 and close > 0:
            out[day] = close
    return out


def ma20_check(bars, asof, window=WINDOW, calendar=None):
    """信号日收盘必须存在。取 asof 及之前最近 window 根实际收盘。

    停牌口径：交易日历中若某日没有收盘，不以前收盘填充；因此可能凑不满 20 根，结果为不通过。
    复权口径：调用方须传入同一套前复权收盘（东财 fqt=1 / 腾讯 qfq）。
    close > MA20 才通过；等于或低于均线不通过。
    """
    asof = str(asof or "")[:10]
    empty = {
        "pass": False, "close": None, "ma20": None, "n": 0,
        "asof": asof, "last_bar": None, "window": window, "adj": ADJ,
        "reason": "",
    }
    if len(asof) != 10:
        empty["reason"] = "信号日期缺失，不能计算均线"
        return empty
    cmap = bars_to_map(bars)
    if calendar:
        sessions = [str(d)[:10] for d in calendar if str(d)[:10] <= asof]
        if asof not in sessions:
            empty["reason"] = "信号日 %s 不在交易日历中" % asof
            return empty
        # 用日历检查：asof 必须有收盘；向前数 window 个交易日，缺一根就不通过
        if asof not in cmap:
            empty["reason"] = "信号日 %s 无收盘（停牌或缺K），不能通过" % asof
            return empty
        if len(sessions) < window:
            empty["n"] = sum(1 for d in sessions if d in cmap)
            empty["close"] = cmap.get(asof)
            empty["last_bar"] = asof
            empty["reason"] = "交易日历在信号日及之前不足 %d 个交易日（仅 %d）" % (window, len(sessions))
            return empty
        need = sessions[-window:]
        missing = [d for d in need if d not in cmap]
        closes = [cmap[d] for d in need if d in cmap]
        empty["n"] = len(closes)
        empty["close"] = cmap[asof]
        empty["last_bar"] = asof
        if missing:
            empty["reason"] = "近 %d 个交易日缺 %d 根收盘（停牌或缺K，不填补），不能通过" % (window, len(missing))
            return empty
        ma = sum(closes) / float(window)
        empty["ma20"] = round(ma, 4)
        if empty["close"] > ma:
            empty["pass"] = True
            empty["reason"] = "收盘 %.4f 高于 20 日均线 %.4f（前复权，可择机，非自动买入）" % (empty["close"], ma)
        else:
            empty["reason"] = "收盘 %.4f 等于或低于 20 日均线 %.4f，不能新增买入" % (empty["close"], ma)
        return empty
    # 无日历时：必须有 asof 收盘，且 asof 为序列最后一根，再取最近 window 根
    dates = sorted(cmap)
    if asof not in cmap:
        empty["reason"] = "信号日 %s 无收盘（停牌或缺K），不能通过" % asof
        return empty
    before = [d for d in dates if d <= asof]
    empty["close"] = cmap[asof]
    empty["last_bar"] = before[-1] if before else None
    if not before or before[-1] != asof:
        empty["reason"] = "信号日不是可用K线的最后一根，不能通过"
        return empty
    if len(before) < window:
        empty["n"] = len(before)
        empty["reason"] = "日K不足 %d 根（仅 %d 根），不能通过" % (window, len(before))
        return empty
    use = before[-window:]
    ma = sum(cmap[d] for d in use) / float(window)
    empty["n"] = window
    empty["ma20"] = round(ma, 4)
    if empty["close"] > ma:
        empty["pass"] = True
        empty["reason"] = "收盘 %.4f 高于 20 日均线 %.4f（前复权，可择机，非自动买入）" % (empty["close"], ma)
    else:
        empty["reason"] = "收盘 %.4f 等于或低于 20 日均线 %.4f，不能新增买入" % (empty["close"], ma)
    return empty


def freshness_check(data_date, last_session):
    data_date = str(data_date or "")[:10]
    last_session = str(last_session or "")[:10]
    if not data_date:
        return False, "筛选数据日期缺失，视为不新鲜"
    if not last_session:
        return False, "最近交易日未知，不能确认数据是否新鲜"
    if data_date != last_session:
        return False, "数据日 %s 不是最近已收盘交易日 %s，不能作为新增买入依据" % (data_date, last_session)
    return True, "数据日 %s 与最近已收盘交易日一致" % data_date


def em_secid(code):
    c = str(code or "").zfill(6)
    if c.startswith(("6", "9")):
        return "1." + c
    return "0." + c


def fetch_qfq_bars(code, lmt=60, end="20500101", getter=None):
    """东财日K，fqt=1 前复权。getter 可注入，便于测试不联网。"""
    import json
    url = (
        "https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=%s"
        "&fields1=f1,f2,f3&fields2=f51,f52,f53,f54,f55&klt=101&fqt=1&end=%s&lmt=%d"
        "&ut=fa5fd1943c7b386f172d6893dbfba10b"
        % (em_secid(code), end, lmt)
    )
    if getter is None:
        import sys, os
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import common
        raw = common.get(url)
        data = json.loads(raw.decode("utf-8", "ignore"))
    else:
        data = getter(url)
    lines = ((data.get("data") or {}).get("klines")) or []
    bars = []
    prev = None
    for line in lines:
        p = line.split(",")
        if len(p) < 3:
            continue
        try:
            o, c = float(p[1]), float(p[2])
        except ValueError:
            continue
        if c <= 0:
            continue
        rec = {"date": p[0][:10], "open": o, "close": c,
               "high": float(p[3]) if len(p) > 3 and p[3] else max(o, c),
               "low": float(p[4]) if len(p) > 4 and p[4] else min(o, c),
               "prev": prev}
        bars.append(rec)
        prev = c
    return bars, "eastmoney-kline-fqt1"
