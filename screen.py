# -*- coding: utf-8 -*-
"""命令行入口：一次取数，同时跑 EXPMA 回踩、单阳不破和 520 战法。"""
from __future__ import annotations

import argparse
import os
import sys
import threading

ROOT = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(ROOT, "scripts")
for path in (SCRIPTS, ROOT):
    if path not in sys.path:
        sys.path.insert(0, path)

from engine import execute, fresh_progress  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(
        description="复合选股：同一组行情同时跑 EXPMA 回踩、单阳不破和 520 战法")
    parser.add_argument("--source", choices=["baostock", "akshare", "web"],
                        default="baostock")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--interval", type=float, default=None)
    parser.add_argument("--limit", type=int, default=0, help="只扫前 N 只，0 为全部")
    parser.add_argument("--max-mktcap", type=float, default=3000000,
                        help="最大总市值（万元），默认 300 亿")
    parser.add_argument("--max-price", type=float, default=50)
    parser.add_argument("--no-expma", action="store_true")
    parser.add_argument("--no-yang", action="store_true")
    parser.add_argument("--no-ma520", action="store_true")
    parser.add_argument("--gap-max", type=float, default=2, help="520 偏离上限，单位百分点")
    parser.add_argument("--big-body", type=float, default=-3, help="520 大阴实体阈值，单位百分点")
    parser.add_argument("--decline-pct", type=float, default=8, help="520 下跌幅度下限，单位百分点")
    parser.add_argument("--small-amp", type=float, default=3, help="520 小K振幅上限，单位百分点")
    parser.add_argument("--small-chg", type=float, default=2, help="520 小K涨跌幅上限，单位百分点")
    parser.add_argument("--gap-entry-max", type=float, default=4, help="520 小K开始前偏离上限，单位百分点")
    parser.add_argument("--ema2-tol", type=float, default=0.02)
    parser.add_argument("--ema1-tol", type=float, default=0.01)
    parser.add_argument("--max-pullback", type=int, default=10)
    parser.add_argument("--expma-min-rise", type=float, default=20)
    parser.add_argument("--min-limit-ups", type=int, default=1)
    parser.add_argument("--stage", choices=["both", "confirm", "watch"], default="both")
    parser.add_argument("--body-min", type=float, default=5)
    parser.add_argument("--first-vol-ratio", type=float, default=1.5)
    parser.add_argument("--first-vol-max", type=float, default=8)
    parser.add_argument("--consol-min", type=int, default=3)
    parser.add_argument("--consol-max", type=int, default=7)
    parser.add_argument("--consol-hard", type=int, default=9)
    parser.add_argument("--consol-vol-ratio", type=float, default=0.7)
    parser.add_argument("--break-vol-ratio", type=float, default=0.8)
    parser.add_argument("--break-body-min", type=float, default=3)
    parser.add_argument("--break-pct-max", type=float, default=5)
    parser.add_argument("--confirm-offset", type=int, default=0)
    parser.add_argument("--loose-low", action="store_true")
    parser.add_argument("--yang-min-rise", type=float, default=0)
    parser.add_argument("--require-consol-adhesion", action="store_true")
    parser.add_argument("--consol-adhesion-max", type=float, default=3)
    parser.add_argument("--min-score", type=float, default=50,
                        help="三套策略的评分下限，低于此分不输出")
    args = parser.parse_args()
    if args.no_expma and args.no_yang and args.no_ma520:
        print("至少保留一个策略", file=sys.stderr)
        return 2

    raw = {
        "source": args.source,
        "offline": args.offline,
        "no_cache": args.no_cache,
        "interval": args.interval,
        "limit": args.limit,
        "max_mktcap": args.max_mktcap,
        "max_price": args.max_price,
        "run_expma": not args.no_expma,
        "run_yang": not args.no_yang,
        "run_ma520": not args.no_ma520,
        "expma": {
            "ema2_tol": args.ema2_tol,
            "ema1_tol": args.ema1_tol,
            "max_pullback": args.max_pullback,
            "min_rise": args.expma_min_rise,
            "min_limit_ups": args.min_limit_ups,
            "min_score": args.min_score,
        },
        "yang": {
            "stage": args.stage,
            "body_min": args.body_min,
            "first_vol_ratio": args.first_vol_ratio,
            "first_vol_max": args.first_vol_max,
            "consol_min": args.consol_min,
            "consol_max": args.consol_max,
            "consol_hard": args.consol_hard,
            "consol_vol_ratio": args.consol_vol_ratio,
            "break_vol_ratio": args.break_vol_ratio,
            "break_body_min": args.break_body_min,
            "break_pct_max": args.break_pct_max,
            "confirm_offset": args.confirm_offset,
            "loose_low": args.loose_low,
            "min_rise": args.yang_min_rise,
            "require_consol_adhesion": args.require_consol_adhesion,
            "consol_adhesion_max": args.consol_adhesion_max,
            "min_score": args.min_score,
        },
        "ma520": {
            "gap_max": args.gap_max,
            "big_body": args.big_body,
            "decline_pct": args.decline_pct,
            "small_amp": args.small_amp,
            "small_chg": args.small_chg,
            "gap_entry_max": args.gap_entry_max,
            "min_score": args.min_score,
        },
    }
    progress = fresh_progress()
    cancel = threading.Event()
    try:
        execute(raw, progress, cancel=cancel)
    except KeyboardInterrupt:
        cancel.set()
        print("\n已中断。已写入缓存的 K 线可以下次接着用。", file=sys.stderr)
        return 130
    return 0 if progress.get("state") in ("done", "stopped") else 1


if __name__ == "__main__":
    raise SystemExit(main())
