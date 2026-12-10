"""近两个自然月收盘涨停观察池。

入池条件：窗口内至少 1 次收盘封涨停。当日未涨停仍保留。
仅盘中触板未封死不入本池。历史涨停不等于当前龙一龙二；当前排名证据不足则标待核实、不买入。
"""
from __future__ import annotations
import ma20 as ma20mod
import theme_leaders


def _limit_rule(code, name, limit_pct=None):
    n = (name or "").upper()
    if "ST" in n or "退" in (name or ""):
        return {"label": "ST/退市整理 5%", "pct": 0.05, "st": True}
    code = str(code or "")
    if code.startswith(("300", "301")):
        return {"label": "创业板 20%", "pct": 0.20, "st": False}
    if code.startswith(("688", "689")):
        return {"label": "科创板 20%", "pct": 0.20, "st": False}
    if code.startswith(("83", "87", "43", "82", "88", "92")):
        return {"label": "北交所 30%", "pct": 0.30, "st": False}
    return {"label": "主板 10%", "pct": 0.10 if limit_pct is None else limit_pct, "st": False}


def _theme_evidence(events):
    """按日期保留涨停原因与归类题材，供后续盯龙头，不自动当成当前龙头。"""
    out = []
    for ev in events:
        out.append({
            "date": ev.get("date"),
            "reason": ev.get("reason") or "",
            "theme_id": ev.get("theme_id"),
            "theme": ev.get("theme"),
            "denied": ev.get("theme_denied"),
            "lbc": ev.get("lbc"),
            "is_again_limit": ev.get("is_again_limit"),
            "limit_type": ev.get("limit_type") or "",
        })
    return out


def current_leader_status(code, today_themes, lbc_min_leader=2):
    """只根据当日题材结构判断当前是否龙一/龙二。历史身份不够。"""
    code = str(code)
    hits = []
    for t in today_themes or []:
        members = t.get("members") or []
        if not any(str(m.get("code")) == code for m in members):
            continue
        have_lbc = any(m.get("lbc") is not None for m in members)
        if not have_lbc:
            hits.append({
                "theme_id": t.get("id"), "theme": t.get("name"),
                "qualified_theme": bool(t.get("qualified")),
                "role": None, "why": "当日题材缺少连板数，排名证据不足，待核实，不能买入",
                "rank_ok": False,
            })
            continue
        ranked = theme_leaders.rank_theme_members(members, lbc_min_leader=lbc_min_leader)
        info = (ranked.get("rank") or {}).get(code) or {}
        role = info.get("role") or "待核实"
        rank_ok = role in ("龙一", "龙二", "非龙一龙二", "未达龙头门槛", "回避")
        hits.append({
            "theme_id": t.get("id"),
            "theme": t.get("name"),
            "qualified_theme": bool(t.get("qualified")),
            "role": role,
            "why": info.get("reason") or ranked.get("note") or "",
            "rank_ok": rank_ok,
        })
    if not hits:
        return {
            "in_today_theme": False,
            "role": None,
            "pending": True,
            "text": "不在当日已归类题材成员中，历史涨停不自动等于当前龙一龙二，待核实，不能买入",
        }
    if any(h.get("rank_ok") is False for h in hits):
        return {
            "in_today_theme": True,
            "role": None,
            "hits": hits,
            "pending": True,
            "text": "；".join(h.get("why") or "排名证据不足" for h in hits),
        }
    buyable_roles = [h for h in hits if h["role"] in ("龙一", "龙二")]
    if buyable_roles:
        return {
            "in_today_theme": True,
            "role": buyable_roles[0]["role"],
            "hits": hits,
            "pending": False,
            "text": "；".join("%s 为%s（题材合格=%s）" % (h["theme"], h["role"], h["qualified_theme"]) for h in buyable_roles),
        }
    role = hits[0]["role"]
    text = "当日题材内不是龙一或龙二，不能买入"
    if role == "回避":
        text = hits[0].get("why") or "回避，不能买入"
    elif role == "未达龙头门槛":
        text = hits[0].get("why") or "未达龙头门槛，不能买入"
    return {
        "in_today_theme": True,
        "role": role,
        "hits": hits,
        "pending": False,
        "text": text,
    }


