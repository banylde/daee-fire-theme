"""火部新增买入过滤（2026-12-10 新口径）。

必要条件：
1. 催化：盈盈早报硬信号映射到该细分题材（或既有 manual_catalyst 已确认）
2. 近 30 个自然日有收盘封涨停（当日涨停即满足；历史涨停只是跟踪池）
3. 细分题材中军：流通市值 50–300 亿元
4. 收盘价 > MA60（前复权）

不再以龙一/龙二为买入必要条件。一字板/尾盘/ST 回避。
旧四条门槛（催化/梯队/容量/天数）可算且未过时写入审计，但缺板块绑定、缺日归档、manual 为空不再阻断买入。
情绪退潮最多 1 只；最多 4 只；同一题材最多一只；权重沿用 config.weight_each。
"""
from __future__ import annotations

from datetime import date, timedelta

from ma20 import freshness_check, ma_check, MA60_WINDOW
from theme_leaders import _is_avoid


def _midcap_ok(float_yi, cfg):
    mid_min = float(cfg.get("float_mid_min_yi") if cfg.get("float_mid_min_yi") is not None else 50)
    mid_max = float(cfg.get("float_mid_max_yi") if cfg.get("float_mid_max_yi") is not None else 300)
    if float_yi is None:
        return False, "流通市值缺数据", mid_min, mid_max
    fy = float(float_yi)
    if mid_min <= fy <= mid_max:
        return True, "流通市值%.2f亿，在中军区间%.0f–%.0f亿" % (fy, mid_min, mid_max), mid_min, mid_max
    return False, "流通市值%.2f亿，不在中军区间%.0f–%.0f亿" % (fy, mid_min, mid_max), mid_min, mid_max


def _in_limit_up_30d(stock, asof, watch_codes=None):
    """近30自然日收盘涨停。当日成员默认算入；watch_codes 来自观察池。"""
    code = str((stock or {}).get("code") or "")
    if not code:
        return False, "代码缺失"
    # 当日题材成员即当日涨停
    if stock.get("limit_type") is not None or stock.get("lbc") is not None or stock.get("reason") is not None:
        # 成员来自涨停池
        return True, "信号日收盘涨停，计入近30日涨停跟踪"
    if watch_codes and code in watch_codes:
        return True, "近30日观察池内有收盘涨停"
    return False, "近30日无收盘涨停证据"


def theme_catalyst_ok(theme):
    cat = (theme or {}).get("catalyst") or {}
    state = cat.get("state")
    if state == "pass":
        return True, cat.get("text") or "催化通过"
    if state == "missing":
        return False, cat.get("text") or "催化缺数据"
    return False, cat.get("text") or "催化未通过"


def evaluate_new_buy(stock, theme, bars, asof, last_session, calendar=None, data_date=None,
                     cfg=None, watch_codes=None):
    """判断一只股票当日能否作为新增买入候选。"""
    cfg = cfg or {}
    code = str((stock or {}).get("code") or "")
    name = (stock or {}).get("name")
    out = {
        "pass": False,
        "code": code,
        "name": name,
        "theme": (theme or {}).get("name"),
        "theme_id": (theme or {}).get("id"),
        "leader_role": None,
        "ma60": None,
        "float_yi": (stock or {}).get("float_yi"),
        "catalyst": (theme or {}).get("catalyst"),
        "reasons": [],
        "asof": asof,
        "data_date": data_date,
        "old_gates_audit": {
            "echelon": (theme or {}).get("echelon"),
            "capacity": (theme or {}).get("capacity"),
            "day": (theme or {}).get("day"),
            "qualified_old": bool((theme or {}).get("qualified")),
        },
    }
    fresh_ok, fresh_why = freshness_check(data_date or asof, last_session)
    if not fresh_ok:
        out["reasons"].append(fresh_why)
        return out

    avoid, avoid_why = _is_avoid(stock or {})
    if avoid:
        out["reasons"].append(avoid_why or "回避")
        return out

    cat_ok, cat_why = theme_catalyst_ok(theme)
    out["reasons"].append(cat_why)
    if not cat_ok:
        return out

    zt_ok, zt_why = _in_limit_up_30d(stock, asof, watch_codes=watch_codes)
    out["reasons"].append(zt_why)
    if not zt_ok:
        return out

    mid_ok, mid_why, _, _ = _midcap_ok((stock or {}).get("float_yi"), cfg)
    out["reasons"].append(mid_why)
    if not mid_ok:
        return out

    ma = ma_check(bars, asof, window=int(cfg.get("ma_buy_window") or MA60_WINDOW), calendar=calendar)
    out["ma60"] = ma
    if not ma.get("pass"):
        out["reasons"].append(ma.get("reason") or "均线检查未通过")
        return out
    out["reasons"].append(ma.get("reason"))

    # 旧门槛可算且未过：只审计，不阻断
    for key in ("echelon", "capacity", "day"):
        g = (theme or {}).get(key) or {}
        if g.get("state") == "fail":
            out["reasons"].append("旧门槛审计·%s未过：%s" % (key, g.get("text") or ""))
        elif g.get("state") == "missing":
            out["reasons"].append("旧门槛审计·%s缺数据：不阻断" % key)

    out["pass"] = True
    out["reasons"].append("满足新口径买入必要条件（催化+近30日涨停+中军+MA60），收盘出信号、次日开盘模拟成交")
    return out


