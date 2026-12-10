# -*- coding: utf-8 -*-
"""EXPMA(12,50) 回踩。判定与 expma-pullback-screener 保持一致。"""
from __future__ import annotations

DEFAULT_CFG = {
    "ema_short": 12,
    "ema_long": 50,
    "ema2_tol": 0.02,
    "ema1_tol": 0.01,
    "max_pullback": 10,
    "min_rise": 20.0,
    "rise_window": 60,
    "min_limit_ups": 1,
    "min_score": 60.0,
    "lookback": 150,
    "min_bars": 120,
    "cache_hours": 20,
    "max_mktcap": 3000000.0,
    "max_price": 50.0,
}

FIELDS = [
    "代码", "名称", "最新价", "总市值(亿)", "最新涨幅%", "状态", "命中组",
    "回踩日", "回踩方式", "回踩日EMA1", "回踩日EMA2", "回踩偏离%",
    "当前偏离EMA1%", "当前偏离EMA2%", "起涨日", "高点日", "阶段涨幅%",
    "涨停次数", "回调交易日", "EMA1", "EMA2", "回调量比", "评分",
]


def ema(values: list[float], period: int) -> list[float]:
    if not values:
        return []
    k = 2.0 / (period + 1)
    out = [values[0]]
    for value in values[1:]:
        out.append(value * k + out[-1] * (1 - k))
    return out


def limit_threshold(code: str) -> float:
    return 19.8 if code.startswith(("300", "301")) else 9.8


def analyze(stock: dict, bars: list[dict], cfg: dict) -> dict | None:
    n = len(bars)
    if n < cfg["min_bars"]:
        return None

    close = [b["close"] for b in bars]
    high = [b["high"] for b in bars]
    low = [b["low"] for b in bars]
    volume = [b["volume"] for b in bars]
    pct = [b["pct"] for b in bars]
    e1 = ema(close, cfg["ema_short"])
    e2 = ema(close, cfg["ema_long"])

    window_start = max(0, n - cfg["lookback"])
    hi_window = high[window_start:]
    peak = window_start + max(range(len(hi_window)), key=lambda i: hi_window[i])
    pullback_days = (n - 1) - peak
    if pullback_days < 1:
        return None
    pullback_over = pullback_days > cfg["max_pullback"]
    if pullback_over and pullback_days > cfg["max_pullback"] + 2:
        return None

    search_start = max(0, peak - cfg["rise_window"])
    start = min(range(search_start, peak + 1), key=lambda i: low[i])
    if start >= peak or low[start] <= 0:
        return None
    rise_pct = (high[peak] - low[start]) / low[start] * 100
    if rise_pct < cfg["min_rise"]:
        return None

    th = limit_threshold(stock["code"])
    limit_days = [i for i in range(start, peak + 1) if pct[i] >= th]
    if len(limit_days) < cfg["min_limit_ups"]:
        return None

    last_close = close[-1]
    e2_last, e1_last = e2[-1], e1[-1]
    dc2 = last_close - e2_last if e2_last > 0 else float("inf")
    dc1 = last_close - e1_last if e1_last > 0 else float("inf")
    e2_upper = round(e2_last * (1 + cfg["ema2_tol"]), 2) if e2_last > 0 else -1
    e2_positive = e2_last > 0 and round(e2_last, 2) <= last_close <= e2_upper
    held_e2 = all(close[i] >= round(e2[i], 2) for i in range(peak, n))
    held_e1 = all(close[i] >= round(e1[i], 2) for i in range(peak, n))
    hit2 = e2_positive and held_e2
    hit1 = (e1_last > 0 and abs(dc1) <= e1_last * cfg["ema1_tol"] + 0.02
            and held_e1)
    if not (hit1 or hit2):
        return None
    if hit1 and hit2:
        group = "EMA1+EMA2"
    elif hit1:
        group = "EMA1"
    else:
        group = "EMA2"

    is_hit = not pullback_over
    touch = n - 1
    ref_dev = dc1 / e1_last * 100 if (hit1 and not hit2) else dc2 / e2_last * 100

    score = 0.0
    score += min(len(limit_days), 5) * 8
    score += min(rise_pct / 10.0, 12)
    if e1[-1] > e2[-1]:
        score += 8
    if e2[-1] > e2[max(0, n - 6)]:
        score += 6
    if hit1:
        score += 10
    if hit2:
        score += 10
    if pullback_over:
        score -= 12

    up_vol = sum(volume[start:peak + 1]) / max(1, peak - start + 1)
    pb_vol = sum(volume[peak + 1:n]) / max(1, pullback_days)
    vol_shrink = (pb_vol / up_vol) if up_vol > 0 else 1.0
    if vol_shrink < 0.8:
        score += 8
    if score < cfg["min_score"]:
        return None

    return {
        "代码": stock["code"],
        "名称": stock["name"],
        "最新价": round(close[-1], 2),
        "总市值(亿)": (round(stock["mktcap"] / 10000, 1)
                       if stock.get("mktcap") else None),
        "最新涨幅%": round(pct[-1], 2),
        "状态": "命中" if is_hit else "备选(回调超10日)",
        "命中组": group,
        "回踩日": bars[touch]["date"],
        "回踩方式": "收盘价",
        "回踩日EMA1": round(e1[touch], 2),
        "回踩日EMA2": round(e2[touch], 2),
        "回踩偏离%": round(ref_dev, 2),
        "当前偏离EMA1%": round(dc1 / e1_last * 100, 2) if e1_last > 0 else None,
        "当前偏离EMA2%": round(dc2 / e2_last * 100, 2) if e2_last > 0 else None,
        "起涨日": bars[start]["date"],
        "高点日": bars[peak]["date"],
        "阶段涨幅%": round(rise_pct, 2),
        "涨停次数": len(limit_days),
        "回调交易日": pullback_days,
        "EMA1": round(e1[-1], 2),
        "EMA2": round(e2[-1], 2),
        "回调量比": round(vol_shrink, 2),
        "评分": round(score, 1),
        "_peak_price": round(high[peak], 2),
        "_start_price": round(low[start], 2),
    }
