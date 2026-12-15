# -*- coding: utf-8 -*-
"""520 战法：大阴下跌后，5 日线走平拐头、即将上穿 20 日线。"""
from __future__ import annotations

DEFAULT_CFG = {
    "big_body": -3.0,
    "decline_window": 20,
    "decline_pct": 8.0,
    "small_min": 3,
    "small_amp": 3.0,
    "small_chg": 2.0,
    "ma5_flat": 0.5,
    "ma20_max": 0.3,
    "gap_max": 2.0,
    "gap_entry_max": 4.0,
    "vol_shrink": 0.8,
    "min_score": 50.0,
    "min_bars": 120,
    "cache_hours": 20,
    "max_mktcap": 3000000.0,
    "max_price": 50.0,
}

FIELDS = [
    "代码", "名称", "最新价", "最新涨幅%", "总市值(亿)", "状态",
    "小K根数", "小K起日", "小K止日", "大阴日", "下跌幅度%",
    "MA5", "MA20", "偏离%", "小K前偏离%", "MA5_3日波动%", "MA20_5日涨幅%",
    "缩量比", "信号日阳线", "收盘站上MA5", "防守位", "评分",
]


def sma(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = []
    total = 0.0
    for i, value in enumerate(values):
        total += value
        if i >= period:
            total -= values[i - period]
        out.append(total / period if i >= period - 1 else None)
    return out


def _pct(new: float, old: float) -> float | None:
    if old <= 0:
        return None
    return (new / old - 1.0) * 100.0


def analyze(stock: dict, bars: list[dict], cfg: dict) -> dict | None:
    """最新 K 线处在「即将上穿、偏离不超过 2%」才返回结果。"""
    n = len(bars)
    if n < cfg["min_bars"]:
        return None

    dates = [b["date"] for b in bars]
    op = [b["open"] for b in bars]
    close = [b["close"] for b in bars]
    high = [b["high"] for b in bars]
    low = [b["low"] for b in bars]
    volume = [b["volume"] for b in bars]
    pct = [b["pct"] for b in bars]
    ma5 = sma(close, 5)
    ma20 = sma(close, 20)

    def small(i: int) -> bool:
        if i <= 0 or op[i] <= 0 or close[i - 1] <= 0:
            return False
        amp = (high[i] - low[i]) / close[i - 1] * 100.0
        chg = abs(close[i] / close[i - 1] - 1.0) * 100.0
        body = abs(close[i] - op[i]) / op[i] * 100.0
        return (amp <= cfg["small_amp"] and chg <= cfg["small_chg"]
                and body <= cfg["small_chg"])

    streak = 0
    cursor = n - 1
    while cursor > 0 and small(cursor):
        streak += 1
        cursor -= 1
    if streak < cfg["small_min"]:
        return None
    start = n - streak
    window = cfg["decline_window"]
    if start < window:
        return None

    prior = range(start - window, start)
    big_hits = [
        j for j in prior
        if op[j] > 0 and close[j] < op[j]
        and (close[j] / op[j] - 1.0) * 100.0 <= cfg["big_body"]
    ]
    if not big_hits:
        return None
    peak = max(close[j] for j in prior)
    if peak <= 0:
        return None
    drop = (peak - close[start - 1]) / peak * 100.0
    if drop < cfg["decline_pct"]:
        return None

    big_idx = max(big_hits)
    floor = min(low[j] for j in range(big_idx, start))
    if any(low[j] < floor - 1e-9 for j in range(start, n)):
        return None

    if any(v is None or v <= 0 for v in (
            ma5[-1], ma5[-2], ma5[-3], ma5[-4], ma20[-1], ma20[-6])):
        return None
    ma5_chgs = []
    for i in (n - 3, n - 2, n - 1):
        change = _pct(float(ma5[i]), float(ma5[i - 1]))
        if change is None:
            return None
        ma5_chgs.append(change)
    ma5_wave = sum(abs(v) for v in ma5_chgs) / len(ma5_chgs)
    if ma5_wave > cfg["ma5_flat"]:
        return None
    if not (ma5[-1] > ma5[-2] > ma5[-3]):
        return None

    ma20_chg = _pct(float(ma20[-1]), float(ma20[-6]))
    if ma20_chg is None or ma20_chg > cfg["ma20_max"]:
        return None
    entry = start - 1
    if ma5[entry] is None or ma20[entry] is None or ma20[entry] <= 0:
        return None
    gap_entry = (float(ma20[entry]) - float(ma5[entry])) / float(ma20[entry]) * 100.0
    # 小 K 开始前还离得很远，说明这段小 K 是在快速贴线，剩下的空间已经不大。
    if gap_entry > cfg["gap_entry_max"]:
        return None
    gap = (float(ma20[-1]) - float(ma5[-1])) / float(ma20[-1]) * 100.0
    if gap <= 0 or gap > cfg["gap_max"]:
        return None
    # 收盘已经高于 20 日线就去掉；贴在线上或仍在下方的留下。
    if close[-1] > float(ma20[-1]):
        return None

    prior_vol = volume[start - 20:start]
    streak_vol = volume[start:]
    vol_ratio = None
    if prior_vol and sum(prior_vol) > 0 and streak_vol:
        vol_ratio = (sum(streak_vol) / len(streak_vol)) / (sum(prior_vol) / len(prior_vol))

    score = 60.0
    if vol_ratio is not None and vol_ratio <= cfg["vol_shrink"]:
        score += 8
    yang = close[-1] > op[-1]
    if yang:
        score += 5
    above = close[-1] > float(ma5[-1])
    if above:
        score += 8
    if score < cfg["min_score"]:
        return None

    return {
        "代码": stock["code"],
        "名称": stock["name"],
        "最新价": round(close[-1], 2),
        "最新涨幅%": round(pct[-1], 2),
        "总市值(亿)": (round(stock["mktcap"] / 10000, 1)
                       if stock.get("mktcap") else None),
        "状态": "命中",
        "小K根数": streak,
        "小K起日": dates[start],
        "小K止日": dates[-1],
        "大阴日": dates[big_idx],
        "下跌幅度%": round(drop, 2),
        "MA5": round(float(ma5[-1]), 2),
        "MA20": round(float(ma20[-1]), 2),
        "偏离%": round(gap, 2),
        "小K前偏离%": round(gap_entry, 2),
        "MA5_3日波动%": round(ma5_wave, 3),
        "MA20_5日涨幅%": round(ma20_chg, 2),
        "缩量比": round(vol_ratio, 2) if vol_ratio is not None else None,
        "信号日阳线": "是" if yang else "否",
        "收盘站上MA5": "是" if above else "否",
        "防守位": round(floor, 2),
        "评分": round(score, 1),
    }
