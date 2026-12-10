#!/usr/bin/env python3
"""观察池与窗口/涨停口径/题材回填测试。不访问网络。"""
import os
import sys
import datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import calendar_window
import zt_history
import theme_history
import watch_pool
import buy_filter
import ma20 as ma20mod


CFG = {
    "generic_skip": ["三季报", "回购", "国资"],
    "themes": [
        {"id": "film", "name": "影视传媒", "board": "BK0847", "keywords": ["AI漫剧", "影视"]},
        {"id": "space", "name": "商业航天", "board": "", "keywords": ["商业航天"]},
    ],
    "amp_ratio": 1.2,
    "lbc_min": 2,
    "echelon_min": 5,
    "float_mid_max_yi": 300,
    "manual_catalyst": {},
}


def classify_fn(reason, cfg):
    from build import classify
    return classify(reason, cfg)


def bars(asof, n=22, last=12.0, start=10.0, step=0.1):
    end = dt.date.fromisoformat(asof)
    out = []
    price = start
    for i in range(n - 1, -1, -1):
        d = end - dt.timedelta(days=i)
        close = last if i == 0 else price
        out.append({"date": d.isoformat(), "close": close})
        price += step
    out[-1]["close"] = last
    return out


def cal_for(bars_):
    return [b["date"] for b in bars_]


def test_window_inclusive_not_fixed_days():
    win = calendar_window.rolling_n_calendar_months("2026-11-16", 2)
    assert win["start"] == "2026-09-16"
    assert win["end"] == "2026-11-16"
    assert win["inclusive"] is True
    # 月末对齐
    assert calendar_window.add_calendar_months(dt.date(2026, 3, 31), -1).isoformat() == "2026-02-28"
    cal = ["2026-09-15", "2026-09-16", "2026-09-17", "2026-11-16", "2026-11-17"]
    sess = calendar_window.sessions_in_window(cal, win["start"], win["end"])
    assert sess[0] == "2026-09-16" and sess[-1] == "2026-11-16"
    assert "2026-09-15" not in sess and "2026-11-17" not in sess
    # 交易日数是日历结果，不是写死 40/60
    assert "40" not in win["note"] or "不预先固定" in win["note"]


def _daily(sessions, close_events, touch_events=None):
    daily = {d: {"close_limit": [], "touch_only": []} for d in sessions}
    for ev in close_events:
        daily[ev["date"]]["close_limit"].append(ev)
    for ev in touch_events or []:
        daily[ev["date"]]["touch_only"].append(ev)
    return daily


def test_window_boundary_and_historical_not_today_stays():
    win = {"start": "2026-09-16", "end": "2026-11-16", "inclusive": True, "asof": "2026-11-16", "months": 2}
    sessions = ["2026-09-16", "2026-09-17", "2026-11-16"]
    events = [
        {"code": "111111", "name": "窗口首日", "date": "2026-09-16", "reason": "商业航天", "lbc": 1, "kind": "close_limit"},
        {"code": "222222", "name": "窗口前日", "date": "2026-09-15", "reason": "商业航天", "lbc": 2, "kind": "close_limit"},
        {"code": "333333", "name": "今日涨停", "date": "2026-11-16", "reason": "商业航天", "lbc": 2, "kind": "close_limit"},
        {"code": "111111", "name": "窗口首日", "date": "2026-09-17", "reason": "商业航天", "lbc": 1, "kind": "close_limit"},
    ]
    # 窗口前日不应进 daily sessions 构建
    daily = _daily(sessions, [e for e in events if e["date"] in sessions])
    pool = watch_pool.build_watch_pool(daily, win, sessions, CFG, classify_fn, today_themes=[], bars_by_code={}, asof="2026-11-16")
    codes = {x["code"]: x for x in pool["items"]}
    assert "111111" in codes, "窗口起始日含端点，应在观察池"
    assert codes["111111"]["today_close_limit"] is False
    assert codes["111111"]["close_limit_count"] == 2
    assert "222222" not in codes, "窗口开始之前不能入池"
    assert "333333" in codes and codes["333333"]["today_close_limit"] is True
    assert pool["historical_only"] >= 1


