#!/usr/bin/env python3
"""三项线上体检修复的单元测试。不访问行情接口，不改正式四王门槛。"""
import os, sys, json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import calendar_cn
import enrich
import build
import common


CFG = {
    "generic_skip": ["三季报", "回购", "国资", "国企", "重组"],
    "themes": [
        {"id": "pv", "name": "光伏", "keywords": ["光伏", "风光"]},
        {"id": "robot", "name": "机器人", "keywords": ["具身", "灵巧手", "机器人"]},
        {"id": "compute", "name": "算力", "keywords": ["算力", "液冷", "光模块"]},
        {"id": "film", "name": "影视传媒", "keywords": ["影视", "短剧"]},
        {"id": "auto", "name": "汽车", "keywords": ["汽车"]},
    ],
}


def _concept_page(total, rows, page, pz=100):
    start = (page - 1) * pz
    chunk = rows[start:start + pz]
    return {"data": {"total": total, "diff": chunk}}


def test_incomplete_concept_flow_not_ok():
    rows = [{"f12": "BK%d" % i, "f14": "概念%d" % i, "f3": 1.0, "f62": float(i),
             "f184": 1.0, "f204": "", "f205": ""} for i in range(576)]

    def full_loader(page, pz=100):
        return _concept_page(576, rows, page, pz)

    fetched, note, meta = enrich.fetch_concepts(page_loader=full_loader, pause=0)
    assert meta["status"] == "ok" and meta["ratio"] == "576/576" and note is None
    assert len(fetched) == 576

    def partial_loader(page, pz=100):
        if page <= 4:
            return _concept_page(576, rows, page, pz)
        raise RuntimeError("page %d down" % page)

    fetched, note, meta = enrich.fetch_concepts(page_loader=partial_loader, pause=0)
    assert len(fetched) == 400
    assert meta["status"] != "ok"
    assert meta["status"] == "不完整"
    assert meta["ratio"] == "400/576"
    assert meta["complete"] is False
    assert note == "概念资金流向未取全 400/576"
    assert enrich.concept_flow_status(400, 576) == "不完整"
    assert enrich.concept_flow_status(400, 576) != "ok"

    themes = [{"id": "robot", "name": "机器人", "qualified": False}]
    concepts = enrich.parse_concept_diff(rows[:400])
    block = enrich.attach_concept(
        themes, concepts, {"robot": ["机器人"]}, True, note, meta)
    assert block["status"] != "ok"
    assert block["status"] == "不完整"
    assert block["ratio"] == "400/576"
    assert themes[0]["concept_flow"]["status"] != "ok"
    assert themes[0]["qualified"] is False


def test_concept_page_retry_and_dedup():
    pages = {
        1: {"data": {"total": 3, "diff": {
            "0": {"f12": "BK1", "f14": "甲", "f3": 1, "f62": 3, "f184": 1, "f204": "a", "f205": "1"},
            "1": {"f12": "BK2", "f14": "乙", "f3": 1, "f62": 2, "f184": 1, "f204": "b", "f205": "2"},
        }}},
        2: {"data": {"total": 3, "diff": [
            {"f12": "BK2", "f14": "乙", "f3": 1, "f62": 2, "f184": 1, "f204": "b", "f205": "2"},
            {"f12": "BK3", "f14": "丙", "f3": 1, "f62": 1, "f184": 1, "f204": "c", "f205": "3"},
        ]}},
    }
    hits = {"page2": 0}

    def loader(page, pz=100):
        if page == 2:
            hits["page2"] += 1
            if hits["page2"] < 3:
                raise RuntimeError("transient")
        return pages[page]

    rows, note, meta = enrich.fetch_concepts(page_loader=loader, pause=0, pz=2)
    assert meta["status"] == "ok" and len(rows) == 3
    assert len({r["code"] for r in rows}) == 3
    assert note is None
    merged = enrich.merge_concept_rows(rows, rows)
    assert len(merged) == 3


def test_next_rebalance_skips_holiday():
    assert calendar_cn.next_session("2026-12-31") == "2027-01-04"
    assert build.next_weekday("2026-12-31") == "2027-01-04"
    assert build.next_weekday("2026-12-31") != "2027-01-01"
    assert calendar_cn.is_trading_day("2027-01-01") is False
    assert calendar_cn.is_trading_day("2027-01-02") is False
    assert calendar_cn.is_trading_day("2027-01-03") is False
    assert calendar_cn.is_trading_day("2027-01-04") is True
    assert build.next_weekday("2026-11-06") == "2026-11-09"
    assert build.next_weekday("2026-09-30") == "2026-10-08"
    assert build.next_weekday("2027-02-04") == "2027-02-15"
    official = {"rebalance_date": "2026-12-31", "next_rebalance": build.next_weekday("2026-12-31")}
    assert official["next_rebalance"] == "2027-01-04"


