#!/usr/bin/env python3
"""新口径：催化增量、中军+MA60、write_stale_latest 兜底。"""
import os, sys, json, tempfile, shutil
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import catalyst
import buy_filter
import ma20
import build as buildmod


def test_catalyst_empty_file_is_missing(tmp_path=None):
    root = tempfile.mkdtemp()
    try:
        path = os.path.join(root, "empty.json")
        # no file
        loaded = catalyst.load_increments(path)
        assert loaded["present"] is False
        m = catalyst.match_theme({"id": "semi", "name": "半导体", "members": []}, loaded)
        assert m["state"] == "missing"
    finally:
        shutil.rmtree(root)


def test_catalyst_hard_signal_maps_semi():
    doc = {
        "increments": [
            {
                "date": "2026-12-09",
                "source": "盈盈",
                "kind": "policy",
                "hard_signal": True,
                "text": "集成电路出口倍增",
                "themes": ["半导体"],
                "theme_ids": ["semi"],
                "keywords": ["芯片"],
            },
            {
                "date": "2026-12-10",
                "source": "盈盈",
                "kind": "policy",
                "hard_signal": True,
                "text": "美联储加息",
                "themes": [],
                "theme_ids": [],
                "keywords": [],
            },
        ]
    }
    theme = {
        "id": "semi",
        "name": "半导体",
        "members": [{"code": "603203", "reason": "先进封装+光模块检测"}],
    }
    m = catalyst.match_theme(theme, doc, asof="2026-12-10")
    assert m["state"] == "pass", m
    assert "集成电路" in m["text"] or "倍增" in m["text"]

    tourism = {"id": "tourism", "name": "旅游景区", "members": [{"reason": "景区运营"}]}
    m2 = catalyst.match_theme(tourism, doc, asof="2026-12-10")
    assert m2["state"] == "fail", m2


def test_ma60_pass_and_fail():
    bars = []
    for i in range(70):
        bars.append({"date": "2026-%02d-%02d" % (10 + (i // 28), 1 + (i % 28)), "close": 10.0 + i * 0.01})
    # simplify: use sequential dates from a fixed list
    from datetime import date, timedelta
    start = date(2026, 9, 1)
    bars = []
    for i in range(120):
        d = start + timedelta(days=i)
        if d.weekday() >= 5:
            continue
        bars.append({"date": d.isoformat(), "close": 10.0 + len(bars) * 0.05})
    asof = bars[-1]["date"]
    ok = ma20.ma60_check(bars, asof)
    assert ok["pass"] is True, ok
    # flatten last close below ma
    bars2 = [dict(b) for b in bars]
    bars2[-1]["close"] = 1.0
    bad = ma20.ma60_check(bars2, asof)
    assert bad["pass"] is False, bad


def test_buy_midcap_ma60_with_catalyst():
    from datetime import date, timedelta
    start = date(2026, 9, 1)
    bars = []
    for i in range(130):
        d = start + timedelta(days=i)
        if d.weekday() >= 5:
            continue
        bars.append({"date": d.isoformat(), "close": 20.0 + len(bars) * 0.1})
    asof = bars[-1]["date"]
    theme = {
        "id": "semi",
        "name": "半导体",
        "denied": False,
        "qualified": False,
        "catalyst": {"state": "pass", "text": "集成电路出口倍增（盈盈 2026-12-09）"},
        "echelon": {"state": "fail", "text": "涨停不足"},
        "capacity": {"state": "missing", "text": "缺数据：未绑定板块"},
        "day": {"state": "missing", "text": "缺数据：无日归档"},
        "members": [
            {"code": "603203", "name": "快克智能", "lbc": 2, "float_yi": 134.9,
             "limit_type": "换手板", "reason": "先进封装", "tail": False},
            {"code": "603316", "name": "诚邦股份", "lbc": 3, "float_yi": 32.9,
             "limit_type": "换手板", "reason": "存储芯片", "tail": False},
        ],
    }
    cfg = {"float_mid_min_yi": 50, "float_mid_max_yi": 300, "kings": 4, "weight_each": 7.5, "ma_buy_window": 60}
    picked = buy_filter.select_official_buys(
        [theme], {"status": "观望"}, {"603203": bars, "603316": bars},
        asof, asof, calendar=[b["date"] for b in bars], data_date=asof, cfg=cfg,
    )
    assert len(picked["items"]) == 1, picked
    assert picked["items"][0]["code"] == "603203"
    # 诚邦市值不在中军：单独评估应失败
    bad = buy_filter.evaluate_new_buy(
        theme["members"][1], theme, bars, asof, asof,
        calendar=[b["date"] for b in bars], data_date=asof, cfg=cfg,
    )
    assert bad["pass"] is False
    assert any("中军" in r or "流通市值" in r for r in bad["reasons"])


def test_yizi_avoided():
    theme = {
        "id": "alcohol",
        "name": "酒类",
        "catalyst": {"state": "pass", "text": "假催化"},
        "members": [
            {"code": "601579", "name": "会稽山", "lbc": 4, "float_yi": 140,
             "limit_type": "一字板", "reason": "黄酒", "tail": False},
        ],
    }
    cfg = {"float_mid_min_yi": 50, "float_mid_max_yi": 300, "ma_buy_window": 60, "kings": 4, "weight_each": 7.5}
    ev = buy_filter.evaluate_new_buy(theme["members"][0], theme, [], "2026-12-10", "2026-12-10", cfg=cfg)
    assert ev["pass"] is False
    assert any("一字" in r for r in ev["reasons"])


def test_write_stale_latest_no_nameerror(tmp_path=None):
    # 备份并移走 latest.json，触发 else 分支
    root = buildmod.common.ROOT
    latest = os.path.join(root, "data", "latest.json")
    bak = latest + ".bak_test"
    existed = os.path.exists(latest)
    if existed:
        os.replace(latest, bak)
    try:
        # Should not raise NameError
        buildmod.write_stale_latest("单元测试：无行情", expected="2026-12-10")
        assert os.path.exists(latest)
        with open(latest, encoding="utf-8") as f:
            doc = json.load(f)
        assert doc.get("stale") is True
        assert doc.get("kings") == []
        assert "buy_filter_audit" in doc
        assert "history_meta" in doc
    finally:
        if os.path.exists(latest):
            os.remove(latest)
        if existed:
            os.replace(bak, latest)


def main():
    test_catalyst_empty_file_is_missing()
    test_catalyst_hard_signal_maps_semi()
    test_ma60_pass_and_fail()
    test_buy_midcap_ma60_with_catalyst()
    test_yizi_avoided()
    test_write_stale_latest_no_nameerror()
    print("ok")


if __name__ == "__main__":
    main()
