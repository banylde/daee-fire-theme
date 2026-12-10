"""收盘简单均线。前复权，停牌缺K不填补。默认窗口 20；买入新口径用 60。"""
from __future__ import annotations


ADJ = "前复权"
WINDOW = 20
MA60_WINDOW = 60


def ma_check(bars, asof, window=WINDOW, calendar=None):
    """通用收盘简单均线。window=20 即原 MA20；window=60 即 MA60。前复权由调用方保证。"""
    return ma20_check(bars, asof, window=window, calendar=calendar)


def ma60_check(bars, asof, calendar=None):
    return ma_check(bars, asof, window=MA60_WINDOW, calendar=calendar)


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


def _finish(empty, close, ma, window, ok):
    empty["n"] = window
    empty["close"] = close
    empty["ma20"] = ma
    empty["ma"] = ma
    empty["pass"] = bool(ok)
    if ok:
        empty["reason"] = "收盘 %.4f 高于 %d 日均线 %.4f（前复权，可择机，非自动买入）" % (close, window, ma)
    else:
        empty["reason"] = "收盘 %.4f 等于或低于 %d 日均线 %.4f，不能新增买入" % (close, window, ma)
    return empty


def ma20_check(bars, asof, window=WINDOW, calendar=None):
    """信号日收盘必须存在。取 asof 及之前最近 window 根实际收盘。

    停牌口径：交易日历中若某日没有收盘，不以前收盘填充；因此可能凑不满窗口，结果为不通过。
    复权口径：调用方须传入同一套前复权收盘（东财 fqt=1 / 腾讯 qfq）。
    close > MA 才通过；等于或低于均线不通过。

    若传入的 calendar 长度不足 window，但 K 线本身在 asof 收盘且根数足够，则回退到纯 K 线路径
   （避免指数日历只拉 30 根时误杀 MA60）。
    """
    asof = str(asof or "")[:10]
    empty = {
        "pass": False, "close": None, "ma20": None, "ma": None, "n": 0,
        "asof": asof, "last_bar": None, "window": window, "adj": ADJ,
        "reason": "",
    }
    if len(asof) != 10:
        empty["reason"] = "信号日期缺失，不能计算均线"
        return empty
    cmap = bars_to_map(bars)

    use_calendar = False
    sessions = []
    if calendar:
        sessions = [str(d)[:10] for d in calendar if str(d)[:10] <= asof]
        if asof in sessions and len(sessions) >= window:
            use_calendar = True
        elif asof not in sessions and asof not in cmap:
            empty["reason"] = "信号日 %s 不在交易日历中" % asof
            return empty
        # else: 日历偏短或 asof 仅在 K 线中 → 回退纯 K 线

    if use_calendar:
        if asof not in cmap:
            empty["reason"] = "信号日 %s 无收盘（停牌或缺K），不能通过" % asof
            return empty
        need = sessions[-window:]
        missing = [d for d in need if d not in cmap]
        empty["n"] = sum(1 for d in need if d in cmap)
        empty["close"] = cmap[asof]
        empty["last_bar"] = asof
        if missing:
            empty["reason"] = "近 %d 个交易日缺 %d 根收盘（停牌或缺K，不填补），不能通过" % (window, len(missing))
            return empty
        ma = sum(cmap[d] for d in need) / float(window)
        return _finish(empty, cmap[asof], ma, window, cmap[asof] > ma)

    # 无日历或日历不足窗口：必须有 asof 收盘，且 asof 为序列最后一根可用日，再取最近 window 根
    if asof not in cmap:
        empty["reason"] = "信号日 %s 无收盘（停牌或缺K），不能通过" % asof
        return empty
    before = sorted(d for d in cmap if d <= asof)
    if not before or before[-1] != asof:
        empty["close"] = cmap.get(asof)
        empty["last_bar"] = before[-1] if before else None
        empty["reason"] = "信号日不是可用K线的最后一根，不能通过"
        return empty
    if len(before) < window:
        empty["n"] = len(before)
        empty["close"] = cmap[asof]
        empty["last_bar"] = asof
        empty["reason"] = "日K不足 %d 根（仅 %d 根），不能通过" % (window, len(before))
        return empty
    use = before[-window:]
    ma = sum(cmap[d] for d in use) / float(window)
    empty["last_bar"] = asof
    return _finish(empty, cmap[asof], ma, window, cmap[asof] > ma)


def freshness_check(data_date, last_session):
    """数据日必须等于最近一个已收盘交易日，否则不能新增买入。"""
    data_date = str(data_date or "")[:10]
    last_session = str(last_session or "")[:10]
    if len(data_date) != 10 or len(last_session) != 10:
        return False, "数据日或最近交易日缺失，不能新增买入"
    if data_date != last_session:
        return False, "数据日 %s 不是最近交易日 %s，行情过期，不能新增买入" % (data_date, last_session)
    return True, "数据日与最近交易日一致"


def fetch_qfq_bars(code, lmt=100, end=None, getter=None):
    """东财前复权日K。失败抛错，由调用方改备用源。"""
    import json
    code = str(code or "").zfill(6)
    if code.startswith(("5", "6", "9")):
        secid = "1." + code
    else:
        secid = "0." + code
    end = (end or "20500101").replace("-", "")
    url = ("https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=%s"
           "&fields1=f1,f2,f3&fields2=f51,f52,f53,f54,f55,f56"
           "&klt=101&fqt=1&end=%s&lmt=%d&ut=fa5fd1943c7b386f172d6893dbfba10b") % (secid, end, int(lmt))
    if getter is None:
        import common
        raw = common.get(url)
        data = json.loads(raw.decode("utf-8", "ignore") if isinstance(raw, (bytes, bytearray)) else raw)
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
