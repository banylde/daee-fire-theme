"""盈盈早报催化增量：本地结构化输入。

空文件或无匹配不算通过。只认 hard_signal=true，且 themes/theme_ids/keywords 至少有一项可映射。
不把盈盈明确不单列的消息写成催化。不编造。
"""
from __future__ import annotations
import json
import os
import common

DEFAULT_PATH = os.path.join(common.ROOT, "data", "catalyst_increments.json")


def load_increments(path=None):
    path = path or DEFAULT_PATH
    if not os.path.isfile(path):
        return {"path": path, "present": False, "increments": [], "note": "缺文件：data/catalyst_increments.json"}
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    rows = list(doc.get("increments") or [])
    return {
        "path": path,
        "present": True,
        "increments": rows,
        "note": doc.get("note") or "",
        "updated_at": doc.get("updated_at"),
    }


def _usable(inc):
    if not inc or not inc.get("hard_signal"):
        return False
    if inc.get("themes") or inc.get("theme_ids") or inc.get("keywords"):
        return True
    return False


def match_theme(theme, increments, asof=None, lookback_days=7):
    """题材是否命中可用催化。返回 {state, text, hits}。

    state: pass / fail（有文件但无匹配）/ missing（无文件）。
    """
    theme = theme or {}
    name = theme.get("name") or ""
    tid = theme.get("id") or ""
    # 关键词只对题材名/id 匹配，不用成员涨停原因（避免「算力」题材因个股理由含「存储」误命中）
    theme_blob = " ".join([name, tid])

    if isinstance(increments, dict) and "increments" in increments:
        loaded = dict(increments)
        loaded.setdefault("present", True)
    elif isinstance(increments, list):
        loaded = {"present": True, "increments": increments}
    else:
        loaded = load_increments()
    if not loaded.get("present"):
        return {
            "state": "missing",
            "text": loaded.get("note") or "缺数据：催化增量文件不存在",
            "hits": [],
        }
    rows = loaded.get("increments") or []
    if asof:
        # 只认 asof 当日及之前 lookback_days 自然日内的增量
        from datetime import date, timedelta
        end = date.fromisoformat(str(asof)[:10])
        start = end - timedelta(days=int(lookback_days))
        rows = [r for r in rows if r.get("date") and start.isoformat() <= str(r["date"])[:10] <= end.isoformat()]

    usable = [r for r in rows if _usable(r)]
    if not usable:
        return {
            "state": "fail",
            "text": "催化增量文件有内容，但窗口内没有可映射到题材的硬信号（空 themes/keywords 不计入）",
            "hits": [],
        }

    hits = []
    for r in usable:
        matched = False
        why = []
        for x in r.get("theme_ids") or []:
            if x and (x == tid or x in tid):
                matched = True
                why.append("theme_id=%s" % x)
        for x in r.get("themes") or []:
            if x and (x == name or x in name or name in x):
                matched = True
                why.append("theme=%s" % x)
        for kw in r.get("keywords") or []:
            if kw and kw in theme_blob:
                matched = True
                why.append("keyword=%s" % kw)
        if matched:
            hits.append({
                "date": r.get("date"),
                "source": r.get("source"),
                "kind": r.get("kind"),
                "text": r.get("text"),
                "why": why,
            })
    if hits:
        # 政策类优先展示
        hits.sort(key=lambda h: (0 if h.get("kind") == "policy" else 1, h.get("date") or ""))
        top = hits[0]
        return {
            "state": "pass",
            "text": "%s（%s %s）" % (top.get("text"), top.get("source") or "盈盈", top.get("date") or ""),
            "hits": hits,
        }
    return {
        "state": "fail",
        "text": "窗口内硬信号未映射到本题材（%s）" % (name or tid or "未命名"),
        "hits": [],
    }


def apply_catalyst_gate(themes, asof=None, path=None):
    """改写题材催化门槛：用盈盈增量替代空 manual_catalyst 的永久否决。

    字辈 denied 仍失败。旧 manual_catalyst 若已人工填写则保留 pass。
    """
    loaded = load_increments(path)
    out = []
    for t in themes or []:
        theme = dict(t)
        if theme.get("denied"):
            theme["catalyst"] = {"state": "fail", "text": "字面连名，不算事件催化", "hits": []}
            out.append(theme)
            continue
        # 已有人工确认文本且 state=pass 时保留
        old = theme.get("catalyst") or {}
        if old.get("state") == "pass" and old.get("text") and old.get("text") != "待人工确认":
            theme["catalyst"] = dict(old)
            theme["catalyst"]["source"] = theme["catalyst"].get("source") or "manual_catalyst"
            out.append(theme)
            continue
        matched = match_theme(theme, loaded, asof=asof)
        theme["catalyst"] = matched
        out.append(theme)
    return out, loaded
