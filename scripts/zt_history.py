"""近窗口每日涨停 / 炸板历史。收盘封涨停与盘中触板分开记账，不用涨幅≥9.9 通杀全部板块。"""
from __future__ import annotations
import json
import os
import sys
import time

import common

EM = "https://push2ex.eastmoney.com/%s?ut=%s&dpt=wz.ztzt&Pageindex=%d&pagesize=%d&sort=%s&date=%s"
UT = "7eea3edcaed734bea9cbfc24409ed989"
THS_LIMIT = "https://data.10jqka.com.cn/dataapi/limit_up/limit_up_pool?page=%d&limit=200&date=%s&field=199112,10,9001,9002,330323,330325&order_field=330324&order_type=0"
THS_OPEN = "https://data.10jqka.com.cn/dataapi/limit_up/open_limit_pool?page=%d&limit=200&date=%s"
THS_HEADERS = {"Referer": "https://data.10jqka.com.cn/"}
RAW_DIR = os.path.join(common.ROOT, "data", "history", "raw")


def ymd(iso):
    return str(iso).replace("-", "")[:8]


def iso_from_ymd(s):
    s = str(s).replace("-", "")
    return "%s-%s-%s" % (s[0:4], s[4:6], s[6:8])


def limit_pct(code, name):
    n = (name or "").upper()
    if "ST" in n or "退" in (name or ""):
        return 0.05
    code = str(code or "")
    if code.startswith(("300", "301", "688", "689")):
        return 0.20
    if code.startswith(("83", "87", "43", "82", "88", "92")):
        return 0.30
    return 0.10


def is_st(name):
    n = (name or "")
    return "ST" in n.upper() or "退" in n


def _raw_path(kind, day):
    return os.path.join(RAW_DIR, kind, "%s.json" % day)


def save_raw(kind, day, obj):
    path = _raw_path(kind, day)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(tmp, path)
    return path


def load_raw(kind, day):
    path = _raw_path(kind, day)
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def fetch_em_pool(path, day, sort="fbt:asc", pagesize=200):
    """东方财富涨停/炸板/跌停池。优先大页一次取全；不足则再试一次。"""
    date = ymd(day)
    last_err = None
    for attempt in (1, 2):
        rows, seen, tc = [], set(), None
        raw = None
        try:
            raw = common.get(EM % (path, UT, 0, pagesize, sort, date))
            j = json.loads(raw)
        except Exception as e:
            last_err = e
            time.sleep(0.6)
            continue
        data = j.get("data") or {}
        tc = data.get("tc")
        chunk = data.get("pool") or []
        for x in chunk:
            if x.get("c") in seen:
                continue
            seen.add(x.get("c"))
            rows.append(x)
        incomplete = (tc is not None and len(rows) < int(tc))
        result = {
            "source": "eastmoney",
            "path": path,
            "date": iso_from_ymd(date),
            "tc": tc,
            "got": len(rows),
            "incomplete": bool(incomplete),
            "attempt": attempt,
            "pool": rows,
        }
        if not incomplete:
            return result
        last_err = RuntimeError("eastmoney %s %s 未取全 %d/%s" % (path, date, len(rows), tc))
        time.sleep(0.6)
    if last_err and not rows:
        raise last_err
    return result


def _ths_pages(url_tpl, day, label):
    date = ymd(day)
    last_err = None
    for attempt in (1, 2):
        rows, seen, total = [], set(), None
        try:
            for page in range(1, 8):
                raw = common.get(url_tpl % (page, date), THS_HEADERS)
                j = json.loads(raw)
                if j.get("status_code") not in (0, "0", None) and not (j.get("data") or {}).get("info"):
                    raise RuntimeError("%s status=%s" % (label, j.get("status_code")))
                data = j.get("data") or {}
                page_info = data.get("page") or {}
                total = page_info.get("total", total)
                info = data.get("info") or []
                fresh = 0
                for x in info:
                    code = x.get("code")
                    if not code or code in seen:
                        continue
                    seen.add(code)
                    rows.append(x)
                    fresh += 1
                if not info or fresh == 0:
                    break
                if total is not None and len(rows) >= int(total):
                    break
            incomplete = total is not None and len(rows) < int(total)
            result = {
                "source": "ths",
                "label": label,
                "date": iso_from_ymd(date),
                "total": total,
                "got": len(rows),
                "incomplete": bool(incomplete),
                "attempt": attempt,
                "info": rows,
            }
            if not incomplete:
                return result
            last_err = RuntimeError("同花顺 %s %s 未取全 %d/%s" % (label, date, len(rows), total))
        except Exception as e:
            last_err = e
        time.sleep(0.6)
    if last_err and not rows:
        raise last_err
    return result


def fetch_ths_limit_up(day):
    return _ths_pages(THS_LIMIT, day, "limit_up_pool")


def fetch_ths_open_limit(day):
    return _ths_pages(THS_OPEN, day, "open_limit_pool")


