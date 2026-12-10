"""火部新增买入过滤：热点题材龙一/龙二，且 close>MA20。必要而非充分，不自动买入，不因跌破均线卖出。"""
from __future__ import annotations

from ma20 import freshness_check, ma20_check
from theme_leaders import rank_theme_members, theme_is_official_hot


def evaluate_new_buy(stock, theme, bars, asof, last_session, calendar=None, data_date=None, lbc_min_leader=2):
    """判断一只股票当日能否作为新增买入候选。返回 {pass, reasons, ...}。"""
    code = str((stock or {}).get("code") or "")
    name = (stock or {}).get("name")
    out = {
        "pass": False,
        "code": code,
        "name": name,
        "theme": (theme or {}).get("name"),
        "leader_role": None,
        "ma20": None,
        "reasons": [],
        "asof": asof,
        "data_date": data_date,
    }
    fresh_ok, fresh_why = freshness_check(data_date or asof, last_session)
    if not fresh_ok:
        out["reasons"].append(fresh_why)
        return out
    hot_ok, hot_why = theme_is_official_hot(theme)
    if not hot_ok:
        out["reasons"].append(hot_why)
        # 仍标注题材内名次，便于对照，但不通过
    ranked = rank_theme_members((theme or {}).get("members") or [], lbc_min_leader=lbc_min_leader)
    info = (ranked.get("rank") or {}).get(code)
    if not info or info.get("role") not in ("龙一", "龙二"):
        why = (info or {}).get("reason") or ranked.get("note") or "不是该题材龙一或龙二"
        out["reasons"].append(why)
        out["leader_role"] = (info or {}).get("role")
    else:
        out["leader_role"] = info["role"]
        out["reasons"].append("%s：%s" % (info["role"], info.get("reason") or ""))
    ma = ma20_check(bars, asof, calendar=calendar)
    out["ma20"] = ma
    if not ma.get("pass"):
        out["reasons"].append(ma.get("reason") or "均线检查未通过")
    else:
        out["reasons"].append(ma.get("reason"))
    out["pass"] = bool(fresh_ok and hot_ok and out["leader_role"] in ("龙一", "龙二") and ma.get("pass"))
    if out["pass"]:
        out["reasons"].append("满足新增买入必要条件，仍须通过既有四王路径与风控，不因此自动买入")
    return out


def pick_one_per_theme(theme, bars_by_code, asof, last_session, calendar=None, data_date=None, lbc_min_leader=2):
    """同一题材最多取一只：先看龙一，龙一不通过再看龙二。维持不同题材要求。"""
    ranked = rank_theme_members((theme or {}).get("members") or [], lbc_min_leader=lbc_min_leader)
    tried = []
    for leader in ranked.get("leaders") or []:
        ev = evaluate_new_buy(
            leader, theme, (bars_by_code or {}).get(str(leader.get("code"))) or [],
            asof, last_session, calendar=calendar, data_date=data_date, lbc_min_leader=lbc_min_leader,
        )
        tried.append(ev)
        if ev["pass"]:
            ev["picked"] = True
            ev["all_tried"] = tried
            ev["theme_sort_note"] = ranked.get("sort")
            return ev
    return {
        "pass": False,
        "code": None,
        "name": None,
        "theme": (theme or {}).get("name"),
        "picked": False,
        "reasons": [x.get("code") + "：" + "；".join(x.get("reasons") or []) for x in tried] or [ranked.get("note") or "无线内龙一龙二"],
        "all_tried": tried,
    }


def select_official_buys(themes, sentiment, bars_by_code, asof, last_session, calendar=None, data_date=None, cfg=None):
    """从已合格题材里按既有顺序最多选 4 只，退潮最多 1 只；不凑数、不放大权重。"""
    cfg = cfg or {}
    lbc_min = int(cfg.get("lbc_min") or 2)
    cap = int(cfg.get("kings") or 4)
    weight = float(cfg.get("weight_each") or 7.5)
    status = (sentiment or {}).get("status")
    reasons = []
    if status == "暂停入选":
        return {"items": [], "reasons": ["情绪数据不完整，暂停入选"], "audit": []}
    if status == "退潮":
        cap = 1
        reasons.append("情绪退潮，新开仓最多 1 只，不强制满仓")
    audit = []
    items = []
    for theme in themes or []:
        ev = pick_one_per_theme(
            theme, bars_by_code, asof, last_session,
            calendar=calendar, data_date=data_date, lbc_min_leader=lbc_min,
        )
        ev["theme"] = theme.get("name")
        ev["theme_qualified"] = bool(theme.get("qualified"))
        audit.append(ev)
        if ev.get("pass") and ev.get("code") and len(items) < cap:
            items.append({
                "code": ev["code"],
                "name": ev.get("name"),
                "theme": theme.get("name"),
                "weight": weight,
                "leader_role": ev.get("leader_role"),
                "ma20": (ev.get("ma20") or {}).get("ma20"),
                "close": (ev.get("ma20") or {}).get("close"),
                "reason": "；".join(ev.get("reasons") or []),
            })
        if len(items) >= cap:
            break
    if not items:
        reasons.append("没有同时满足热点题材龙一/龙二且收盘站上20日均线的新增买入，不凑数")
    return {"items": items, "reasons": reasons, "audit": audit, "cap": cap, "weight_each": weight}
