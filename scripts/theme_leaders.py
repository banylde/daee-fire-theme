"""题材内龙一/龙二：只按同题材当日涨停结构排序，不用全市场涨幅前二。"""
from __future__ import annotations


def _is_avoid(member):
    """沿用火部既有回避：一字板、尾盘、ST/退市。不是新造的主观阈值。"""
    name = (member.get("name") or "")
    limit_type = member.get("limit_type") or ""
    if limit_type == "一字板" or (member.get("role") or "").startswith("回避·一字"):
        return True, "一字板回避"
    if member.get("tail") or (member.get("role") or "").startswith("回避·尾盘"):
        return True, "尾盘回避"
    if "ST" in name.upper() or "退" in name or (member.get("role") or "").startswith("回避·ST"):
        return True, "ST或退市回避"
    return False, ""


def _first_time_key(member):
    fbt = member.get("fbt")
    if fbt is None or fbt == "":
        return "99:99:99"
    return str(fbt)


def rank_theme_members(members, lbc_min_leader=2):
    """同一题材内可审计排序：连板数降序，首次封板时间升序。

    龙一：回避后排序第一，且连板数 >= 既有龙头门槛（默认 2，来自 config.lbc_min / 现有「龙头」定义）。
    龙二：同一排序的第二名；不另造连板门槛。
    """
    eligible = []
    avoided = []
    for m in members or []:
        avoid, why = _is_avoid(m)
        rec = dict(m)
        if avoid:
            rec["skip_reason"] = why
            avoided.append(rec)
        else:
            eligible.append(rec)
    eligible.sort(key=lambda x: (-int(x.get("lbc") or 0), _first_time_key(x), str(x.get("code") or "")))
    leaders = []
    if not eligible:
        return {
            "leaders": [],
            "rank": {},
            "avoided": avoided,
            "sort": "lbc_desc, first_limit_time_asc",
            "note": "回避后无线内候选",
        }
    first = eligible[0]
    if int(first.get("lbc") or 0) < lbc_min_leader:
        note = "连板最高仅 %s，未达到既有龙头门槛 %s 板，不认定龙一龙二" % (first.get("lbc"), lbc_min_leader)
        rank = {}
        for i, m in enumerate(eligible, 1):
            rank[str(m.get("code"))] = {
                "theme_rank": i, "role": "未达龙头门槛", "lbc": m.get("lbc"),
                "fbt": m.get("fbt"), "reason": note,
            }
        return {
            "leaders": [],
            "rank": rank,
            "avoided": avoided,
            "sort": "lbc_desc, first_limit_time_asc",
            "note": note,
        }
    first = dict(first)
    first["leader_rank"] = 1
    first["leader_role"] = "龙一"
    first["leader_reason"] = "题材内按连板数、首次封板时间排序第1，连板%s" % first.get("lbc")
    leaders.append(first)
    if len(eligible) >= 2:
        second = dict(eligible[1])
        second["leader_rank"] = 2
        second["leader_role"] = "龙二"
        second["leader_reason"] = "题材内按连板数、首次封板时间排序第2，连板%s" % second.get("lbc")
        leaders.append(second)
    rank = {}
    for i, m in enumerate(eligible, 1):
        if i == 1:
            role, reason = "龙一", leaders[0]["leader_reason"]
        elif i == 2:
            role, reason = "龙二", leaders[1]["leader_reason"]
        else:
            role, reason = "非龙一龙二", "题材内排序第%s，不是前二" % i
        rank[str(m.get("code"))] = {
            "theme_rank": i, "role": role, "lbc": m.get("lbc"),
            "fbt": m.get("fbt"), "reason": reason,
        }
    for m in avoided:
        rank[str(m.get("code"))] = {
            "theme_rank": None, "role": "回避", "lbc": m.get("lbc"),
            "fbt": m.get("fbt"), "reason": m.get("skip_reason"),
        }
    return {
        "leaders": leaders,
        "rank": rank,
        "avoided": avoided,
        "sort": "lbc_desc, first_limit_time_asc",
        "note": "",
    }


def theme_is_official_hot(theme):
    """热点暂复用既有「四条全过」的可做题材，不自造家数或涨幅门槛。"""
    if not theme:
        return False, "缺题材"
    if theme.get("qualified") is True:
        return True, "既有催化/梯队/容量/天数四条全过"
    parts = []
    for key, label in (("catalyst", "催化"), ("echelon", "梯队"), ("capacity", "容量"), ("day", "天数")):
        st = (theme.get(key) or {}).get("state")
        if st != "pass":
            parts.append("%s=%s" % (label, st or "缺"))
    return False, "题材未通过既有四条（%s），不以涨停家数或全市场涨幅临时定义热点" % "、".join(parts)