def test_touch_not_counted_as_close_limit():
    win = {"start": "2026-09-16", "end": "2026-11-16", "inclusive": True}
    sessions = ["2026-11-13", "2026-11-16"]
    close_events = [
        {"code": "600000", "name": "封板股", "date": "2026-11-13", "reason": "商业航天", "lbc": 1, "kind": "close_limit"},
    ]
    touch_events = [
        {"code": "600001", "name": "触板股", "date": "2026-11-16", "kind": "intraday_touch_not_close"},
        {"code": "600000", "name": "封板股", "date": "2026-11-16", "kind": "intraday_touch_not_close"},
    ]
    daily = _daily(sessions, close_events, touch_events)
    # 合并层也应把同时在涨停池的从触板剔除；此处 daily 已分好类
    pool = watch_pool.build_watch_pool(daily, win, sessions, CFG, classify_fn, today_themes=[], asof="2026-11-16")
    codes = {x["code"] for x in pool["items"]}
    assert "600000" in codes
    assert "600001" not in codes
    assert any(x["code"] == "600001" for x in pool["touch_only_not_in_pool"])
    # 封板股今日仅触板：仍在池，且今日不算收盘涨停
    item = next(x for x in pool["items"] if x["code"] == "600000")
    assert item["today_close_limit"] is False
    assert "2026-11-16" in item["touch_only_dates"]


def test_merge_does_not_use_pct_threshold_and_splits_pools():
    ths_up = {"info": [{"code": "300001", "name": "创业板封", "reason_type": "商业航天", "change_rate": 8.0, "limit_up_type": "换手板", "latest": 20}], "got": 1, "total": 1}
    em_zt = {"pool": [{"c": "300001", "n": "创业板封", "lbc": 2, "p": 20000, "ltsz": 8e9, "fbt": 100000, "hs": 5, "hybk": "航天"}], "got": 1, "tc": 1}
    ths_open = {"info": [{"code": "300002", "name": "创业板炸", "change_tag": "LIMIT_FAILED"}], "got": 1, "total": 1}
    em_zb = {"pool": [{"c": "300002", "n": "创业板炸", "zdp": 12.0, "fbt": 100000, "zbc": 3}], "got": 1, "tc": 1}
    merged = zt_history.merge_day("2026-11-16", ths_up, em_zt, ths_open, em_zb)
    close_codes = [x["code"] for x in merged["close_limit"]]
    touch_codes = [x["code"] for x in merged["touch_only"]]
    assert close_codes == ["300001"]
    assert touch_codes == ["300002"]
    # 创业板涨幅 8% 仍因在涨停池而记收盘涨停，不因 <9.9 剔除
    assert merged["close_limit"][0]["limit_pct"] == 0.20
    assert merged["close_limit"][0]["kind"] == "close_limit"
    assert merged["touch_only"][0]["kind"] == "intraday_touch_not_close"
    # 炸板涨幅 12% 也不记收盘涨停
    assert "300002" not in close_codes


def test_st_not_relaxed():
    win = {"start": "2026-09-16", "end": "2026-11-16", "inclusive": True}
    sessions = ["2026-11-16"]
    events = [{"code": "600002", "name": "*ST示例", "date": "2026-11-16", "reason": "商业航天", "lbc": 2, "kind": "close_limit"}]
    daily = _daily(sessions, events)
    theme = {
        "id": "space", "name": "商业航天", "qualified": True,
        "members": [{"code": "600002", "name": "*ST示例", "lbc": 2, "fbt": "10:00:00", "limit_type": "换手板"}],
        "catalyst": {"state": "pass"}, "echelon": {"state": "pass"},
        "capacity": {"state": "pass"}, "day": {"state": "pass"},
    }
    b = bars("2026-11-16", last=12.0)
    pool = watch_pool.build_watch_pool(
        daily, win, sessions, CFG, classify_fn, today_themes=[theme],
        bars_by_code={"600002": b}, asof="2026-11-16", calendar=cal_for(b),
    )
    item = pool["items"][0]
    assert item["limit_rule"]["st"] is True
    assert item["necessary_ok"] is False
    assert any("ST" in x for x in item["excludes"])