def test_fallback_tag_and_missing_marks():
    # 正式词典规则不变：有关键词仍走原 classify。
    assert build.classify("光伏边框+机器人", CFG)[:2] == ("pv", "光伏")
    stock = {"reason": "网络安全+边缘AI+MAGI-2开源", "hybk": "通信设备",
             "theme_id": None, "theme": None, "float_yi": 40.0, "lbc_known": True}
    build.apply_display_tag(stock, CFG)
    assert stock["theme_id"] is None
    assert stock["display_theme"] == "网络安全"
    assert stock["fallback"] is True
    assert stock["tag_missing"] is False

    alias = {"reason": "减速器+精密传动+收购金旺达", "hybk": "通用设备",
             "theme_id": None, "theme": None}
    build.apply_display_tag(alias, CFG)
    assert alias["theme_id"] is None and alias["display_theme"] == "机器人"
    assert alias["tag_source"] == "alias"

    metal = {"reason": "铜价上涨+巨龙铜业+盐湖提锂", "hybk": "工业金属",
             "theme_id": None, "theme": None}
    build.apply_display_tag(metal, CFG)
    assert metal["display_theme"] == "有色金属" and metal["theme_id"] is None

    industry = {"reason": "", "hybk": "软件开发", "theme_id": None, "theme": None}
    build.apply_display_tag(industry, CFG)
    assert industry["display_theme"] == "软件开发" and industry["tag_source"] == "industry"

    blank = {"reason": "", "hybk": "", "theme_id": None, "theme": None}
    build.apply_display_tag(blank, CFG)
    assert blank["tag_missing"] is True and blank["display_theme"] == "未标注"

    official = {"reason": "人形机器人+减速器", "hybk": "", "theme_id": "robot", "theme": "机器人"}
    build.apply_display_tag(official, CFG)
    assert official["theme_id"] == "robot" and official["fallback"] is False

    missing = build.stock_missing_fields({"float_yi": None, "lbc_known": False})
    assert "流通市值" in missing and "连板数" in missing
    assert "20日均成交额" in missing and "公告排雷" in missing
    theme_miss = build.theme_missing_fields({
        "day": {"state": "missing", "text": "缺数据：还没有逐日题材档案，不能推定第几天"},
        "capacity": {"state": "missing", "text": "缺数据：未绑定板块，成交额和中军未核"},
    })
    assert "题材天数" in theme_miss and "中军趋势" in theme_miss and "板块成交额" in theme_miss

    # 正式门槛字段仍在 config，测试不改 kings / echelon_min / lbc_min。
    cfg = common.load("config.json")
    assert cfg["kings"] == 4 and cfg["echelon_min"] == 5 and cfg["lbc_min"] == 2
    assert cfg["weight_each"] == 7.5 and cfg["weight_cap"] == 30


def test_page_and_snapshot_contract():
    page = open(os.path.join(common.ROOT, "index.html"), encoding="utf-8").read()
    assert "不完整" in page and "涨停标注" in page
    assert "ratio" in page
    latest = json.load(open(os.path.join(common.ROOT, "data", "latest.json"), encoding="utf-8"))
    official = json.load(open(os.path.join(common.ROOT, "data", "official.json"), encoding="utf-8"))
    # 快照日期字段在本次修复后不得再落到 2027-01-01。
    if latest.get("data_date") == "2026-12-31":
        assert latest.get("next_date") == "2027-01-04"
        assert official.get("next_rebalance") == "2027-01-04"
        flow = latest.get("concept_flow") or {}
        if flow.get("count") == 400 or flow.get("fetched") == 400:
            assert flow.get("status") != "ok"
            assert "400/576" in str(flow.get("ratio") or "") or "400/576" in " ".join(latest.get("failed") or [])


def main():
    test_incomplete_concept_flow_not_ok()
    test_concept_page_retry_and_dedup()
    test_next_rebalance_skips_holiday()
    test_fallback_tag_and_missing_marks()
    test_page_and_snapshot_contract()
    print("health-fix tests ok")


if __name__ == "__main__":
    main()
