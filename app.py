# -*- coding: utf-8 -*-
"""本机结果页。只监听 127.0.0.1，不对外网提供服务。"""
from __future__ import annotations

import json
import mimetypes
import os
import re
import socket
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ROOT = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(ROOT, "scripts")
WEB = os.path.join(ROOT, "web")
for path in (SCRIPTS, ROOT):
    if path not in sys.path:
        sys.path.insert(0, path)

from engine import OUT_DIR, Runner, fresh_progress  # noqa: E402

_FILE_RE = re.compile(
    r"(expma_screen|single_yang|ma520|overlap|composite)_\d{8}_\d{6}\.(csv|json|xlsx)"
)


def latest_saved_results() -> dict:
    """没有内存中的扫描时，用 output 里最新一份复合结果。"""
    empty = {"expma": [], "single_yang": [], "ma520": [], "files": {}}
    try:
        names = os.listdir(OUT_DIR)
    except OSError:
        return empty
    composites = sorted(
        name for name in names
        if name.startswith("composite_") and _FILE_RE.fullmatch(name)
    )
    if not composites:
        return empty
    latest = composites[-1]
    stamp = latest[len("composite_"):-len(".json")]
    try:
        with open(os.path.join(OUT_DIR, latest), encoding="utf-8") as fh:
            payload = json.load(fh)
    except (OSError, json.JSONDecodeError, UnicodeError):
        return empty
    if not isinstance(payload, dict):
        return empty
    files: dict = {"composite_json": latest}
    stems = {
        "expma": "expma_screen",
        "single_yang": "single_yang",
        "ma520": "ma520",
    }
    for key, stem in stems.items():
        group = {}
        for ext in ("csv", "json", "xlsx"):
            fname = f"{stem}_{stamp}.{ext}"
            if _FILE_RE.fullmatch(fname) and os.path.isfile(os.path.join(OUT_DIR, fname)):
                group[ext] = fname
        if group:
            files[key] = group

    def rows(key: str) -> list:
        value = payload.get(key) or []
        return value if isinstance(value, list) else []

    return {
        "expma": rows("expma"),
        "single_yang": rows("single_yang"),
        "ma520": rows("ma520"),
        "files": files,
    }


class Job:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.cancel = threading.Event()
        self.progress = fresh_progress()
        self.runner = None
        self.thread: threading.Thread | None = None
        self.starting = False
        self._remember_saved()

    def _remember_saved(self) -> None:
        saved = latest_saved_results()
        if not saved.get("files"):
            return
        expma = saved["expma"]
        yang = saved["single_yang"]
        ma520 = saved["ma520"]
        self.progress.update({
            "state": "done",
            "phase": "完成",
            "message": (
                f"EXPMA {len(expma)} 只，单阳不破 {len(yang)} 行，"
                f"520战法 {len(ma520)} 只。结果在 output/"
            ),
            "expma_count": len(expma),
            "yang_count": len(yang),
            "ma520_count": len(ma520),
            "files": saved["files"],
        })

    def busy(self) -> bool:
        return self.starting or (self.thread is not None and self.thread.is_alive())

    def start(self, raw: dict) -> str | None:
        with self.lock:
            if self.busy():
                return "已有扫描在跑"
            self.starting = True
            self.cancel = threading.Event()
            self.progress = fresh_progress()
            self.progress["state"] = "running"
            self.progress["message"] = "正在启动"
            # 扫描一开始就挂上，页面轮询才能读到正在累积的结果。
            self.runner = Runner(self.progress, self.lock, self.cancel)
            runner = self.runner

        def target() -> None:
            try:
                runner.run(raw)
            finally:
                with self.lock:
                    self.starting = False

        self.thread = threading.Thread(target=target, daemon=True)
        self.thread.start()
        return None

    def status(self) -> dict:
        with self.lock:
            return json.loads(json.dumps(self.progress, ensure_ascii=False))

    def results(self) -> dict:
        with self.lock:
            runner = self.runner
        if runner is not None:
            return runner.snapshot_results()
        return latest_saved_results()


JOB = Job()


def form_defaults() -> dict:
    return {
        "source": "baostock",
        "offline": False,
        "no_cache": False,
        "interval": 0.3,
        "limit": 0,
        "max_mktcap_yi": 300,
        "max_price": 50,
        "run_expma": True,
        "run_yang": True,
        "run_ma520": True,
        "gap_max": 2,
        "big_body": -3,
        "decline_pct": 8,
        "small_amp": 3,
        "small_chg": 2,
        "gap_entry_max": 4,
        "ema2_tol_pct": 2,
        "ema1_tol_pct": 1,
        "max_pullback": 10,
        "expma_min_rise": 20,
        "min_limit_ups": 1,
        "stage": "both",
        "body_min": 5,
        "first_vol_ratio": 1.5,
        "first_vol_max": 8,
        "consol_min": 3,
        "consol_max": 7,
        "consol_hard": 9,
        "consol_vol_ratio": 0.7,
        "break_vol_ratio": 0.8,
        "break_body_min": 3,
        "break_pct_max": 5,
        "confirm_offset": 0,
        "loose_low": False,
        "yang_min_rise": 0,
        "consol_adhesion_max": 3,
        "require_consol_adhesion": False,
        "min_score": 50,
    }