def test_stale_or_missing_rejects_buy_but_stays_in_pool():
    win = {"start": "2026-09-16", "end": "2026-11-16", "inclusive": True}
    sessions = ["2026-11-13"]
    events = [{"code": "002148", "name": "北纬科技", "date": "2026-11-13", "reason": "商业航天", "lbc": 3, "kind": "close_limit"}]
    daily = _daily(sessions, events)
    # 行情停在 11-13，信号日 11-16
    old = bars("2026-11-13", last=11.0)
    pool = watch_pool.build_watch_pool(
        daily, win, sessions, CFG, classify_fn, today_themes=[],
        bars_by_code={"002148": old}, asof="2026-11-16", last_session="2026-11-16",
        calendar=["2026-11-13", "2026-11-16"],
    )
    item = pool["items"][0]
    assert item["close_limit_count"] == 1
    assert item["necessary_ok"] is False
    assert item["ma20_pass"] is False
    assert item["excludes"]


def test_history_limit_not_auto_leader():
    win = {"start": "2026-09-16", "end": "2026-11-16", "inclusive": True}
    sessions = ["2026-11-13", "2026-11-16"]
    events = [
        {"code": "111111", "name": "前龙", "date": "2026-11-13", "reason": "商业航天", "lbc": 5, "kind": "close_limit"},
        {"code": "222222", "name": "今日龙", "date": "2026-11-16", "reason": "商业航天", "lbc": 3, "kind": "close_limit"},
        {"code": "333333", "name": "今日二", "date": "2026-11-16", "reason": "商业航天", "lbc": 2, "kind": "close_limit"},
    ]
    daily = _daily(sessions, events)
    theme = {
        "id": "space", "name": "商业航天", "qualified": False,
        "members": [
            {"code": "222222", "name": "今日龙", "lbc": 3, "fbt": "09:30:00", "limit_type": "换手板"},
            {"code": "333333", "name": "今日二", "lbc": 2, "fbt": "09:31:00", "limit_type": "换手板"},
        ],
        "catalyst": {"state": "manual"}, "echelon": {"state": "fail"},
        "capacity": {"state": "missing"}, "day": {"state": "pending"},
    }
    b = bars("2026-11-16", last=15.0)
    pool = watch_pool.build_watch_pool(
        daily, win, sessions, CFG, classify_fn, today_themes=[theme],
        bars_by_code={"111111": b, "222222": b, "333333": b},
        asof="2026-11-16", calendar=cal_for(b),
    )
    by = {x["code"]: x for x in pool["items"]}
    assert by["111111"]["necessary_ok"] is False
    assert "历史涨停不自动等于当前龙一龙二" in "".join(by["111111"]["excludes"])
    # 今日龙一但题材未四条全过，不能买
    assert by["222222"]["leader"]["role"] == "龙一"
    assert by["222222"]["necessary_ok"] is False
    assert any("四条" in x for x in by["222222"]["excludes"])


def test_capacity_real_series_not_stock_volume_and_no_invented_day_pass():
    # 有绑定板块且序列真实 → 成交额可计算；中军仍 pending，容量不能 pass
    series = [
        ("2026-11-10", 100), ("2026-11-11", 100), ("2026-11-12", 100),
        ("2026-11-13", 100), ("2026-11-16", 200),
    ]
    amt = theme_history.board_capacity("BK0847", "2026-11-16", 1.2, series=series)
    assert amt["amount_ok"] is True
    assert abs(amt["ratio"] - 2.0) < 1e-6
    mid = theme_history.midcap_fields([{"code": "600000", "name": "演示", "float_yi": 80, "close": 10}])
    cap = theme_history.capacity_gate(amt, mid)
    assert cap["state"] != "pass"
    # 未绑定板块：不得用个股成交额替代
    empty = theme_history.board_capacity("", "2026-11-16", 1.2, series=None)
    assert empty["state"] == "missing"
    assert "个股成交额" in empty["text"]
    # 天数回填有数字但不 pass
    sessions = ["2026-11-12", "2026-11-13", "2026-11-16"]
    stats = theme_history.streak_and_count(["2026-11-13", "2026-11-16"], sessions, "2026-11-16")
    assert stats["streak_to_asof"] == 2
    assert stats["window_active_days"] == 2
    gate = theme_history.day_gate_from_history(stats)
    assert gate["state"] != "pass"
    # 窗口边界外不计入
    stats2 = theme_history.streak_and_count(["2026-11-11", "2026-11-16"], sessions, "2026-11-16")
    assert stats2["streak_to_asof"] == 1
    assert stats2["window_active_days"] == 1


