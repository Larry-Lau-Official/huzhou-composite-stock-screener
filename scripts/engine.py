# -*- coding: utf-8 -*-
"""
一次拉取股票列表和前复权日 K，同一份 bars 同时跑 EXPMA 回踩、单阳不破和 520 战法。

两套判定各自保留，结果分表写出，互不合并。
"""
from __future__ import annotations

import json
import os
import sys
import threading
from contextlib import nullcontext
from datetime import datetime

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPTS_DIR)
for _p in (SCRIPTS_DIR, ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import rate_limit  # noqa: E402
import web_source  # noqa: E402
from export_results import public_rows, write_table  # noqa: E402
from strategies.expma import DEFAULT_CFG as EXPMA_DEFAULT  # noqa: E402
from strategies.expma import FIELDS as EXPMA_FIELDS  # noqa: E402
from strategies.expma import analyze as analyze_expma  # noqa: E402
from strategies.ma520 import DEFAULT_CFG as MA520_DEFAULT  # noqa: E402
from strategies.ma520 import FIELDS as MA520_FIELDS  # noqa: E402
from strategies.ma520 import analyze as analyze_ma520  # noqa: E402
from strategies.single_yang import DEFAULT_CFG as YANG_DEFAULT  # noqa: E402
from strategies.single_yang import FIELDS as YANG_FIELDS  # noqa: E402
from strategies.single_yang import analyze_all as analyze_yang  # noqa: E402

OUT_DIR = os.path.join(ROOT, "output")
BARS = 180  # lookback 150 + 30，同时覆盖 EMA50 与 MA60

# 这些键是策略硬边界或指标周期，不从页面/命令行改掉。
_LOCKED = {
    "confirm_offset_max", "ma20_latest_required", "lookback", "min_bars",
    "ema_short", "ema_long", "rise_window", "cache_hours",
}


def fresh_progress() -> dict:
    return {
        "state": "idle",
        "phase": "",
        "message": "尚未开始",
        "current": 0,
        "total": 0,
        "cache_hits": 0,
        "errors": 0,
        "expma_count": 0,
        "yang_count": 0,
        "ma520_count": 0,
        "trade_day": "",
        "source": "",
        "files": {},
        "log": [],
    }


def _as_float(value):
    try:
        if value is None or value == "" or value == "-":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _flag(value, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def _apply(base: dict, overrides: dict | None) -> dict:
    out = dict(base)
    for key, value in (overrides or {}).items():
        if key not in out or key in _LOCKED or value is None or value == "":
            continue
        sample = out[key]
        try:
            if isinstance(sample, bool):
                out[key] = _flag(value, sample)
            elif isinstance(sample, int) and not isinstance(sample, bool):
                out[key] = int(value)
            elif isinstance(sample, float):
                out[key] = float(value)
            else:
                out[key] = value
        except (TypeError, ValueError):
            continue
    if "stage" in out and out["stage"] not in ("both", "confirm", "watch"):
        out["stage"] = "both"
    return out


def build_job(raw: dict | None) -> dict:
    raw = raw or {}
    expma = _apply(EXPMA_DEFAULT, raw.get("expma"))
    yang = _apply(YANG_DEFAULT, raw.get("yang"))
    ma520 = _apply(MA520_DEFAULT, raw.get("ma520"))
    source = str(raw.get("source") or "baostock")
    if source not in ("baostock", "akshare", "web"):
        source = "baostock"
    max_cap = _as_float(raw.get("max_mktcap"))
    max_px = _as_float(raw.get("max_price"))
    if max_cap is None:
        max_cap = EXPMA_DEFAULT["max_mktcap"]
    if max_px is None:
        max_px = EXPMA_DEFAULT["max_price"]
    refresh = _flag(raw.get("no_cache") or raw.get("refresh"))
    offline = _flag(raw.get("offline"))
    for cfg in (expma, yang, ma520):
        cfg["max_mktcap"] = max_cap
        cfg["max_price"] = max_px
        cfg["cache_hours"] = 0 if refresh else 20
    run_expma = _flag(raw.get("run_expma"), True)
    run_yang = _flag(raw.get("run_yang"), True)
    run_ma520 = _flag(raw.get("run_ma520"), True)
    if not run_expma and not run_yang and not run_ma520:
        raise ValueError("至少选择一个策略")
    limit = int(raw.get("limit") or 0)
    if limit < 0:
        limit = 0
    interval = raw.get("interval")
    return {
        "source": source,
        "offline": offline,
        "refresh": refresh,
        "limit": limit,
        "interval": None if interval in (None, "") else float(interval),
        "max_mktcap": max_cap,
        "max_price": max_px,
        "run_expma": run_expma,
        "run_yang": run_yang,
        "run_ma520": run_ma520,
        "cache_hours": 0 if refresh else 20,
        "expma": expma,
        "yang": yang,
        "ma520": ma520,
    }


def _load_server_source(source: str):
    if source == "akshare":
        import akshare_source as src
        return src, "ak", "AKShare"
    import baostock_source as src
    return src, "bs", "BaoStock"


def _read_json(path: str):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _fresh_by_trade_day(cache_file: str, trade_day: str | None,
                        bars: list[dict] | None = None) -> bool:
    if not trade_day:
        return False
    try:
        if bars is None:
            bars = _read_json(cache_file)
        if not bars:
            return False
        last = bars[-1].get("date") if isinstance(bars[-1], dict) else None
        if last == trade_day:
            return True
        cached_on = datetime.fromtimestamp(os.path.getmtime(cache_file)).date()
        return cached_on > datetime.strptime(trade_day, "%Y-%m-%d").date()
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return False


def _filter_universe(stocks: list[dict], max_cap: float, max_px: float,
                     apply_cap: bool) -> list[dict]:
    kept = []
    for stock in stocks:
        code = str(stock.get("code", ""))
        name = str(stock.get("name", ""))
        if stock.get("is_st") or web_source.excluded(code, name):
            continue
        price = _as_float(stock.get("price"))
        if price is not None and price > max_px:
            continue
        if apply_cap:
            cap = _as_float(stock.get("mktcap"))
            if cap is not None and cap > max_cap:
                continue
        kept.append(stock)
    return kept


def _load_offline_list() -> list[dict]:
    for name in ("bs_stock_list.json", "ak_stock_list.json", "stock_list.json"):
        path = web_source.cache_path(name)
        if not os.path.exists(path):
            continue
        try:
            stocks = _read_json(path)
        except Exception:  # noqa: BLE001
            continue
        if stocks:
            return stocks
    return []


def _load_offline_bars(code: str) -> list[dict] | None:
    bs_cache = web_source.cache_path(f"bs_{code}.json")
    ak_cache = web_source.cache_path(f"ak_{code}.json")
    web_cache = web_source.cache_path(f"{code}.json")
    if os.path.exists(bs_cache):
        try:
            return _read_json(bs_cache)
        except Exception:  # noqa: BLE001
            return None
    if os.path.exists(ak_cache):
        try:
            return _read_json(ak_cache)
        except Exception:  # noqa: BLE001
            return None
    if os.path.exists(web_cache):
        try:
            payload = _read_json(web_cache)
        except Exception:  # noqa: BLE001
            return None
        if payload and isinstance(payload[0], str):
            return web_source.parse_kline_lines(payload)
        if payload and isinstance(payload[0], dict):
            return payload
    return None


def _sort_hits(rows: list[dict]) -> None:
    rows.sort(key=lambda row: (row.get("状态") != "命中", -float(row.get("评分") or 0)))


class Runner:
    def __init__(self, progress: dict, lock: threading.Lock | None = None,
                 cancel: threading.Event | None = None):
        self.progress = progress
        self.lock = lock
        self.cancel = cancel or threading.Event()
        self.expma_rows: list[dict] = []
        self.yang_rows: list[dict] = []
        self.ma520_rows: list[dict] = []
        self.files: dict = {}
        self.data_src = None
        self.stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.job: dict = {}

    def _gate(self):
        return self.lock if self.lock is not None else nullcontext()

    def log(self, message: str) -> None:
        print(message, flush=True)
        with self._gate():
            self.progress["log"].append(message)
            del self.progress["log"][:-40]
            self.progress["message"] = message

    def patch(self, **kwargs) -> None:
        with self._gate():
            self.progress.update(kwargs)
            self.progress["expma_count"] = len(self.expma_rows)
            self.progress["yang_count"] = len(self.yang_rows)
            self.progress["ma520_count"] = len(self.ma520_rows)

    def snapshot_results(self) -> dict:
        with self._gate():
            return {
                "expma": public_rows(self.expma_rows),
                "single_yang": public_rows(self.yang_rows),
                "ma520": public_rows(self.ma520_rows),
                "files": dict(self.progress.get("files") or {}),
            }

    def _logout(self) -> None:
        src = self.data_src
        self.data_src = None
        if src is not None:
            try:
                src.logout()
            except Exception:  # noqa: BLE001
                pass

    def save(self, scope: str) -> None:
        with self._gate():
            _sort_hits(self.expma_rows)
            _sort_hits(self.yang_rows)
            _sort_hits(self.ma520_rows)
            expma_rows = list(self.expma_rows)
            yang_rows = list(self.yang_rows)
            ma520_rows = list(self.ma520_rows)
        meta = {
            "scope": scope,
            "source": self.job.get("source"),
            "offline": self.job.get("offline"),
            "trade_day": self.progress.get("trade_day"),
            "expma": self.job.get("expma"),
            "yang": self.job.get("yang"),
            "ma520": self.job.get("ma520"),
        }
        files: dict = {}
        if self.job.get("run_expma", True):
            files["expma"] = write_table(
                OUT_DIR, f"expma_screen_{self.stamp}", expma_rows,
                EXPMA_FIELDS, "EXPMA回踩", meta)
        if self.job.get("run_yang", True):
            files["single_yang"] = write_table(
                OUT_DIR, f"single_yang_{self.stamp}", yang_rows,
                YANG_FIELDS, "单阳不破", meta)
        if self.job.get("run_ma520", True):
            files["ma520"] = write_table(
                OUT_DIR, f"ma520_{self.stamp}", ma520_rows,
                MA520_FIELDS, "520战法", meta)
        composite_name = f"composite_{self.stamp}.json"
        with open(os.path.join(OUT_DIR, composite_name), "w", encoding="utf-8") as fh:
            json.dump({
                "generated_at": datetime.now().isoformat(timespec="seconds"),
                "meta": meta,
                "expma": public_rows(expma_rows),
                "single_yang": public_rows(yang_rows),
                "ma520": public_rows(ma520_rows),
            }, fh, ensure_ascii=False, indent=2)
        files["composite_json"] = composite_name
        self.files = files
        self.patch(files=files)

    def run(self, raw: dict) -> None:
        try:
            self.job = build_job(raw)
            self._scan()
        except Exception as exc:  # noqa: BLE001
            self.log(f"失败：{type(exc).__name__}: {exc}")
            self.patch(state="error", phase="错误")

    def _scan(self) -> None:
        job = self.job
        if job["interval"] is not None:
            rate_limit.set_interval(job["interval"])
        self.log(f"请求间隔 {rate_limit.get_interval():.2f} 秒")
        self.patch(state="running", phase="准备列表", source=(
            "offline" if job["offline"] else job["source"]))

        ssrc = None
        trade_day = ""
        prefix = ""
        try:
            stocks, trade_day, prefix, ssrc, _apply_cap = self._prepare(job)
            if self.progress.get("state") == "error":
                return
            if job["limit"] > 0:
                stocks = stocks[:job["limit"]]
            self.patch(total=len(stocks), trade_day=trade_day or "", phase="扫描")
            self.log(f"待扫描 {len(stocks)} 只")

            cache_hits = 0
            errors = 0
            for i, stock in enumerate(stocks, 1):
                if self.cancel.is_set():
                    self.log("已停止。已处理的 K 线留在本地缓存里。")
                    break
                bars, hit = self._bars(stock, job, ssrc, prefix, trade_day)
                if hit:
                    cache_hits += 1
                if not bars:
                    errors += 1
                else:
                    if job["run_expma"]:
                        try:
                            item = analyze_expma(stock, bars, job["expma"])
                        except Exception:  # noqa: BLE001
                            errors += 1
                            item = None
                        if item:
                            with self._gate():
                                self.expma_rows.append(item)
                    if job["run_yang"]:
                        try:
                            found = analyze_yang(stock, bars, job["yang"])
                        except Exception:  # noqa: BLE001
                            errors += 1
                            found = []
                        if found:
                            with self._gate():
                                self.yang_rows.extend(found)
                    if job["run_ma520"]:
                        try:
                            item520 = analyze_ma520(stock, bars, job["ma520"])
                        except Exception:  # noqa: BLE001
                            errors += 1
                            item520 = None
                        if item520:
                            with self._gate():
                                self.ma520_rows.append(item520)
                self.patch(current=i, cache_hits=cache_hits, errors=errors,
                           phase="扫描")
                if ssrc is not None and i % 300 == 0:
                    self.log(f"已处理 {i}/{len(stocks)}，重连数据源")
                    ssrc.logout()
                    ssrc.login()
                if i % 1000 == 0:
                    self.save(f"前 {i} 只")
                    self.log(f"已落盘前 {i} 只")
            stopped = self.cancel.is_set()
            self.save("手动停止" if stopped else "全市场")
            state = "stopped" if stopped else "done"
            self.patch(state=state, phase="完成" if not stopped else "已停止",
                       cache_hits=cache_hits, errors=errors,
                       current=self.progress.get("current") or 0)
            self.log(
                f"EXPMA {len(self.expma_rows)} 只，单阳不破 {len(self.yang_rows)} 行，"
                f"520战法 {len(self.ma520_rows)} 只。结果在 output/"
            )
        finally:
            self._logout()

    def _sort_all(self) -> None:
        _sort_hits(self.expma_rows)
        _sort_hits(self.yang_rows)
        _sort_hits(self.ma520_rows)

    def _prepare(self, job: dict):
        if job["offline"]:
            stocks = _load_offline_list()
            if not stocks:
                self.log("离线模式缺少股票列表缓存，请先联网跑过一次")
                self.patch(state="error", phase="错误")
                return [], "", "", None, True
            stocks = _filter_universe(stocks, job["max_mktcap"], job["max_price"], True)
            self.log(f"离线列表过滤后 {len(stocks)} 只")
            return stocks, "", "", None, True

        if job["source"] == "web":
            self.log("拉取网页股票列表（易被风控）")
            stocks = web_source.fetch_stock_list()
            # 网页列表的市值单位不稳定，只按股价和板块过滤。
            stocks = _filter_universe(stocks, job["max_mktcap"], job["max_price"], False)
            self.log(f"网页列表过滤后 {len(stocks)} 只")
            return stocks, "", "", None, False

        ssrc, prefix, label = _load_server_source(job["source"])
        self.data_src = ssrc
        self.log(f"{label} 登录并拉取 A 股列表")
        if not ssrc.login():
            self.log(f"{label} 登录失败")
            self.patch(state="error", phase="错误", message=f"{label} 登录失败")
            return [], "", prefix, ssrc, True
        stocks = ssrc.fetch_all_stocks()
        trade_day = ssrc._cached_trade_day or ""
        self.log(f"最新交易日 {trade_day or '未知'}，补充市值与股价")
        self.patch(trade_day=trade_day, phase="补充市值")
        stocks = ssrc.enrich_market_cap(
            stocks, refresh=job["refresh"], trade_day=trade_day or None)
        try:
            with open(web_source.cache_path(f"{prefix}_stock_list.json"),
                      "w", encoding="utf-8") as fh:
                json.dump(stocks, fh, ensure_ascii=False)
        except OSError:
            pass
        stocks = _filter_universe(stocks, job["max_mktcap"], job["max_price"], True)
        cap_yi = job["max_mktcap"] / 10000
        self.log(f"过滤 ST / 市值>{cap_yi:.0f}亿 / 股价>{job['max_price']:.0f}元 后 "
                 f"{len(stocks)} 只")
        return stocks, trade_day, prefix, ssrc, True

    def _bars(self, stock: dict, job: dict, ssrc, prefix: str,
              trade_day: str) -> tuple[list[dict] | None, bool]:
        code = stock["code"]
        if job["offline"]:
            bars = _load_offline_bars(code)
            return bars, bars is not None
        if job["source"] == "web":
            bars = web_source.fetch_kline(
                int(stock.get("market") or 0), code, BARS, job["cache_hours"])
            return bars, False
        cache_file = web_source.cache_path(f"{prefix}_{code}.json")
        if not job["refresh"] and os.path.exists(cache_file):
            try:
                if _fresh_by_trade_day(cache_file, trade_day or None):
                    return _read_json(cache_file), True
            except Exception:  # noqa: BLE001
                pass
        bars = ssrc.fetch_kline(
            code, stock.get("market") or 0, BARS, trade_day=trade_day or None)
        if bars:
            try:
                with open(cache_file, "w", encoding="utf-8") as fh:
                    json.dump(bars, fh, ensure_ascii=False)
            except OSError:
                pass
        return bars, False


def execute(raw: dict, progress: dict, lock: threading.Lock | None = None,
            cancel: threading.Event | None = None) -> Runner:
    runner = Runner(progress, lock, cancel)
    runner.run(raw)
    return runner