def payload_from_form(data: dict) -> dict:
    """页面用百分比和亿元，这里换成策略函数原来的单位。"""
    def num(key, default=0):
        try:
            return float(data.get(key))
        except (TypeError, ValueError):
            return default

    return {
        "source": data.get("source") or "baostock",
        "offline": bool(data.get("offline")),
        "no_cache": bool(data.get("no_cache")),
        "interval": num("interval", 0.3),
        "limit": int(num("limit", 0)),
        "max_mktcap": num("max_mktcap_yi", 300) * 10000,
        "max_price": num("max_price", 50),
        "run_expma": bool(data.get("run_expma", True)),
        "run_yang": bool(data.get("run_yang", True)),
        "run_ma520": bool(data.get("run_ma520", True)),
        "expma": {
            "ema2_tol": num("ema2_tol_pct", 2) / 100,
            "ema1_tol": num("ema1_tol_pct", 1) / 100,
            "max_pullback": int(num("max_pullback", 10)),
            "min_rise": num("expma_min_rise", 20),
            "min_limit_ups": int(num("min_limit_ups", 1)),
            "min_score": num("min_score", 50),
        },
        "yang": {
            "stage": data.get("stage") or "both",
            "body_min": num("body_min", 5),
            "first_vol_ratio": num("first_vol_ratio", 1.5),
            "first_vol_max": num("first_vol_max", 8),
            "consol_min": int(num("consol_min", 3)),
            "consol_max": int(num("consol_max", 7)),
            "consol_hard": int(num("consol_hard", 9)),
            "consol_vol_ratio": num("consol_vol_ratio", 0.7),
            "break_vol_ratio": num("break_vol_ratio", 0.8),
            "break_body_min": num("break_body_min", 3),
            "break_pct_max": num("break_pct_max", 5),
            "confirm_offset": int(num("confirm_offset", 0)),
            "loose_low": bool(data.get("loose_low")),
            "min_rise": num("yang_min_rise", 0),
            "consol_adhesion_max": num("consol_adhesion_max", 3),
            "require_consol_adhesion": bool(data.get("require_consol_adhesion")),
            "min_score": num("min_score", 50),
        },
        "ma520": {
            "gap_max": num("gap_max", 2),
            "big_body": num("big_body", -3),
            "decline_pct": num("decline_pct", 8),
            "small_amp": num("small_amp", 3),
            "small_chg": num("small_chg", 2),
            "gap_entry_max": num("gap_entry_max", 4),
            "min_score": num("min_score", 50),
        },
    }


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:
        return

    def _send(self, code: int, body: bytes, content_type: str,
              disposition: str | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if disposition:
            self.send_header("Content-Disposition", disposition)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(code, body, "application/json; charset=utf-8")

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length > 1_000_000:
            raise ValueError("请求过大")
        raw = self.rfile.read(length) if length else b"{}"
        data = json.loads(raw.decode("utf-8") or "{}")
        if not isinstance(data, dict):
            raise ValueError("请求体必须是对象")
        return data

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/api/defaults":
            self._json(200, form_defaults())
            return
        if path == "/api/status":
            self._json(200, JOB.status())
            return
        if path == "/api/results":
            self._json(200, JOB.results())
            return
        if path == "/api/file":
            name = (parse_qs(parsed.query).get("name") or [""])[0]
            if not _FILE_RE.fullmatch(name):
                self._json(404, {"error": "文件不存在"})
                return
            full = os.path.join(OUT_DIR, name)
            if not os.path.isfile(full):
                self._json(404, {"error": "文件不存在"})
                return
            mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
            with open(full, "rb") as fh:
                body = fh.read()
            self._send(200, body, mime, f'attachment; filename="{name}"')
            return
        if path == "/":
            path = "/index.html"
        rel = path.lstrip("/").replace("\\", "/")
        if ".." in rel or rel not in ("index.html", "style.css", "app.js"):
            self._json(404, {"error": "未找到"})
            return
        full = os.path.join(WEB, rel)
        mime = {
            "index.html": "text/html; charset=utf-8",
            "style.css": "text/css; charset=utf-8",
            "app.js": "text/javascript; charset=utf-8",
        }[rel]
        with open(full, "rb") as fh:
            self._send(200, fh.read(), mime)

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path == "/api/stop":
            JOB.cancel.set()
            self._json(200, {"ok": True})
            return
        if path != "/api/scan":
            self._json(404, {"error": "未找到"})
            return
        try:
            raw = payload_from_form(self._read_json())
            err = JOB.start(raw)
        except (ValueError, json.JSONDecodeError, OSError) as exc:
            self._json(400, {"error": str(exc)})
            return
        if err:
            self._json(409, {"error": err})
            return
        self._json(200, {"ok": True})


class ExclusiveServer(ThreadingHTTPServer):
    """独占端口。Windows 上默认的地址复用会让新旧两个窗口同时听 8765，扫描仍跑在旧进程里。"""

    allow_reuse_address = False

    def server_bind(self) -> None:
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def serve(port: int, open_browser: bool) -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    server = None
    bound = port
    for candidate in range(port, port + 10):
        try:
            server = ExclusiveServer(("127.0.0.1", candidate), Handler)
            bound = candidate
            break
        except OSError:
            continue
    if server is None:
        raise SystemExit(f"127.0.0.1:{port} 起的端口都占用了")
    url = f"http://127.0.0.1:{bound}/"
    print(f"胡诌复合选股已在本机打开：{url}", flush=True)
    if bound != port:
        print(f"{port} 上还有一个更早的选股窗口。这次请用 {url}", flush=True)
    print("只监听 127.0.0.1，关闭这个窗口即停止。", flush=True)
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止", flush=True)
    finally:
        server.server_close()


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description="本机复合选股页面")
    parser.add_argument("--port", type=int, default=8765, help="本机端口，默认 8765")
    parser.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")
    args = parser.parse_args()
    serve(args.port, open_browser=not args.no_browser)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
