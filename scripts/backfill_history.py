#!/usr/bin/env python3
"""本地回填近两个自然月涨停/炸板历史、题材活跃与板块成交额，并生成观察池输入。

不 git push，不对外发布，不真实下单。同数据源连续失败两次则停止该源并记录缺口。
"""
from __future__ import annotations
import json
import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common
import calendar_window
import zt_history
import theme_history
import ma20 as ma20mod
from build import classify, ymd

MONTHS = 2
DAILY_DIR = os.path.join(common.ROOT, "data", "history", "daily")
COVER_PATH = "data/history/coverage.json"
BOARD_DIR = os.path.join(common.ROOT, "data", "history", "boards")
BARS_DIR = os.path.join(common.ROOT, "data", "history", "bars")


def _save(path, obj):
    os.makedirs(os.path.dirname(path) if os.path.dirname(path) else ".", exist_ok=True)
    common.save(path, obj) if not os.path.isabs(path) else _save_abs(path, obj)


def _save_abs(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, path)


def load_json(path):
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def fetch_source(fn, day, source, state):
    """state[source] = {consecutive_fail, stopped, gaps}。失败两次停该源。"""
    st = state.setdefault(source, {"consecutive_fail": 0, "stopped": False, "gaps": [], "ok_days": 0})
    if st["stopped"]:
        return None, "source_stopped"
    try:
        obj = fn(day)
        if obj.get("incomplete"):
            raise RuntimeError("%s %s 不完整 got=%s" % (source, day, obj.get("got")))
        st["consecutive_fail"] = 0
        st["ok_days"] += 1
        return obj, None
    except Exception as e:
        st["consecutive_fail"] += 1
        st["gaps"].append({"date": day, "error": str(e)})
        if st["consecutive_fail"] >= 2:
            st["stopped"] = True
            st["stopped_at"] = day
            st["stopped_reason"] = "连续两次失败，停止该数据源：%s" % e
        return {"error": str(e), "date": day}, str(e)


