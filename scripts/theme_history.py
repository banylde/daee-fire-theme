"""题材历史：窗口活跃天数、板块成交额、中军字段。

天数通过区间、中军市值上下限读自 config（文档已写明的规则），写入后才记 pass/fail。
未绑定板块、序列不足、缺 K 线仍记 missing。pending 不是 pass。不自动确认催化。
"""
from __future__ import annotations


def theme_memberships(daily, cfg, classify_fn):
    """按已有关键词规则，把每日收盘涨停股票归到题材。"""
    out = {}
    for day, payload in (daily or {}).items():
        groups = {}
        for row in payload.get("close_limit") or []:
            reason = row.get("reason") or ""
            if not reason:
                continue
            tid, name, denied = classify_fn(reason, cfg)
            if not tid:
                continue
            g = groups.setdefault(tid, {
                "id": tid, "name": name, "denied": denied, "members": [],
            })
            g["members"].append(row)
        for tid, g in groups.items():
            mem = g["members"]
            lbcs = [m.get("lbc") for m in mem if m.get("lbc") is not None]
            again = [m for m in mem if m.get("is_again_limit") in (1, True, "1")]
            height = max(lbcs) if lbcs else None
            height_evidence = "lbc" if lbcs else ("is_again_limit_only" if again else "missing")
            out.setdefault(tid, {"id": tid, "name": g["name"], "days": {}})
            out[tid]["days"][day] = {
                "n": len(mem),
                "height": height,
                "height_evidence": height_evidence,
                "has_lbc2": (max(lbcs) >= 2) if lbcs else None,
                "again_limit_n": len(again),
                "denied": g["denied"],
                "members": [{"code": m["code"], "name": m["name"], "lbc": m.get("lbc"),
                             "reason": m.get("reason"), "is_again_limit": m.get("is_again_limit")}
                            for m in mem],
            }
    return out


def streak_and_count(active_days, sessions, asof):
    """返回窗口累计活跃天数、截至 asof 的连续天数、上次活跃日。

    连续天数口径：从 asof 起沿交易日历往前数，连续出现该题材至少 1 只收盘涨停的交易日。
    若 asof 当日无该题材涨停，连续天数 = 0。
    """
    active = set(active_days or [])
    sessions = [d for d in sessions if d <= asof]
    count = sum(1 for d in sessions if d in active)
    last = None
    for d in reversed(sessions):
        if d in active:
            last = d
            break
    streak = 0
    for d in reversed(sessions):
        if d in active:
            streak += 1
        else:
            break
    return {
        "window_active_days": count,
        "streak_to_asof": streak,
        "last_active": last,
        "asof_active": asof in active,
        "asof": asof,
        "definition": "连续天数=自 asof 起向前连续有该题材收盘涨停的交易日数；asof 无则 0",
    }


def day_gate_from_history(stats, cfg=None):
    """启动/加速第 day_min–day_max 天为通过。区间来自 config，缺配置则 missing。"""
    cfg = cfg or {}
    day_min = cfg.get("day_min")
    day_max = cfg.get("day_max")
    if day_min is None or day_max is None:
        return {
            "state": "missing",
            "text": "缺数据：config 未写 day_min/day_max，不能判定天数门槛",
            "stats": stats,
        }
    day_min, day_max = int(day_min), int(day_max)
    if not stats or stats.get("window_active_days") is None:
        return {"state": "missing", "text": "缺数据：还没有逐日题材档案，不能推定第几天", "stats": stats}
    streak = int(stats.get("streak_to_asof") or 0)
    asof_active = bool(stats.get("asof_active"))
    text = "截至 %s 连续第 %d 天（窗口累计 %d 天，通过区间 %d–%d，上次活跃 %s）" % (
        "当日有涨停" if asof_active else "当日无涨停",
        streak,
        stats.get("window_active_days") or 0,
        day_min,
        day_max,
        stats.get("last_active") or "无",
    )
    if not asof_active or streak <= 0:
        return {"state": "fail", "text": text + "；当日无该题材收盘涨停，天数未过", "stats": stats}
    if day_min <= streak <= day_max:
        return {"state": "pass", "text": text + "；在启动/加速窗口内", "stats": stats}
    return {"state": "fail", "text": text + "；不在启动/加速窗口内", "stats": stats}