def pick_one_per_theme(theme, bars_by_code, asof, last_session, calendar=None, data_date=None,
                       cfg=None, watch_codes=None):
    """同一题材最多一只：优先流通市值更接近区间中位、连板更高者。"""
    cfg = cfg or {}
    mid_min = float(cfg.get("float_mid_min_yi") if cfg.get("float_mid_min_yi") is not None else 50)
    mid_max = float(cfg.get("float_mid_max_yi") if cfg.get("float_mid_max_yi") is not None else 300)
    mid = (mid_min + mid_max) / 2.0
    members = list((theme or {}).get("members") or [])

    def sort_key(m):
        fy = m.get("float_yi")
        dist = abs(float(fy) - mid) if fy is not None else 1e9
        lbc = int(m.get("lbc") or 0)
        return (dist, -lbc, str(m.get("code") or ""))

    members.sort(key=sort_key)
    tried = []
    for m in members:
        ev = evaluate_new_buy(
            m, theme, (bars_by_code or {}).get(str(m.get("code"))) or [],
            asof, last_session, calendar=calendar, data_date=data_date,
            cfg=cfg, watch_codes=watch_codes,
        )
        tried.append(ev)
        if ev["pass"]:
            ev["picked"] = True
            # 不把 ev 自身放进 all_tried，避免 JSON 环形引用
            ev["all_tried"] = [dict(x) for x in tried if x is not ev]
            ev["all_tried"].append({k: v for k, v in ev.items() if k != "all_tried"})
            return ev
    return {
        "pass": False,
        "code": None,
        "name": None,
        "theme": (theme or {}).get("name"),
        "picked": False,
        "reasons": [("%s：" % (x.get("code") or "?")) + "；".join(x.get("reasons") or []) for x in tried] or ["题材无成员"],
        "all_tried": [dict(x) for x in tried],
    }


def select_official_buys(themes, sentiment, bars_by_code, asof, last_session, calendar=None,
                         data_date=None, cfg=None, watch_codes=None):
    """新口径选股写入正式名单。退潮最多 1 只；不凑数。"""
    cfg = cfg or {}
    cap = int(cfg.get("kings") or 4)
    weight = float(cfg.get("weight_each") or 7.5)
    status = (sentiment or {}).get("status")
    reasons = []
    if status == "暂停入选":
        return {"items": [], "reasons": ["情绪数据不完整，暂停入选"], "audit": [], "cap": 0, "weight_each": weight}
    if status == "退潮":
        cap = 1
        reasons.append("情绪退潮，新开仓最多 1 只，不强制满仓")
    audit = []
    items = []
    # 先处理有催化的题材
    ordered = sorted(
        list(themes or []),
        key=lambda t: (
            0 if ((t.get("catalyst") or {}).get("state") == "pass") else 1,
            -(t.get("n") or 0),
            -(t.get("height") if isinstance(t.get("height"), int) else -1),
            t.get("name") or "",
        ),
    )
    for theme in ordered:
        ev = pick_one_per_theme(
            theme, bars_by_code, asof, last_session,
            calendar=calendar, data_date=data_date, cfg=cfg, watch_codes=watch_codes,
        )
        ev["theme"] = theme.get("name")
        ev["theme_id"] = theme.get("id")
        ev["theme_qualified_old"] = bool(theme.get("qualified"))
        audit.append(ev)
        if ev.get("pass") and ev.get("code") and len(items) < cap:
            ma = ev.get("ma60") or {}
            items.append({
                "code": ev["code"],
                "name": ev.get("name"),
                "theme": theme.get("name"),
                "theme_id": theme.get("id"),
                "weight": weight,
                "float_yi": ev.get("float_yi"),
                "ma60": ma.get("ma") if ma.get("ma") is not None else ma.get("ma20"),
                "close": ma.get("close"),
                "catalyst": ((theme.get("catalyst") or {}).get("text")),
                "reason": "；".join(ev.get("reasons") or []),
            })
        if len(items) >= cap:
            break
    if not items:
        reasons.append("没有同时满足催化+近30日涨停+中军(50–300亿)+收盘>MA60 的新增买入，不凑数")
    return {"items": items, "reasons": reasons, "audit": audit, "cap": cap, "weight_each": weight}


# ---- 兼容旧测试仍可能引用的符号 ----
from theme_leaders import rank_theme_members, theme_is_official_hot  # noqa: E402,F401