def normalize_close_limit(ths_row=None, em_row=None, day=None):
    """收盘封涨停记录。成员来自涨停池，不以涨幅阈值替代制度口径。"""
    ths_row = ths_row or {}
    em_row = em_row or {}
    code = ths_row.get("code") or em_row.get("c")
    name = ths_row.get("name") or em_row.get("n") or ""
    lbc = em_row.get("lbc")
    if lbc is None and ths_row.get("high_days_value") not in (None, "", 0, "0"):
        lbc = ths_row.get("high_days_value")
    try:
        lbc = int(lbc) if lbc is not None else None
    except (TypeError, ValueError):
        lbc = None
    close = None
    if em_row.get("p") is not None:
        close = round(float(em_row["p"]) / 1000.0, 4)
    elif ths_row.get("latest") is not None:
        try:
            close = float(ths_row["latest"])
        except (TypeError, ValueError):
            close = None
    float_yi = None
    if em_row.get("ltsz"):
        float_yi = round(float(em_row["ltsz"]) / 1e8, 2)
    return {
        "code": str(code),
        "name": name,
        "date": day,
        "kind": "close_limit",
        "sources": [s for s in ("ths" if ths_row else None, "eastmoney" if em_row else None) if s],
        "reason": ths_row.get("reason_type") or "",
        "limit_type": ths_row.get("limit_up_type") or "",
        "open_num": ths_row.get("open_num"),
        "is_again_limit": ths_row.get("is_again_limit"),
        "change_rate": ths_row.get("change_rate"),
        "first_limit_up_time": ths_row.get("first_limit_up_time"),
        "lbc": lbc,
        "fbt": em_row.get("fbt"),
        "zbc": em_row.get("zbc"),
        "hybk": em_row.get("hybk") or "",
        "close": close,
        "float_yi": float_yi,
        "hs": em_row.get("hs"),
        "limit_pct": limit_pct(code, name),
        "st": is_st(name),
        "intraday_opened": bool(ths_row.get("open_num")),
    }


def normalize_touch(ths_row=None, em_row=None, day=None):
    ths_row = ths_row or {}
    em_row = em_row or {}
    code = ths_row.get("code") or em_row.get("c")
    name = ths_row.get("name") or em_row.get("n") or ""
    return {
        "code": str(code),
        "name": name,
        "date": day,
        "kind": "intraday_touch_not_close",
        "sources": [s for s in ("ths" if ths_row else None, "eastmoney" if em_row else None) if s],
        "change_tag": ths_row.get("change_tag") or "",
        "zdp": em_row.get("zdp"),
        "fbt": em_row.get("fbt"),
        "zbc": em_row.get("zbc"),
        "hybk": em_row.get("hybk") or "",
        "limit_pct": limit_pct(code, name),
        "st": is_st(name),
    }


def merge_day(day, ths_up=None, em_zt=None, ths_open=None, em_zb=None):
    """合并一日四池。涨停池=收盘封涨停；仅在炸板池=盘中触板未收盘封住。"""
    ths_up_map = {x.get("code"): x for x in (ths_up or {}).get("info") or []}
    em_zt_map = {x.get("c"): x for x in (em_zt or {}).get("pool") or []}
    ths_open_map = {x.get("code"): x for x in (ths_open or {}).get("info") or []}
    em_zb_map = {x.get("c"): x for x in (em_zb or {}).get("pool") or []}
    close_codes = set(ths_up_map) | set(em_zt_map)
    touch_codes = (set(ths_open_map) | set(em_zb_map)) - close_codes
    close_rows = [
        normalize_close_limit(ths_up_map.get(c), em_zt_map.get(c), day)
        for c in sorted(close_codes)
    ]
    touch_rows = [
        normalize_touch(ths_open_map.get(c), em_zb_map.get(c), day)
        for c in sorted(touch_codes)
    ]
    coverage = {
        "date": day,
        "ths_limit_up": _cov_part(ths_up, "total"),
        "em_zt": _cov_part(em_zt, "tc"),
        "ths_open_limit": _cov_part(ths_open, "total"),
        "em_zb": _cov_part(em_zb, "tc"),
        "close_limit_n": len(close_rows),
        "touch_only_n": len(touch_rows),
        "close_only_ths": sorted(set(ths_up_map) - set(em_zt_map)),
        "close_only_em": sorted(set(em_zt_map) - set(ths_up_map)),
        "note": "收盘封涨停以涨停池成员为准；仅炸板池成员记为盘中触板未封死，不计入观察池的涨停次数。",
    }
    return {"date": day, "close_limit": close_rows, "touch_only": touch_rows, "coverage": coverage}


def _cov_part(obj, total_key):
    if obj is None:
        return {"ok": False, "reason": "未取到"}
    if obj.get("error"):
        return {"ok": False, "reason": str(obj.get("error")), "incomplete": obj.get("incomplete")}
    return {
        "ok": True,
        "got": obj.get("got"),
        "total": obj.get(total_key),
        "incomplete": bool(obj.get("incomplete")),
    }


def index_dates(end="20500101", lmt=120):
    url = (
        "https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=1.000001"
        "&fields1=f1,f2,f3&fields2=f51,f53&klt=101&fqt=0&end=%s&lmt=%d"
        "&ut=fa5fd1943c7b386f172d6893dbfba10b"
    ) % (ymd(end) if str(end) != "20500101" else "20500101", int(lmt))
    j = json.loads(common.get(url))
    return [x.split(",")[0] for x in (j.get("data") or {}).get("klines") or []]
