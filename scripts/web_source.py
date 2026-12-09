# -*- coding: utf-8 -*-
"""网页行情备用源：新浪 / 东财列表，东财 / 腾讯前复权日 K。易被风控，只作最后手段。"""
from __future__ import annotations

import json
import os
import time
import urllib.request
from datetime import datetime, timedelta

import rate_limit

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/122.0 Safari/537.36",
    "Referer": "https://quote.eastmoney.com/",
}


def cache_path(name: str) -> str:
    cache_dir = os.path.join(BASE_DIR, "output", ".cache")
    os.makedirs(cache_dir, exist_ok=True)
    return os.path.join(cache_dir, name)


def http_get(url: str, headers: dict | None = None, timeout: int = 20,
             retries: int = 3) -> str:
    last = None
    for attempt in range(retries + 1):
        rate_limit.throttle()
        try:
            req = urllib.request.Request(url, headers={**UA, **(headers or {})})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", "ignore")
        except Exception as exc:  # noqa: BLE001
            last = exc
            if attempt < retries:
                time.sleep(1.5 * (2 ** attempt))
    raise last  # type: ignore[misc]


def _fetch_list_eastmoney() -> list[dict]:
    scopes = "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23,m:0+t:81+s:2048"
    stocks: list[dict] = []
    page = 1
    total = 0
    while True:
        url = (
            "https://push2.eastmoney.com/api/qt/clist/get"
            f"?pn={page}&pz=100&po=1&np=1&fltt=2&invt=2&fid=f12&fs={scopes}"
            "&fields=f2,f3,f12,f13,f14,f20,f21"
        )
        payload = json.loads(http_get(url, retries=3)).get("data") or {}
        diff = payload.get("diff") or []
        if not diff:
            break
        total = int(payload.get("total", 0))
        for row in diff:
            stocks.append({
                "code": str(row.get("f12", "")),
                "market": int(row.get("f13", 0)),
                "name": str(row.get("f14", "")).strip(),
                "price": row.get("f2"),
                "change": row.get("f3"),
                "mktcap": row.get("f20"),
            })
        if len(stocks) >= total:
            break
        page += 1
        if page > 80:
            break
    return stocks


def _fetch_list_sina() -> list[dict]:
    stocks: list[dict] = []
    for page in range(1, 70):
        url = ("https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
               f"Market_Center.getHQNodeData?page={page}&num=80&sort=symbol&asc=1&node=hs_a")
        rows = None
        for attempt in range(4):
            try:
                rate_limit.throttle()
                req = urllib.request.Request(
                    url, headers={**UA, "Referer": "https://finance.sina.com.cn/"})
                text = urllib.request.urlopen(req, timeout=25).read().decode("gbk", "ignore")
                rows = json.loads(text)
                break
            except Exception:  # noqa: BLE001
                time.sleep(0.5 * (attempt + 1))
        if not rows:
            continue
        for row in rows:
            symbol = str(row.get("symbol", ""))
            code = str(row.get("code", ""))
            market = 1 if symbol.startswith("sh") else 0
            stocks.append({
                "code": code, "market": market,
                "name": str(row.get("name", "")).strip(),
                "price": row.get("trade"), "change": row.get("changepercent"),
                "mktcap": None,
            })
        if len(rows) < 80:
            break
    return stocks


def fetch_stock_list() -> list[dict]:
    cache = cache_path("stock_list.json")
    if os.path.exists(cache):
        try:
            age = datetime.now() - datetime.fromtimestamp(os.path.getmtime(cache))
            if age < timedelta(hours=12):
                with open(cache, "r", encoding="utf-8") as fh:
                    cached = json.load(fh)
                if len(cached) > 3000:
                    return cached
        except Exception:  # noqa: BLE001
            pass

    stocks: list[dict] = []
    try:
        stocks = _fetch_list_sina()
    except Exception as exc:  # noqa: BLE001
        print(f"      新浪列表不可用({type(exc).__name__})，切换东财备份源 ...", flush=True)
    if len(stocks) < 3000:
        try:
            stocks = _fetch_list_eastmoney()
        except Exception as exc:  # noqa: BLE001
            print(f"      东财列表亦不可用({type(exc).__name__})", flush=True)
    if stocks:
        try:
            with open(cache, "w", encoding="utf-8") as fh:
                json.dump(stocks, fh, ensure_ascii=False)
        except OSError:
            pass
    return stocks


def excluded(code: str, name: str) -> bool:
    upper = name.upper().replace(" ", "")
    if "ST" in upper or "退" in name or "PT" in upper:
        return True
    if code.startswith(("688", "689")):
        return True
    if code.startswith(("43", "83", "87", "92")) or code.startswith("8"):
        return True
    if not (code.startswith(("0", "3", "6"))):
        return True
    return False


def parse_kline_lines(lines: list[str]) -> list[dict]:
    bars = []
    for line in lines:
        p = line.split(",")
        if len(p) < 11:
            continue

        def num(x):
            try:
                return float(x)
            except (ValueError, TypeError):
                return 0.0

        bars.append({
            "date": p[0], "open": num(p[1]), "close": num(p[2]),
            "high": num(p[3]), "low": num(p[4]), "volume": num(p[5]),
            "amount": num(p[6]), "pct": num(p[8]), "turn": num(p[10]),
        })
    return bars


def fetch_kline(market: int, code: str, limit: int, cache_hours: float) -> list[dict] | None:
    cache_file = cache_path(f"{code}.json")
    if os.path.exists(cache_file):
        try:
            age = datetime.now() - datetime.fromtimestamp(os.path.getmtime(cache_file))
            if age < timedelta(hours=cache_hours):
                with open(cache_file, "r", encoding="utf-8") as fh:
                    return parse_kline_lines(json.load(fh))
        except Exception:  # noqa: BLE001
            pass

    lines: list[str] = []
    secid = f"{market}.{code}"
    try:
        url = (
            "https://63.push2his.eastmoney.com/api/qt/stock/kline/get"
            f"?secid={secid}&fields1=f1,f2,f3,f4,f5,f6"
            "&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61"
            f"&klt=101&fqt=1&beg=0&end=20500101&lmt={limit}"
        )
        data = json.loads(http_get(url)).get("data") or {}
        lines = data.get("klines") or []
    except Exception:  # noqa: BLE001
        lines = []

    if not lines:
        try:
            prefix = "sh" if market == 1 else "sz"
            url = (f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
                   f"?param={prefix}{code},day,,,{limit},qfq")
            node = json.loads(http_get(url)).get("data", {}).get(prefix + code, {})
            rows = node.get("qfqday") or node.get("day") or []
            prev = None
            for row in rows:
                if len(row) < 6:
                    continue
                close = float(row[2])
                pct = 0.0 if prev in (None, 0) else (close / prev - 1) * 100
                prev = close
                lines.append(f"{row[0]},{row[1]},{row[2]},{row[3]},{row[4]},"
                             f"{row[5]},0,0,{pct:.2f},0,0")
        except Exception:  # noqa: BLE001
            return None

    if not lines:
        return None
    try:
        with open(cache_file, "w", encoding="utf-8") as fh:
            json.dump(lines, fh, ensure_ascii=False)
    except OSError:
        pass
    return parse_kline_lines(lines)