def main():
    cfg = common.load("config.json")
    refresh = "--refresh" in sys.argv
    skip_ma20 = "--skip-ma20" in sys.argv
    # 日历
    try:
        dates = zt_history.index_dates("20500101", lmt=120)
    except Exception as e:
        # 再试一次
        try:
            time.sleep(0.8)
            dates = zt_history.index_dates("20500101", lmt=120)
        except Exception as e2:
            print("日历连续两次失败，停止。", e, e2)
            sys.exit(2)
    if not dates:
        print("日历为空，停止")
        sys.exit(2)
    asof = os.environ.get("ASOF") or dates[-1]
    asof = asof[:10]
    if asof not in dates:
        dates.append(asof)
        dates.sort()
    now = common.now_bj()
    if not os.environ.get("ASOF") and asof == now.date().isoformat() and now.hour * 60 + now.minute < 15 * 60 + 10 and len(dates) > 1:
        asof = dates[-2]
    win = calendar_window.rolling_n_calendar_months(asof, MONTHS)
    sessions = calendar_window.sessions_in_window(dates, win["start"], win["end"])
    if not sessions:
        print("窗口内无交易日", win)
        sys.exit(2)
    print("窗口", win["start"], "至", win["end"], "含端点，交易日", len(sessions), "asof", asof)

    state = {}
    daily = {}
    for i, day in enumerate(sessions):
        daily_path = os.path.join(DAILY_DIR, "%s.json" % day)
        if not refresh and os.path.isfile(daily_path):
            daily[day] = load_json(daily_path)
            print("缓存", day)
            continue
        ths_up, e1 = fetch_source(zt_history.fetch_ths_limit_up, day, "ths_limit_up", state)
        ths_open, e2 = fetch_source(zt_history.fetch_ths_open_limit, day, "ths_open_limit", state)
        em_zt, e3 = fetch_source(lambda d: zt_history.fetch_em_pool("getTopicZTPool", d), day, "em_zt", state)
        em_zb, e4 = fetch_source(lambda d: zt_history.fetch_em_pool("getTopicZBPool", d), day, "em_zb", state)
        # 东财历史接口对较旧日期可能稳定返回空，空池不算连续失败（避免误停），但记覆盖缺口
        for src, obj, err_key in (
            ("em_zt", em_zt, e3),
            ("em_zb", em_zb, e4),
        ):
            if obj and not obj.get("error") and (obj.get("tc") in (0, None) and obj.get("got") == 0):
                obj["empty"] = True
                state[src]["consecutive_fail"] = 0  # 空不是故障
                if state[src]["ok_days"] and obj.get("got") == 0:
                    pass
        merged = zt_history.merge_day(
            day,
            None if (ths_up or {}).get("error") else ths_up,
            None if not em_zt or em_zt.get("error") or em_zt.get("empty") else em_zt,
            None if (ths_open or {}).get("error") else ths_open,
            None if not em_zb or em_zb.get("error") or em_zb.get("empty") else em_zb,
        )
        # 空的东财仍写入覆盖说明
        if em_zt and em_zt.get("empty"):
            merged["coverage"]["em_zt"] = {"ok": False, "reason": "东方财富该日涨停池为空（接口无历史或当日无记录）", "got": 0, "total": em_zt.get("tc")}
        if em_zb and em_zb.get("empty"):
            merged["coverage"]["em_zb"] = {"ok": False, "reason": "东方财富该日炸板池为空（接口无历史或当日无记录）", "got": 0, "total": em_zb.get("tc")}
        _save_abs(daily_path, merged)
        zt_history.save_raw("ths_limit_up", day, ths_up or {})
        zt_history.save_raw("ths_open_limit", day, ths_open or {})
        if em_zt:
            zt_history.save_raw("em_zt", day, em_zt)
        if em_zb:
            zt_history.save_raw("em_zb", day, em_zb)
        daily[day] = merged
        print("日", day, "收盘涨停", merged["coverage"]["close_limit_n"],
              "触板", merged["coverage"]["touch_only_n"],
              "ths", merged["coverage"]["ths_limit_up"],
              "em_zt", merged["coverage"]["em_zt"].get("ok"),
              "stopped", {k: v.get("stopped") for k, v in state.items() if v.get("stopped")})
        time.sleep(0.12)

    # 板块成交额：只拉配置里已绑定 board 的题材，不用个股额替代
    boards = {}
    board_gaps = []
    for rule in cfg.get("themes") or []:
        bk = rule.get("board") or ""
        if not bk:
            board_gaps.append({"theme": rule.get("name"), "id": rule.get("id"), "reason": "未绑定板块"})
            continue
        path = os.path.join(BOARD_DIR, "%s.json" % rule["id"])
        try:
            if not refresh and os.path.isfile(path):
                rec = load_json(path)
            else:
                from build import board_amount
                name, series = board_amount(bk, ymd(asof), lmt=60)
                rec = {"id": rule["id"], "name": rule["name"], "board": bk, "board_name": name, "asof": asof, "series": series}
                _save_abs(path, rec)
            boards[rule["id"]] = rec
            print("板块", rule["name"], rec.get("board_name"), "根数", len(rec.get("series") or []))
        except Exception as e:
            board_gaps.append({"theme": rule.get("name"), "id": rule.get("id"), "board": bk, "error": str(e)})
            print("板块失败", rule["name"], e)

    groups = theme_history.theme_memberships(daily, cfg, classify)
    hist_out = {}
    for tid, g in groups.items():
        stats = theme_history.streak_and_count(g.get("days") or {}, sessions, asof)
        hist_out[tid] = {
            "id": tid,
            "name": g["name"],
            "stats": stats,
            "days": g.get("days") or {},
            "board": boards.get(tid),
        }
    _save("data/history/themes.json", {"asof": asof, "window": win, "sessions": sessions, "themes": hist_out})

    # 观察池先不强制拉完全部均线；默认拉。失败两次停均线源。
    codes = {}
    for day, payload in daily.items():
        for row in payload.get("close_limit") or []:
            codes[row["code"]] = row.get("name") or codes.get(row["code"]) or ""
    bars_by_code = {}
    ma_state = {"consecutive_fail": 0, "stopped": False, "gaps": [], "ok": 0, "cached": 0}
    if not skip_ma20:
        for i, code in enumerate(sorted(codes)):
            cache = os.path.join(BARS_DIR, "%s.json" % code)
            if not refresh and os.path.isfile(cache):
                rec = load_json(cache)
                if rec and rec.get("asof") == asof and rec.get("bars"):
                    bars_by_code[code] = rec["bars"]
                    ma_state["cached"] += 1
                    continue
            if ma_state["stopped"]:
                ma_state["gaps"].append({"code": code, "error": "source_stopped"})
                continue
            try:
                rows, src = ma20mod.fetch_qfq_bars(code, lmt=40, end=ymd(asof))
                bars_by_code[code] = rows
                _save_abs(cache, {"code": code, "name": codes[code], "asof": asof, "source": src, "bars": rows})
                ma_state["ok"] += 1
                ma_state["consecutive_fail"] = 0
            except Exception as e:
                ma_state["consecutive_fail"] += 1
                ma_state["gaps"].append({"code": code, "error": str(e)})
                if ma_state["consecutive_fail"] >= 2:
                    ma_state["stopped"] = True
                    ma_state["stopped_reason"] = "前复权K线连续两次失败，停止后续均线回填：%s" % e
            if i % 20 == 19:
                print("均线进度", i + 1, "/", len(codes), "ok", ma_state["ok"], "cached", ma_state["cached"], "gaps", len(ma_state["gaps"]))
            time.sleep(0.08)

    import watch_pool as wp
    today_payload = daily.get(asof) or {"close_limit": []}
    # 当日暂无完整四条题材结构（由 build.py 重筛写入）。此处先按空题材生成观察池，正式角色在 build 钩子里重算。
    pool = wp.build_watch_pool(
        daily, win, sessions, cfg, classify, today_themes=[],
        bars_by_code=bars_by_code, asof=asof, last_session=asof, calendar=dates,
        lbc_min_leader=cfg.get("lbc_min") or 2,
    )
    common.save("data/watch_pool.json", pool)

    # 覆盖率
    ths_ok = sum(1 for d in sessions if ((daily.get(d) or {}).get("coverage") or {}).get("ths_limit_up", {}).get("ok"))
    em_ok = sum(1 for d in sessions if ((daily.get(d) or {}).get("coverage") or {}).get("em_zt", {}).get("ok"))
    ths_zb_ok = sum(1 for d in sessions if ((daily.get(d) or {}).get("coverage") or {}).get("ths_open_limit", {}).get("ok"))
    em_zb_ok = sum(1 for d in sessions if ((daily.get(d) or {}).get("coverage") or {}).get("em_zb", {}).get("ok"))
    coverage = {
        "asof": asof,
        "computed_at": common.now_bj().strftime("%Y-%m-%d %H:%M"),
        "window": win,
        "session_count": len(sessions),
        "sessions": sessions,
        "sources": {
            "ths_limit_up": {"ok_days": ths_ok, "coverage": round(ths_ok / len(sessions), 4), "state": state.get("ths_limit_up")},
            "ths_open_limit": {"ok_days": ths_zb_ok, "coverage": round(ths_zb_ok / len(sessions), 4), "state": state.get("ths_open_limit")},
            "em_zt": {"ok_days": em_ok, "coverage": round(em_ok / len(sessions), 4), "state": state.get("em_zt"),
                      "note": "东方财富 push2ex 涨停池对较旧日期常返回空，空记为无覆盖，不以涨幅补全。"},
            "em_zb": {"ok_days": em_zb_ok, "coverage": round(em_zb_ok / len(sessions), 4), "state": state.get("em_zb")},
        },
        "board_backfill": {"got": list(boards.keys()), "gaps": board_gaps},
        "ma20": {"universe": len(codes), "fetched": ma_state["ok"], "cached": ma_state["cached"],
                 "missing": len(codes) - len(bars_by_code), "stopped": ma_state["stopped"],
                 "gaps_preview": (ma_state["gaps"] or [])[:20], "gap_n": len(ma_state["gaps"])},
        "watch_pool": {"count": pool["count"], "historical_only": pool["historical_only"],
                       "today_still_limit": pool["today_still_limit"],
                       "touch_only_not_in_pool": len(pool["touch_only_not_in_pool"]),
                       "necessary_ok_count": pool["necessary_ok_count"]},
        "notes": [
            "收盘封涨停主源为同花顺 limit_up_pool，并在东财有记录的交易日交叉核对。",
            "盘中触板主源为同花顺 open_limit_pool（已与当日东财炸板池对上），仅触板不计入观察池。",
            "未绑定板块的题材成交额保持缺数据，不用个股成交额替代。",
            "本文件由本地回填生成，未对外发布。",
        ],
    }
    common.save(COVER_PATH, coverage)
    print("观察池", pool["count"], "仅历史", pool["historical_only"], "今日仍封", pool["today_still_limit"],
          "仅触板", len(pool["touch_only_not_in_pool"]))
    print("覆盖 同花顺涨停", ths_ok, "/", len(sessions), "东财涨停", em_ok, "/", len(sessions),
          "同花顺炸板", ths_zb_ok, "/", len(sessions), "东财炸板", em_zb_ok, "/", len(sessions))
    print("均线", "fetched", ma_state["ok"], "cached", ma_state["cached"], "missing", len(codes) - len(bars_by_code), "stopped", ma_state["stopped"])
    if any((state.get(s) or {}).get("stopped") for s in state) or ma_state["stopped"]:
        print("有数据源中途停止，详见", COVER_PATH)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
