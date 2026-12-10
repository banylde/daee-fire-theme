#!/usr/bin/env python3
"""火部买入过滤单测。不访问网络。"""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from buy_filter import evaluate_new_buy, pick_one_per_theme, select_official_buys
from ma20 import freshness_check, ma20_check
from theme_leaders import rank_theme_members, theme_is_official_hot


def bars(asof, n=20, last_close=11.0, step=0.0, start=10.0):
    """构造以 asof 为最后一根的 n 根日K。"""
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
        out.append({"date": d, "open": px, "close": px, "high": px, "low": px})
        px += step
    return out, dates


def qual_theme(members, name="机器人"):
    return {
        "name": name, "qualified": True,
        "catalyst": {"state": "pass"}, "echelon": {"state": "pass"},
        "capacity": {"state": "pass"}, "day": {"state": "pass"},
        "members": members,
    }


MEM = [
    {"code": "002148", "name": "北纬科技", "lbc": 3, "fbt": "09:30:00", "limit_type": "换手板", "tail": False, "close": 8.0},
    {"code": "002548", "name": "金新农", "lbc": 2, "fbt": "10:17:54", "limit_type": "换手板", "tail": False, "close": 4.0},
    {"code": "600000", "name": "补涨股", "lbc": 1, "fbt": "10:20:00", "limit_type": "换手板", "tail": False, "close": 10.0},
]


class TestLeaders(unittest.TestCase):
    def test_long1_long2(self):
        r = rank_theme_members(MEM)
        self.assertEqual([x["code"] for x in r["leaders"]], ["002148", "002548"])
        self.assertEqual(r["rank"]["002148"]["role"], "龙一")
        self.assertEqual(r["rank"]["002548"]["role"], "龙二")
        self.assertEqual(r["rank"]["600000"]["role"], "非龙一龙二")

    def test_yizi_excluded(self):
        mem = [{"code": "1", "name": "A", "lbc": 5, "fbt": "09:25:00", "limit_type": "一字板"}] + MEM
        r = rank_theme_members(mem)
        self.assertEqual(r["leaders"][0]["code"], "002148")
        self.assertEqual(r["rank"]["1"]["role"], "回避")

    def test_height1_not_leader(self):
        mem = [{"code": "1", "name": "A", "lbc": 1, "fbt": "09:30:00", "limit_type": "换手板", "tail": False}]
        r = rank_theme_members(mem)
        self.assertEqual(r["leaders"], [])
        self.assertIn("未达到既有龙头门槛", r["note"])


class TestMA20(unittest.TestCase):
    def test_above_not_only_first_cross(self):
        # 20 根都在均线之上，不是「首次上穿」，应通过
        b, cal = bars("2026-11-16", 20, last_close=12.0, start=10.0, step=0.1)
        ev = ma20_check(b, "2026-11-16", calendar=cal)
        self.assertTrue(ev["pass"], ev)
        self.assertGreater(ev["close"], ev["ma20"])

    def test_equal_rejected(self):
        b, cal = bars("2026-11-16", 20, last_close=10.0, start=10.0, step=0.0)
        ev = ma20_check(b, "2026-11-16", calendar=cal)
        self.assertFalse(ev["pass"], ev)
        self.assertIn("等于或低于", ev["reason"])

    def test_below_rejected(self):
        b, cal = bars("2026-11-16", 20, last_close=8.0, start=10.0, step=0.0)
        ev = ma20_check(b, "2026-11-16", calendar=cal)
        self.assertFalse(ev["pass"])

    def test_insufficient_history(self):
        b, cal = bars("2026-11-16", 19, last_close=12.0, start=10.0, step=0.1)
        ev = ma20_check(b, "2026-11-16", calendar=cal)
        self.assertFalse(ev["pass"])
        self.assertIn("不足", ev["reason"])

    def test_missing_asof(self):
        b, cal = bars("2026-11-13", 20, last_close=12.0)
        ev = ma20_check(b, "2026-11-16", calendar=cal + ["2026-11-16"])
        self.assertFalse(ev["pass"])
        self.assertIn("无收盘", ev["reason"])


class TestBuyFilter(unittest.TestCase):
    def test_stale_data_rejected(self):
        ok, why = freshness_check("2026-11-13", "2026-11-16")
        self.assertFalse(ok)
        ev = evaluate_new_buy(MEM[0], qual_theme(MEM), bars("2026-11-16", 20, 12)[0],
                              "2026-11-16", "2026-11-16", data_date="2026-11-13")
        self.assertFalse(ev["pass"])
        self.assertTrue(any("不新鲜" in x or "不是最近" in x for x in ev["reasons"]))

    def test_not_top2_rejected(self):
        b, cal = bars("2026-11-16", 20, last_close=12.0, start=10.0, step=0.1)
        ev = evaluate_new_buy(MEM[2], qual_theme(MEM), b, "2026-11-16", "2026-11-16",
                              calendar=cal, data_date="2026-11-16")
        self.assertFalse(ev["pass"])
        self.assertTrue(any("不是前二" in x or "非龙一龙二" in x for x in ev["reasons"] + [ev.get("leader_role") or ""]))

    def test_unqualified_theme_rejected(self):
        theme = qual_theme(MEM)
        theme["qualified"] = False
        theme["capacity"]["state"] = "missing"
        theme["day"]["state"] = "missing"
        ok, why = theme_is_official_hot(theme)
        self.assertFalse(ok)
        b, cal = bars("2026-11-16", 20, last_close=12.0, start=10.0, step=0.1)
        ev = evaluate_new_buy(MEM[0], theme, b, "2026-11-16", "2026-11-16", calendar=cal, data_date="2026-11-16")
        self.assertFalse(ev["pass"])
        self.assertTrue(any("不以涨停家数" in x for x in ev["reasons"]))

    def test_long2_may_pass_when_long1_fails_ma(self):
        theme = qual_theme(MEM)
        b_hi, cal = bars("2026-11-16", 20, last_close=12.0, start=10.0, step=0.1)
        b_lo, _ = bars("2026-11-16", 20, last_close=8.0, start=10.0, step=0.0)
        ev = pick_one_per_theme(
            theme,
            {"002148": b_lo, "002548": b_hi, "600000": b_hi},
            "2026-11-16", "2026-11-16", calendar=cal, data_date="2026-11-16",
        )
        self.assertTrue(ev["pass"], ev)
        self.assertEqual(ev["code"], "002548")
        self.assertEqual(ev["leader_role"], "龙二")

    def test_do_not_force_four(self):
        # 仅一个合格题材通过，不应凑满 4 只
        theme = qual_theme(MEM)
        b, cal = bars("2026-11-16", 20, last_close=12.0, start=10.0, step=0.1)
        out = select_official_buys(
            [theme], {"status": "观望"},
            {"002148": b, "002548": b},
            "2026-11-16", "2026-11-16", calendar=cal, data_date="2026-11-16",
            cfg={"kings": 4, "weight_each": 7.5, "lbc_min": 2},
        )
        self.assertEqual(len(out["items"]), 1)
        self.assertEqual(out["items"][0]["code"], "002148")
        self.assertEqual(out["items"][0]["weight"], 7.5)


if __name__ == "__main__":
    unittest.main()