def evaluate_watch_item(item, today_themes, bars, asof, last_session, calendar=None, lbc_min_leader=2):
    excludes = list(item.get("base_excludes") or [])
    rule = item.get("limit_rule") or _limit_rule(item.get("code"), item.get("name"))
    if rule.get("st"):
        excludes.append("ST/退市回避，不放宽")
    ma = ma20mod.ma20_check(bars or [], asof, calendar=calendar)
    if ma.get("last_bar") and last_session and ma["last_bar"] < last_session:
        # ma20_check already rejects stale if last != asof when no calendar; keep explicit
        if not any("不新鲜" in x or "不是最近" in x or "无收盘" in (ma.get("reason") or "") for x in excludes):
            pass
    leader = current_leader_status(item.get("code"), today_themes, lbc_min_leader=lbc_min_leader)
    if leader.get("pending") or not leader.get("in_today_theme") or leader.get("role") not in ("龙一", "龙二"):
        excludes.append(leader.get("text"))
    elif leader.get("role") in ("龙一", "龙二"):
        if not any(h.get("qualified_theme") for h in leader.get("hits") or []):
            excludes.append("虽为当日龙一/龙二，但题材未达到四条全过，热点条件不满足，不能买入")
    if not ma.get("pass"):
        excludes.append(ma.get("reason") or "均线检查未通过")
    buy_ok = (
        leader.get("role") in ("龙一", "龙二")
        and any(h.get("qualified_theme") for h in leader.get("hits") or [])
        and ma.get("pass")
        and not rule.get("st")
        and not leader.get("pending")
    )
    # 买入必要而非充分：即使 buy_ok，仍受情绪/容量/一只一题材等既有规则约束，本函数不单独放行正式名单
    return {
        **item,
        "latest_quote_date": ma.get("last_bar"),
        "close": ma.get("close"),
        "ma20": ma.get("ma20"),
        "ma20_pass": bool(ma.get("pass")),
        "ma20_reason": ma.get("reason"),
        "leader": leader,
        "excludes": excludes,
        "necessary_ok": bool(buy_ok),
        "today_close_limit": bool(item.get("today_close_limit")),
    }


def build_watch_pool(daily, window, sessions, cfg, classify_fn, today_themes=None,
                     bars_by_code=None, asof=None, last_session=None, calendar=None,
                     lbc_min_leader=2):
    asof = asof or window["end"]
    last_session = last_session or asof
    close_map = {}
    touch_map = {}
    for day in sessions:
        payload = (daily or {}).get(day) or {}
        for row in payload.get("close_limit") or []:
            code = str(row.get("code") or "")
            if not code:
                continue
            rec = close_map.setdefault(code, {
                "code": code,
                "name": row.get("name") or "",
                "events": [],
            })
            if row.get("name"):
                rec["name"] = row["name"]
            ev = dict(row)
            if classify_fn and ev.get("reason"):
                tid, tname, denied = classify_fn(ev.get("reason"), cfg)
                ev["theme_id"], ev["theme"], ev["theme_denied"] = tid, tname, denied
            else:
                ev["theme_id"] = ev["theme"] = ev["theme_denied"] = None
            rec["events"].append(ev)
        for row in payload.get("touch_only") or []:
            code = str(row.get("code") or "")
            if not code:
                continue
            rec = touch_map.setdefault(code, {"code": code, "name": row.get("name") or "", "dates": []})
            rec["name"] = row.get("name") or rec["name"]
            rec["dates"].append(day)

    items = []
    for code, rec in sorted(close_map.items()):
        events = sorted(rec["events"], key=lambda x: x.get("date") or "")
        dates = [e["date"] for e in events]
        rule = _limit_rule(code, rec["name"])
        item = {
            "code": code,
            "name": rec["name"],
            "close_limit_dates": dates,
            "close_limit_count": len(dates),
            "last_close_limit": dates[-1] if dates else None,
            "today_close_limit": asof in dates,
            "touch_only_dates": [d for d in (touch_map.get(code) or {}).get("dates") or [] if d not in dates],
            "theme_evidence": _theme_evidence(events),
            "limit_rule": rule,
            "base_excludes": [],
        }
        if rule.get("st"):
            item["base_excludes"].append("ST/退市回避，不放宽")
        items.append(evaluate_watch_item(
            item, today_themes, (bars_by_code or {}).get(code) or [],
            asof, last_session, calendar=calendar, lbc_min_leader=lbc_min_leader,
        ))

    touch_only = []
    for code, rec in sorted(touch_map.items()):
        if code in close_map:
            continue
        touch_only.append({
            "code": code,
            "name": rec["name"],
            "touch_only_dates": rec["dates"],
            "note": "窗口内仅有盘中触板、无收盘封涨停，不计入观察池涨停次数，也不能因此买入",
        })

    necessary = [x for x in items if x.get("necessary_ok")]
    return {
        "window": window,
        "sessions": sessions,
        "session_count": len(sessions),
        "asof": asof,
        "count": len(items),
        "today_still_limit": sum(1 for x in items if x.get("today_close_limit")),
        "historical_only": sum(1 for x in items if not x.get("today_close_limit")),
        "necessary_ok_count": len(necessary),
        "necessary_ok": [{"code": x["code"], "name": x["name"], "leader": x["leader"], "ma20": x["ma20"], "close": x["close"]} for x in necessary],
        "touch_only_not_in_pool": touch_only,
        "items": items,
        "notes": [
            "观察池含窗口内任意一次收盘封涨停的股票，含今日未涨停者。",
            "仅盘中触板不入观察池。",
            "历史涨停或连板身份不等于当前龙一龙二。",
            "necessary_ok 只表示通过既有必要买入条件（热点题材龙一/龙二且 close>MA20 等），不是自动买入或正式名单。",
        ],
    }