def board_capacity(board_id, asof, amp_ratio, series=None):
    """只用已绑定板块的真实日成交额。禁止用个股成交额替代。"""
    if not board_id:
        return {
            "state": "missing",
            "text": "缺数据：未绑定板块，不能用个股成交额冒充题材成交额",
            "amount_ok": False,
            "series": [],
            "board": None,
        }
    bname, lines = None, series
    if lines is None:
        from build import board_amount, ymd
        bname, lines = board_amount(board_id, ymd(asof), lmt=60)
    else:
        bname = board_id
    today = [a for d, a in lines if d == asof]
    prev = [a for d, a in lines if d < asof][-5:]
    if not today or len(prev) < 3:
        return {
            "state": "missing",
            "text": "缺数据：板块成交额序列不足（%s，今日%s，前序%d根）" % (
                bname or board_id, "有" if today else "无", len(prev)),
            "amount_ok": False,
            "series": lines or [],
            "board": bname or board_id,
        }
    med = sorted(prev)[len(prev) // 2]
    ratio = (today[0] / med) if med else None
    if not ratio:
        return {
            "state": "missing",
            "text": "缺数据：前5日中位数为 0（%s）" % (bname or board_id),
            "amount_ok": False,
            "series": lines,
            "board": bname or board_id,
        }
    amplified = ratio >= float(amp_ratio)
    return {
        "state": "computed",
        "amount_ok": amplified,
        "ratio": round(ratio, 4),
        "amp_ratio": float(amp_ratio),
        "today_amount": today[0],
        "prev5_median": med,
        "board": bname or board_id,
        "series": lines,
        "text": "成交额为前5日中位数的 %.2f 倍（门槛 %.2f，%s，板块 %s）" % (
            ratio, float(amp_ratio), "已放大" if amplified else "未放大", bname or board_id),
    }


def midcap_fields(members, cfg=None):
    """只整理流通市值字段，不核均线。容量侧仍记 missing，不能据此 pass。"""
    cfg = cfg or {}
    mid_min = cfg.get("float_mid_min_yi")
    mid_max = cfg.get("float_mid_max_yi")
    rows = []
    for m in members or []:
        fy = m.get("float_yi")
        in_band = None
        if fy is not None and mid_min is not None and mid_max is not None:
            in_band = float(mid_min) <= float(fy) <= float(mid_max)
        rows.append({
            "code": m.get("code"), "name": m.get("name"), "float_yi": fy,
            "close": m.get("close"), "in_mid_band": in_band,
        })
    return {
        "state": "missing",
        "ok": False,
        "text": "中军均线未核（仅市值字段，不能让容量通过）",
        "members": rows,
    }


def midcap_gate(members, bars_by_code=None, asof=None, cfg=None):
    """合格中军：流通市值在 [float_mid_min_yi, float_mid_max_yi]，且收盘 > MA60（2026-12-10 起）。"""
    cfg = cfg or {}
    mid_min = cfg.get("float_mid_min_yi")
    mid_max = cfg.get("float_mid_max_yi")
    if mid_min is None or mid_max is None:
        return {
            "state": "missing",
            "text": "缺数据：config 未写 float_mid_min_yi/float_mid_max_yi，中军不能判定",
            "ok": False,
            "members": [],
        }
    mid_min, mid_max = float(mid_min), float(mid_max)
    rows = []
    any_checked = False
    any_ok = False
    missing_bars = 0
    for m in members or []:
        code = str(m.get("code") or "")
        fy = m.get("float_yi")
        ma = None
        if bars_by_code is not None and asof and code:
            try:
                import ma20 as ma20mod
                ma = ma20mod.ma_check(bars_by_code.get(code) or [], asof, window=int((cfg or {}).get('ma_buy_window') or 60))
            except Exception as e:
                ma = {"pass": False, "reason": "MA60计算失败：%s" % e}
        if ma is None:
            missing_bars += 1
            rows.append({
                "code": code, "name": m.get("name"), "float_yi": fy,
                "close": m.get("close"), "ma20": None, "above_ma20": None,
                "ok": False, "why": "缺K线，中军未核",
            })
            continue
        any_checked = True
        above = bool(ma.get("pass"))
        in_band = fy is not None and mid_min <= float(fy) <= mid_max
        ok = bool(in_band and above)
        if ok:
            any_ok = True
        why = []
        if fy is None:
            why.append("流通市值缺数据")
        elif not in_band:
            why.append("流通市值%.2f亿，不在%.0f–%.0f亿" % (float(fy), mid_min, mid_max))
        else:
            why.append("流通市值%.2f亿，在中军区间" % float(fy))
        why.append(ma.get("reason") or ("站上MA60" if above else "未站上MA60"))
        rows.append({
            "code": code, "name": m.get("name"), "float_yi": fy,
            "close": ma.get("close"), "ma20": ma.get("ma20"), "above_ma20": above,
            "ok": ok, "why": "；".join(why),
        })
    if not members:
        return {"state": "missing", "text": "缺数据：题材无成员，中军未核", "ok": False, "members": rows}
    if not any_checked and missing_bars:
        return {
            "state": "missing",
            "text": "缺数据：成员均无MA60所需K线，中军未核（市值区间 %.0f–%.0f 亿）" % (mid_min, mid_max),
            "ok": False,
            "members": rows,
        }
    if any_ok:
        return {
            "state": "pass",
            "text": "有合格中军（流通市值 %.0f–%.0f 亿且收盘>MA60）" % (mid_min, mid_max),
            "ok": True,
            "members": rows,
        }
    return {
        "state": "fail",
        "text": "无合格中军（流通市值 %.0f–%.0f 亿且收盘>MA60）" % (mid_min, mid_max),
        "ok": False,
        "members": rows,
    }


def capacity_gate(amount, midcap):
    """容量：板块成交额放大且有合格中军。缺任一侧数据则 missing，不算 pass。"""
    amount = amount or {}
    midcap = midcap or {}
    amt_text = amount.get("text") or "成交额缺数据"
    mid_text = midcap.get("text") or "中军缺数据"
    text = "%s；%s" % (amt_text, mid_text)

    if amount.get("state") == "missing" or midcap.get("state") == "missing":
        return {
            "state": "missing",
            "text": text,
            "amount": {k: amount[k] for k in amount if k != "series"},
            "midcap_state": midcap.get("state"),
        }
    if amount.get("amount_ok") and midcap.get("ok"):
        return {
            "state": "pass",
            "text": text,
            "amount": {k: amount[k] for k in amount if k != "series"},
            "midcap_state": midcap.get("state"),
        }
    return {
        "state": "fail",
        "text": text,
        "amount": {k: amount[k] for k in amount if k != "series"},
        "midcap_state": midcap.get("state"),
    }


def enrich_theme(theme, history_groups, sessions, asof, cfg, amount=None, midcap=None):
    tid = theme.get("id")
    g = (history_groups or {}).get(tid) or {"days": {}}
    stats = streak_and_count(g.get("days") or {}, sessions, asof)
    day = day_gate_from_history(stats, cfg)
    cap = capacity_gate(amount, midcap)
    echelons = []
    for d in sessions:
        rec = (g.get("days") or {}).get(d)
        if rec:
            echelons.append({
                "date": d, "n": rec["n"], "height": rec.get("height"),
                "has_lbc2": rec.get("has_lbc2"),
                "height_evidence": rec.get("height_evidence"),
            })
    out = dict(theme)
    out["day"] = day
    out["capacity"] = cap
    out["history"] = {
        "window_active_days": stats["window_active_days"],
        "streak_to_asof": stats["streak_to_asof"],
        "last_active": stats["last_active"],
        "echelon_days": echelons,
        "day_definition": stats["definition"],
    }
    states = [
        (out.get("catalyst") or {}).get("state"),
        (out.get("echelon") or {}).get("state"),
        (out.get("capacity") or {}).get("state"),
        (out.get("day") or {}).get("state"),
    ]
    out["qualified"] = states == ["pass", "pass", "pass", "pass"]
    return out
