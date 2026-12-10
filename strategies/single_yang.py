# -*- coding: utf-8 -*-
"""单阳不破 N 字接力。结构判定与 single-yang-unbroken-screener 一致，另加信号日 MA20 线形资格。"""
from __future__ import annotations

DEFAULT_CFG = {
    "stage": "both",
    "body_min": 5.0,
    "first_vol_ratio": 1.5,
    "first_vol_max": 8.0,
    "consol_min": 3,
    "consol_max": 7,
    "consol_hard": 9,
    "consol_vol_ratio": 0.7,
    "break_vol_ratio": 0.8,
    "break_body_min": 3.0,
    "break_pct_max": 5.0,
    "confirm_offset": 0,
    "confirm_offset_max": 1,
    "ma20_latest_required": True,
    "loose_low": False,
    "min_rise": 0.0,
    "consol_adhesion_max": 3.0,
    "require_consol_adhesion": False,
    "consol_adhesion_bonus": True,
    "min_score": 60.0,
    "lookback": 150,
    "min_bars": 120,
    "cache_hours": 20,
    "max_mktcap": 3000000.0,
    "max_price": 50.0,
}

FIELDS = [
    "代码", "名称", "最新价", "最新涨幅%", "总市值(亿)", "状态", "形态分级",
    "运行模式", "首阳日", "首阳实体涨幅%", "首阳涨幅%", "首阳量比", "首阳涨停",
    "横盘起日", "横盘止日", "横盘根数", "横盘最低价", "横盘缩量比",
    "横盘粘合度%", "四线粘合度%", "粘合等级", "横盘阳线数", "箱体上沿",
    "防守位(首阳低点)", "确认日", "确认实体涨幅%", "确认量比", "突破幅度%",
    "MA20向上", "MA20形态", "MA20_5日斜率%", "MA20_20日涨幅%", "评分",
]

# 信号日 MA20 资格线，单位是百分数。顺序：先剔除向下和过陡，再接受两条线形。
_CHG5_DOWN = -0.5
_CHG20_DOWN = -1.5
_CHG5_STEEP = 1.5
_CHG20_STEEP = 6.0
_CHG20_UP_MIN = 0.5
_UP_R_MIN = 0.5
_FLAT_CHG20 = 1.5
_FLAT_CHG5 = 0.5
_FLAT_AMP = 2.0


