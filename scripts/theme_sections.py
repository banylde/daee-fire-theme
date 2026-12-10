"""语嫣当日细分题材节：可选本地文件，打破预设词典锁定。"""
from __future__ import annotations
import json
import os
import common

DIR = os.path.join(common.ROOT, "data", "theme_sections")


def load_day(asof):
    path = os.path.join(DIR, "%s.json" % str(asof)[:10])
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def merge_theme_rules(cfg, asof):
    """把语嫣当日题材 keywords 并入 config.themes，供 classify 使用。不删原词典。"""
    cfg = dict(cfg or {})
    themes = [dict(t) for t in (cfg.get("themes") or [])]
    by_id = {t.get("id"): t for t in themes if t.get("id")}
    day = load_day(asof)
    if not day:
        return cfg, {"present": False, "path": None, "added": []}
    added = []
    for t in day.get("themes") or []:
        tid = t.get("id")
        if not tid:
            continue
        if tid in by_id:
            # 合并 keywords
            old = by_id[tid]
            kws = list(old.get("keywords") or [])
            for kw in t.get("keywords") or []:
                if kw and kw not in kws:
                    kws.append(kw)
            old["keywords"] = kws
            if t.get("name"):
                old["name"] = t["name"]
        else:
            row = {
                "id": tid,
                "name": t.get("name") or tid,
                "board": t.get("board") or "",
                "keywords": list(t.get("keywords") or []),
            }
            themes.append(row)
            by_id[tid] = row
            added.append(tid)
    cfg["themes"] = themes
    return cfg, {
        "present": True,
        "path": os.path.join(DIR, "%s.json" % str(asof)[:10]),
        "source": day.get("source"),
        "added": added,
        "theme_ids": [t.get("id") for t in day.get("themes") or []],
    }


def overlay_section_members(themes, stocks, asof):
    """若语嫣节给出成员名单，把未归类但在名单内的涨停股并入对应题材。"""
    day = load_day(asof)
    if not day:
        return themes
    by_code = {str(s.get("code")): s for s in stocks or []}
    theme_by_id = {t.get("id"): t for t in themes or []}
    for sec in day.get("themes") or []:
        tid = sec.get("id")
        if not tid:
            continue
        t = theme_by_id.get(tid)
        if t is None:
            t = {
                "id": tid,
                "name": sec.get("name") or tid,
                "n": 0,
                "height": None,
                "has_lbc2": False,
                "denied": False,
                "qualified": False,
                "catalyst": {"state": "manual", "text": "待人工确认"},
                "echelon": {"state": "missing", "text": "缺数据"},
                "capacity": {"state": "missing", "text": "缺数据"},
                "day": {"state": "missing", "text": "缺数据"},
                "members": [],
            }
            themes.append(t)
            theme_by_id[tid] = t
        have = {str(m.get("code")) for m in t.get("members") or []}
        for m in sec.get("members") or []:
            code = str(m.get("code") or "")
            if not code or code in have:
                continue
            src = by_code.get(code)
            if not src:
                continue
            # 仅并入当日涨停池内的股票
            row = {
                "code": code,
                "name": src.get("name") or m.get("name"),
                "lbc": src.get("lbc"),
                "reason": src.get("reason") or "",
                "limit_type": src.get("limit_type") or "",
                "hs": src.get("hs"),
                "float_yi": src.get("float_yi"),
                "tail": src.get("tail"),
                "fbt": src.get("fbt_text") or src.get("fbt"),
                "hy": src.get("hybk"),
                "close": src.get("close"),
            }
            t.setdefault("members", []).append(row)
            have.add(code)
        # 重算 n/height
        mem = t.get("members") or []
        t["n"] = len(mem)
        lbcs = [int(x.get("lbc") or 0) for x in mem if x.get("lbc") is not None]
        t["height"] = max(lbcs) if lbcs else None
        t["has_lbc2"] = any(x >= 2 for x in lbcs)
    themes.sort(key=lambda r: (-(r.get("n") or 0), -(r.get("height") if isinstance(r.get("height"), int) else -1), r.get("name") or ""))
    return themes