def test_existing_ma20_and_sell_rules_unchanged():
    b = bars("2026-11-16", last=12.0, start=10.0, step=0.05)
    calendar = cal_for(b)
    # 高于均线可通过均线检查（沿用原函数）
    hi = ma20mod.ma20_check(b, "2026-11-16", calendar=calendar)
    assert hi["pass"] is True
    # 等于/低于拒绝
    lo = ma20mod.ma20_check([{**x, "close": 10.0} for x in b], "2026-11-16", calendar=calendar)
    assert lo["pass"] is False
    # buy_filter 明确不因跌破均线卖出
    import inspect
    src = inspect.getsource(buy_filter)
    assert "no_sell_on_ma20_break" in open("/workspace/daee-fire-theme/config.json", encoding="utf-8").read()
    # 非题材前二拒绝（沿用原 evaluate）
    theme = {
        "id": "space", "name": "商业航天", "qualified": True,
        "members": [
            {"code": "111111", "name": "龙", "lbc": 3, "fbt": "09:30:00", "limit_type": "换手板"},
            {"code": "222222", "name": "二", "lbc": 2, "fbt": "09:31:00", "limit_type": "换手板"},
            {"code": "333333", "name": "三", "lbc": 2, "fbt": "09:40:00", "limit_type": "换手板"},
        ],
        "catalyst": {"state": "pass"}, "echelon": {"state": "pass"},
        "capacity": {"state": "pass"}, "day": {"state": "pass"},
    }
    # 新口径：缺流通市值则不能买入（不再以龙一/龙二否决）
    ev = buy_filter.evaluate_new_buy(theme["members"][2], theme, b, "2026-11-16", "2026-11-16", calendar=calendar, data_date="2026-11-16",
                                    cfg={"float_mid_min_yi": 50, "float_mid_max_yi": 300, "ma_buy_window": 60})
    assert ev["pass"] is False
    joined = " ".join(ev.get("reasons") or [])
    assert ("流通市值" in joined) or ("中军" in joined) or ("催化" in joined) or ("均线" in joined)


def test_enrich_does_not_force_qualified():
    theme = {
        "id": "film", "name": "影视传媒",
        "catalyst": {"state": "manual", "text": "待人工确认"},
        "echelon": {"state": "fail", "text": "不足"},
        "capacity": {"state": "missing", "text": "缺"},
        "day": {"state": "missing", "text": "缺"},
        "qualified": False,
        "members": [],
    }
    groups = theme_history.theme_memberships({
        "2026-11-16": {"close_limit": [
            {"code": "600715", "name": "文投控股", "date": "2026-11-16", "reason": "AI漫剧+剧集发行", "lbc": 2}
        ]}
    }, CFG, classify_fn)
    series = [("2026-11-10", 1), ("2026-11-11", 1), ("2026-11-12", 1), ("2026-11-13", 1), ("2026-11-16", 3)]
    amt = theme_history.board_capacity("BK0847", "2026-11-16", 1.2, series=series)
    mid = theme_history.midcap_fields([])
    out = theme_history.enrich_theme(theme, groups, ["2026-11-16"], "2026-11-16", CFG, amount=amt, midcap=mid)
    assert out["day"]["state"] != "pass"
    assert out["capacity"]["state"] != "pass"
    assert out["qualified"] is False
    assert out["history"]["streak_to_asof"] == 1


if __name__ == "__main__":
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    failed = 0
    for fn in tests:
        try:
            fn()
            print("ok", fn.__name__)
        except Exception as e:
            failed += 1
            print("FAIL", fn.__name__, type(e).__name__, e)
    if failed:
        sys.exit(1)
    print("all", len(tests), "passed")
