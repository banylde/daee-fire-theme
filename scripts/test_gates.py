#!/usr/bin/env python3
"""容量/天数门槛与正式名单接线的单元测试。不联网。"""
import os, sys, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import theme_history
import buy_filter

CFG = {
    "day_min": 2, "day_max": 4,
    "float_mid_min_yi": 50, "float_mid_max_yi": 300,
    "amp_ratio": 1.2, "lbc_min": 2, "kings": 4, "weight_each": 7.5,
}


def _bars(code, n=70, step=0.2, start=10.0):
    import datetime as dt
    day = dt.date(2026, 12, 9)
    dates = []
    cur = day
    while len(dates) < n:
        if cur.weekday() < 5:
            dates.append(cur.isoformat())
        cur -= dt.timedelta(days=1)
    dates = list(reversed(dates))
    out = []
    px = start
    for d in dates:
        out.append({"date": d, "close": px})
        px += step
    return out



def test_day_pass_in_window():
    stats = {"window_active_days": 3, "streak_to_asof": 3, "last_active": "2026-12-09",
             "asof_active": True, "asof": "2026-12-09"}
    assert theme_history.day_gate_from_history(stats, CFG)["state"] == "pass"


def test_day_fail_outside_window():
    stats = {"window_active_days": 6, "streak_to_asof": 6, "last_active": "2026-12-09",
             "asof_active": True, "asof": "2026-12-09"}
    assert theme_history.day_gate_from_history(stats, CFG)["state"] == "fail"


def test_day_missing_without_config():
    stats = {"window_active_days": 2, "streak_to_asof": 2, "last_active": "2026-12-09",
             "asof_active": True, "asof": "2026-12-09"}
    assert theme_history.day_gate_from_history(stats, {})["state"] == "missing"


def test_day_fail_when_asof_inactive():
    stats = {"window_active_days": 2, "streak_to_asof": 0, "last_active": "2026-12-08",
             "asof_active": False, "asof": "2026-12-09"}
    assert theme_history.day_gate_from_history(stats, CFG)["state"] == "fail"


def test_capacity_missing_without_board():
    amount = theme_history.board_capacity("", "2026-12-09", 1.2, series=[])
    mid = {"state": "pass", "ok": True, "text": "ok"}
    assert theme_history.capacity_gate(amount, mid)["state"] == "missing"


def test_capacity_pass_when_both_ok():
    amount = {"state": "computed", "amount_ok": True, "text": "放大", "ratio": 1.5, "amp_ratio": 1.2}
    mid = {"state": "pass", "ok": True, "text": "有中军"}
    assert theme_history.capacity_gate(amount, mid)["state"] == "pass"


def test_capacity_fail_when_amount_not_amplified():
    amount = {"state": "computed", "amount_ok": False, "text": "未放大", "ratio": 1.0, "amp_ratio": 1.2}
    mid = {"state": "pass", "ok": True, "text": "有中军"}
    assert theme_history.capacity_gate(amount, mid)["state"] == "fail"


def test_capacity_missing_when_midcap_missing():
    amount = {"state": "computed", "amount_ok": True, "text": "放大", "ratio": 1.5, "amp_ratio": 1.2}
    mid = {"state": "missing", "ok": False, "text": "缺K"}
    assert theme_history.capacity_gate(amount, mid)["state"] == "missing"


def test_midcap_pass():
    members = [{"code": "600000", "name": "测", "float_yi": 80}]
    bars = {"600000": _bars("600000")}
    asof = bars["600000"][-1]["date"]
    g = theme_history.midcap_gate(members, bars, asof, CFG)
    assert g["state"] == "pass", g


def test_missing_not_pass_for_qualified():
    theme = {
        "id": "x", "name": "测", "n": 5, "height": 2, "has_lbc2": True, "denied": False,
        "catalyst": {"state": "manual", "text": "待人工确认"},
        "echelon": {"state": "pass", "text": "ok"},
        "capacity": {"state": "missing", "text": "缺"},
        "day": {"state": "missing", "text": "缺"},
        "members": [],
    }
    out = theme_history.enrich_theme(
        theme, {}, ["2026-12-09"], "2026-12-09", CFG,
        amount={"state": "missing", "text": "缺", "amount_ok": False},
        midcap={"state": "missing", "ok": False, "text": "缺"},
    )
    assert out["qualified"] is False
    assert out["capacity"]["state"] == "missing"


def test_buy_filter_requires_catalyst():
    theme = {
        "name": "测", "qualified": False,
        "catalyst": {"state": "fail", "text": "无映射"},
        "members": [
            {"code": "000001", "name": "龙", "lbc": 3, "fbt": 93000, "limit_type": "换手板", "float_yi": 80},
            {"code": "000002", "name": "二", "lbc": 2, "fbt": 100000, "limit_type": "换手板", "float_yi": 90},
        ],
    }
    bars = {"000001": _bars("000001", step=0.3), "000002": _bars("000002", step=0.3)}
    asof = bars["000001"][-1]["date"]
    cal = [b["date"] for b in bars["000001"]]
    picked = buy_filter.select_official_buys(
        [theme], {"status": "升温"}, bars, asof, asof, calendar=cal, data_date=asof, cfg=CFG,
    )
    assert picked["items"] == []


def test_official_pick_when_catalyst_midcap_ma60():
    theme = {
        "name": "测", "qualified": False,
        "catalyst": {"state": "pass", "text": "集成电路出口倍增"},
        "echelon": {"state": "fail", "text": "旧门槛未过"},
        "capacity": {"state": "missing", "text": "缺板块"},
        "day": {"state": "missing", "text": "缺归档"},
        "members": [
            {"code": "000001", "name": "龙", "lbc": 3, "fbt": 93000, "limit_type": "换手板", "float_yi": 80, "reason": "芯片"},
            {"code": "000002", "name": "小盘", "lbc": 2, "fbt": 100000, "limit_type": "换手板", "float_yi": 20, "reason": "芯片"},
        ],
    }
    bars = {"000001": _bars("000001", step=0.3), "000002": _bars("000002", step=0.3)}
    asof = bars["000001"][-1]["date"]
    cal = [b["date"] for b in bars["000001"]]
    picked = buy_filter.select_official_buys(
        [theme], {"status": "升温"}, bars, asof, asof, calendar=cal, data_date=asof, cfg=CFG,
    )
    assert len(picked["items"]) == 1, picked
    assert picked["items"][0]["code"] == "000001"


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in tests:
        fn()
        print("ok", fn.__name__)
    print("test_gates ok", len(tests))


if __name__ == "__main__":
    main()