def sma(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = []
    s = 0.0
    for i, v in enumerate(values):
        s += v
        if i >= period:
            s -= values[i - period]
        out.append(s / period if i >= period - 1 else None)
    return out


def limit_threshold(code: str) -> float:
    return 19.8 if code.startswith(("300", "301")) else 9.8


def _linreg(values: list[float]) -> tuple[float, float]:
    """时间序列一元线性回归。返回 (斜率, 相关系数 R)。走平则 R 为 0。"""
    n = len(values)
    sum_x = (n - 1) * n / 2.0
    sum_y = sum(values)
    sum_xx = (n - 1) * n * (2 * n - 1) / 6.0
    sum_xy = sum(i * y for i, y in enumerate(values))
    sum_yy = sum(y * y for y in values)
    den_x = n * sum_xx - sum_x * sum_x
    den_y = n * sum_yy - sum_y * sum_y
    num = n * sum_xy - sum_x * sum_y
    if den_x <= 0:
        return 0.0, 0.0
    slope = num / den_x
    if den_y <= 1e-12:
        return slope, 0.0
    r = num / (den_x * den_y) ** 0.5
    if r > 1.0:
        r = 1.0
    elif r < -1.0:
        r = -1.0
    return slope, r


def ma20_shape(ma20: list[float | None]) -> dict | None:
    """信号日 MA20 是否像图中两条线之一。

    窗口是最近 21 个均线点（20 个交易日，含两端）。不合格返回 None。
    近 5 日斜率 ≤ -0.5% 的边界归入向下，不归入横盘。
    """
    if len(ma20) < 21:
        return None
    window = ma20[-21:]
    if any(v is None or v <= 0 for v in window):
        return None
    last = float(window[-1])
    prev5 = float(ma20[-6])
    prev20 = float(window[0])
    chg5 = (last / prev5 - 1.0) * 100.0
    chg20 = (last / prev20 - 1.0) * 100.0
    mean = sum(float(v) for v in window) / len(window)
    amp = (max(float(v) for v in window) - min(float(v) for v in window)) / mean * 100.0
    slope, r = _linreg([float(v) for v in window])

    if chg5 <= _CHG5_DOWN or chg20 <= _CHG20_DOWN:
        return None
    if chg5 >= _CHG5_STEEP or chg20 >= _CHG20_STEEP:
        return None
    if _CHG20_UP_MIN <= chg20 < _CHG20_STEEP and slope > 0 and r >= _UP_R_MIN:
        label = "震荡向上"
    elif abs(chg20) <= _FLAT_CHG20 and abs(chg5) <= _FLAT_CHG5 and amp <= _FLAT_AMP:
        label = "横盘"
    else:
        return None
    return {
        "MA20形态": label,
        "MA20_5日斜率%": round(chg5, 2),
        "MA20_20日涨幅%": round(chg20, 2),
    }


def analyze(stock: dict, bars: list[dict], cfg: dict) -> dict | None:
    """识别单阳立桩 → 缩量不破 → 放量过顶结构，返回命中结果或 None。"""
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
    ma10 = sma(close, 10)
    ma20 = sma(close, 20)
    ma60 = sma(close, 60)
    th = limit_threshold(stock["code"])
    window_start = max(5, n - cfg["lookback"])
    stage = cfg["stage"]

    if cfg["ma20_latest_required"] and (ma20[-1] is None or close[-1] <= ma20[-1]):
        return None
    shape = ma20_shape(ma20)
    if shape is None:
        return None

    offset = min(max(int(cfg.get("confirm_offset", 0)), 0), cfg["confirm_offset_max"])
    k_confirm = n - 1 - offset
    if stage == "confirm" and k_confirm < window_start + cfg["consol_min"]:
        return None

    best: dict | None = None
    best_score = -1e9

    lengths = range(cfg["consol_min"], cfg["consol_hard"] + 1)
    for L in lengths:
        if stage == "confirm":
            k = k_confirm
            i = k - L - 1
            end_consol = k - 1
        else:
            i = n - 1 - L
            end_consol = n - 1
            k = None
        if i < window_start or i <= 0 or end_consol >= n:
            continue
        if op[i] <= 0 or volume[i] <= 0 or low[i] <= 0:
            continue

        body_pct = (close[i] - op[i]) / op[i] * 100
        first_limit = pct[i] >= th or body_pct >= th
        if body_pct < cfg["body_min"] and not first_limit:
            continue
        earlier_vol = volume[i - 5:i]
        if len(earlier_vol) < 5:
            continue
        avg5 = sum(earlier_vol) / 5.0
        if avg5 <= 0:
            continue
        vol_ratio = volume[i] / avg5
        if vol_ratio < cfg["first_vol_ratio"]:
            continue
        over_vol = vol_ratio > cfg["first_vol_max"]

        if cfg["min_rise"] > 0:
            prior = low[max(0, i - 20):i]
            if prior:
                base = min(prior)
                if base > 0 and (close[i] - base) / base * 100 < cfg["min_rise"]:
                    continue

        consol = range(i + 1, end_consol + 1)
        lowest = min(low[j] for j in consol)
        closes_min = min(close[j] for j in consol)
        if any(close[j] > close[i] + 1e-9 for j in consol):
            continue
        if any(high[j] > high[i] + 1e-9 for j in consol):
            continue
        if closes_min < low[i]:
            continue
        if not cfg["loose_low"] and lowest < low[i]:
            continue

        body_mid = op[i] + (close[i] - op[i]) / 2.0
        if lowest >= close[i] - 1e-9:
            grade, grade_pts = "超强N", 30.0
        elif lowest >= body_mid - 1e-9:
            grade, grade_pts = "标准N", 20.0
        else:
            grade, grade_pts = "弱N", 10.0

        consol_avg = sum(volume[j] for j in consol) / L
        shrink = consol_avg / volume[i]
        if shrink > cfg["consol_vol_ratio"]:
            continue
        up_days = sum(1 for j in consol if close[j] >= op[j])
        box_top = max(high[j] for j in consol)

        adh_idx = end_consol
        adh_vals = [m[adh_idx] for m in (ma5, ma10, ma20)
                    if m is not None and m[adh_idx] is not None and m[adh_idx] > 0]
        adh3 = ((max(adh_vals) - min(adh_vals)) / min(adh_vals) * 100
                if len(adh_vals) == 3 else None)
        adh4 = None
        if adh3 is not None and ma60 is not None:
            m60 = ma60[adh_idx]
            if m60 is not None and m60 > 0:
                all_vals = adh_vals + [m60]
                adh4 = (max(all_vals) - min(all_vals)) / min(all_vals) * 100
        if cfg.get("require_consol_adhesion"):
            if adh3 is None or adh3 > cfg["consol_adhesion_max"]:
                continue
            if (adh_idx > 0 and ma60 is not None and ma60[adh_idx] is not None
                    and ma60[adh_idx - 1] is not None
                    and ma60[adh_idx] < ma60[adh_idx - 1]):
                continue

        kb = None
        break_ratio = None
        break_pct = None
        if stage == "confirm":
            if k is None or k >= n:
                continue
            if close[k] <= op[k]:
                continue
            kb = (close[k] - op[k]) / op[k] * 100
            if kb < cfg["break_body_min"] and pct[k] < th:
                continue
            break_ratio = volume[k] / volume[i] if volume[i] > 0 else 0.0
            if break_ratio < cfg["break_vol_ratio"]:
                continue
            if high[i] <= 0 or close[k] <= high[i] or close[k] <= box_top:
                continue
            break_pct = (close[k] - high[i]) / high[i] * 100
            if break_pct > cfg["break_pct_max"]:
                continue
            if offset > 0 and any(close[j] < high[i] for j in range(k + 1, n)):
                continue
        else:
            if close[-1] >= high[i]:
                continue

        score = grade_pts
        score += min(body_pct, 15.0)
        if first_limit:
            score += 10
        score += min(vol_ratio * 2.0, 10.0)
        if over_vol:
            score -= 10
        score += max(0.0, (cfg["consol_vol_ratio"] - shrink)
                     / cfg["consol_vol_ratio"] * 12.0)
        if up_days > L - up_days:
            score += 5
        if L <= cfg["consol_max"]:
            score += 5
        else:
            score -= 8
        if cfg.get("consol_adhesion_bonus") and adh3 is not None:
            score += 8 if adh3 <= 2 else 5 if adh3 <= 3 else 2 if adh3 <= 5 else 0
        if ma20[i] is not None and close[i] > ma20[i]:
            score += 8
        if ma60[i] is not None and close[i] > ma60[i]:
            score += 4
        if (ma5[i] is not None and ma10[i] is not None and ma20[i] is not None
                and close[i] > ma5[i] and close[i] > ma10[i] and close[i] > ma20[i]):
            score += 5
        if ma20[-1] is not None and ma20[max(0, n - 6)] is not None:
            if ma20[-1] > ma20[max(0, n - 6)]:
                score += 8
        if stage == "confirm":
            score += min(15.0, (kb or 0.0) * 2.0)
            if break_ratio is not None and 0.8 <= break_ratio <= 1.5:
                score += 10
        if grade == "弱N" and stage == "confirm":
            score -= 6
        if score < cfg["min_score"]:
            continue
        if score > best_score:
            best_score = score
            status = ("命中" if (grade != "弱N" and L <= cfg["consol_max"])
                      else "备选(弱N/横盘偏长)")
            if stage == "watch":
                status = "潜伏(待过顶)"
            best = {
                "代码": stock["code"],
                "名称": stock["name"],
                "最新价": round(close[-1], 2),
                "最新涨幅%": round(pct[-1], 2),
                "总市值(亿)": (round(stock["mktcap"] / 10000, 1)
                               if stock.get("mktcap") else None),
                "状态": status,
                "形态分级": grade,
                "运行模式": "过顶确认" if stage == "confirm" else "潜伏待突破",
                "首阳日": dates[i],
                "首阳实体涨幅%": round(body_pct, 2),
                "首阳涨幅%": round(pct[i], 2),
                "首阳量比": round(vol_ratio, 2),
                "首阳涨停": "是" if first_limit else "否",
                "横盘起日": dates[i + 1],
                "横盘止日": dates[end_consol],
                "横盘根数": L,
                "横盘最低价": round(lowest, 2),
                "横盘缩量比": round(shrink, 2),
                "横盘粘合度%": round(adh3, 2) if adh3 is not None else None,
                "四线粘合度%": round(adh4, 2) if adh4 is not None else None,
                "粘合等级": (
                    "高度粘合" if adh3 is not None and adh3 <= 2 else
                    "粘合" if adh3 is not None and adh3 <= 3 else
                    "轻度粘合" if adh3 is not None and adh3 <= 5 else
                    "发散" if adh3 is not None else "数据不足"
                ),
                "横盘阳线数": up_days,
                "箱体上沿": round(box_top, 2),
                "防守位(首阳低点)": round(low[i], 2),
                "确认日": dates[k] if stage == "confirm" else None,
                "确认实体涨幅%": round(kb, 2) if kb is not None else None,
                "确认量比": round(break_ratio, 2) if break_ratio is not None else None,
                "突破幅度%": round(break_pct, 2) if break_pct is not None else None,
                "MA20向上": ("是" if ma20[-1] is not None
                             and ma20[max(0, n - 6)] is not None
                             and ma20[-1] > ma20[max(0, n - 6)] else "否"),
                "MA20形态": shape["MA20形态"],
                "MA20_5日斜率%": shape["MA20_5日斜率%"],
                "MA20_20日涨幅%": shape["MA20_20日涨幅%"],
                "评分": round(score, 1),
                "_first_high": round(high[i], 2),
            }
    return best


def analyze_all(stock: dict, bars: list[dict], cfg: dict) -> list[dict]:
    """both 模式分别跑过顶确认和潜伏待突破。两种模式互斥，同一只最多各中一次。"""
    if cfg["stage"] != "both":
        item = analyze(stock, bars, cfg)
        return [item] if item else []
    out: list[dict] = []
    for sub_stage in ("confirm", "watch"):
        sub_cfg = dict(cfg)
        sub_cfg["stage"] = sub_stage
        item = analyze(stock, bars, sub_cfg)
        if item:
            out.append(item)
    return out
