#!/usr/bin/env python3
"""火部买入过滤单测（2026-12-10 新口径）。不访问网络。"""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from buy_filter import evaluate_new_buy, pick_one_per_theme, select_official_buys
from ma20 import freshness_check, ma20_check, ma60_check


def bars(asof, n=70, last_close=11.0, step=0.0, start=10.0):
    import datetime as dt
    day = dt.date.fromisoformat(asof)
    dates = []
    cur = day
    while len(dates) < n:
        if cur.weekday() < 5:
            dates.append(cur.isoformat())
        cur -= dt.timedelta(days=1)
    dates = list(reversed(dates))
    out = []
    px = start
    for i, d in enumerate(dates):
        if i == len(dates) - 1:
            px = last_close
        out.append({"date": d, "close": px})
        if step:
            px += step
        else:
            px = start + (i + 1) * ((last_close - start) / max(n - 1, 1))
    out[-1]["close"] = last_close
    return out


class TestBuyFilter(unittest.TestCase):
    def test_freshness(self):
        ok, _ = freshness_check("2026-11-16", "2026-11-16")
        self.assertTrue(ok)
        bad, why = freshness_check("2026-11-15", "2026-11-16")
        self.assertFalse(bad)

    def test_yizi_rejected(self):
        theme = {
            "name": "酒类",
            "catalyst": {"state": "pass", "text": "x"},
            "members": [{"code": "601579", "name": "会稽山", "lbc": 4, "float_yi": 140, "limit_type": "一字板"}],
        }
        b = bars("2026-12-10", last_close=30, start=20)
        ev = evaluate_new_buy(theme["members"][0], theme, b, "2026-12-10", "2026-12-10",
                              calendar=[x["date"] for x in b], data_date="2026-12-10",
                              cfg={"float_mid_min_yi": 50, "float_mid_max_yi": 300, "ma_buy_window": 60})
        self.assertFalse(ev["pass"])
        self.assertTrue(any("一字" in r for r in ev["reasons"]))

    def test_no_catalyst_rejected(self):
        theme = {
            "name": "旅游景区",
            "catalyst": {"state": "fail", "text": "未映射"},
            "members": [{"code": "000888", "name": "峨眉山Ａ", "lbc": 2, "float_yi": 69, "limit_type": "换手板", "reason": "景区"}],
        }
        b = bars("2026-12-10", last_close=13, start=9)
        ev = evaluate_new_buy(theme["members"][0], theme, b, "2026-12-10", "2026-12-10",
                              calendar=[x["date"] for x in b], data_date="2026-12-10",
                              cfg={"float_mid_min_yi": 50, "float_mid_max_yi": 300, "ma_buy_window": 60})
        self.assertFalse(ev["pass"])

    def test_small_float_rejected(self):
        theme = {
            "name": "半导体",
            "catalyst": {"state": "pass", "text": "集成电路出口倍增"},
            "members": [{"code": "603316", "name": "诚邦股份", "lbc": 3, "float_yi": 32.9, "limit_type": "换手板", "reason": "存储"}],
        }
        b = bars("2026-12-10", last_close=12.5, start=10)
        ev = evaluate_new_buy(theme["members"][0], theme, b, "2026-12-10", "2026-12-10",
                              calendar=[x["date"] for x in b], data_date="2026-12-10",
                              cfg={"float_mid_min_yi": 50, "float_mid_max_yi": 300, "ma_buy_window": 60})
        self.assertFalse(ev["pass"])
        self.assertTrue(any("中军" in r or "流通市值" in r for r in ev["reasons"]))

    def test_midcap_ma60_pass(self):
        theme = {
            "name": "半导体",
            "catalyst": {"state": "pass", "text": "集成电路出口倍增"},
            "echelon": {"state": "fail", "text": "旧"},
            "capacity": {"state": "missing", "text": "缺板块"},
            "day": {"state": "missing", "text": "缺归档"},
            "members": [{"code": "603203", "name": "快克智能", "lbc": 2, "float_yi": 134.9, "limit_type": "换手板", "reason": "先进封装"}],
        }
        b = bars("2026-12-10", n=70, last_close=41.0, start=30.0)
        ev = evaluate_new_buy(theme["members"][0], theme, b, "2026-12-10", "2026-12-10",
                              calendar=[x["date"] for x in b], data_date="2026-12-10",
                              cfg={"float_mid_min_yi": 50, "float_mid_max_yi": 300, "ma_buy_window": 60})
        self.assertTrue(ev["pass"], ev)

    def test_ebb_caps_one(self):
        theme = {
            "name": "半导体", "id": "semi",
            "catalyst": {"state": "pass", "text": "x"},
            "members": [
                {"code": "603203", "name": "快克智能", "lbc": 2, "float_yi": 134, "limit_type": "换手板", "reason": "封装"},
            ],
        }
        theme2 = {
            "name": "存储芯片", "id": "storage_chip",
            "catalyst": {"state": "pass", "text": "x"},
            "members": [
                {"code": "002579", "name": "中京电子", "lbc": 1, "float_yi": 98, "limit_type": "换手板", "reason": "存储"},
            ],
        }
        b1 = bars("2026-12-10", last_close=40, start=30)
        b2 = bars("2026-12-10", last_close=16, start=12)
        out = select_official_buys(
            [theme, theme2], {"status": "退潮"},
            {"603203": b1, "002579": b2},
            "2026-12-10", "2026-12-10",
            calendar=[x["date"] for x in b1], data_date="2026-12-10",
            cfg={"float_mid_min_yi": 50, "float_mid_max_yi": 300, "ma_buy_window": 60, "kings": 4, "weight_each": 7.5},
        )
        self.assertEqual(len(out["items"]), 1)
        self.assertTrue(any("退潮" in r for r in out["reasons"]))


if __name__ == "__main__":
    unittest.main()
