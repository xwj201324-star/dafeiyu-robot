# -*- coding: utf-8 -*-
"""假设备：一台只实现 /api/telemetry 和 /api/wake 的「板子替身」。

为什么要有它
------------
唤醒授权这套逻辑（下发 → 等回执 → 到时收回 → 掉电复位补发）**全在电脑这边**，
板子插不插都能验。没有它的话，每次改这段代码都必须先把板子连上、烧固件、
再手动等 20 分钟看它会不会自己关——太贵了。

用它的正确姿势：先用替身把全流程跑通，等真板子回来只需要确认「固件回报的字段
名和这里一致」，不用再调逻辑。

用法
----
    python tools/fake_device.py --port 8111
    # 然后把 device.json 写成 {"host": "127.0.0.1:8111"}，重启后端

接口（和固件 V1.1 的约定一致）
------------------------------
    GET /api/telemetry          → JSON，含 wake_enabled（0/1）、wake_remain（秒）
    GET /api/wake?enabled=1&timeout=1200
                               → {"ok":true}，并让 wake_enabled 生效 timeout 秒后**自己关**
    GET /api/wake?now=1        → {"ok":true}，状态切到 Listening（模拟被叫醒）
    GET /reset                 → wake_enabled 归 0（模拟掉电复位，用来验"自动补发"）
    GET /state                 → 当前内部状态（调试用）
"""

import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

STATE = {
    "wake_enabled": 0,
    "wake_until": 0.0,        # 板子自到期（对应固件的 timeout 参数）
    "status": "Idle",
    "listening_until": 0.0,
    "volume": 60,             # 当前音量（对应固件的 output_volume）
    "boot": time.time(),
}
LOCK = threading.Lock()


def _expire() -> None:
    """板子自己倒计时：到点就关，**不依赖电脑**（这就是"双保险"的第二层）"""
    with LOCK:
        if STATE["wake_enabled"] and time.time() >= STATE["wake_until"]:
            STATE["wake_enabled"] = 0
        if STATE["listening_until"] and time.time() >= STATE["listening_until"]:
            STATE["listening_until"] = 0.0
            if STATE["status"] == "Listening":
                STATE["status"] = "Idle"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send(self, obj) -> None:
        # 紧凑格式（不带空格）：和固件里 cJSON 的输出一致，免得 PC 端的解析
        # 在"真板子能过、替身过不了"这种地方翻车
        body = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):                                # noqa: N802
        _expire()
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/api/telemetry":
            with LOCK:
                remain = max(0, int(STATE["wake_until"] - time.time())) if STATE["wake_enabled"] else 0
                self._send({
                    "uptime": int(time.time() - STATE["boot"]),
                    "status": STATE["status"],
                    "wake_enabled": STATE["wake_enabled"],
                    "wake_remain": remain,
                    "voltage": 7.4,
                    "wifi_rssi": -48,
                    "pwm_l": 0,
                    "pwm_r": 0,
                    "vol": STATE["volume"],
                })
            return
        if u.path == "/api/standby":
            with LOCK:
                # 真固件这里要做的是"中止当前聆听/说话并回 Idle"，替身只需要表现出状态变化
                STATE["status"] = "Idle"
                STATE["listening_until"] = 0.0
                self._send({"ok": True})
            return
        if u.path == "/api/wake":
            with LOCK:
                if q.get("now"):
                    STATE["status"] = "Listening"
                    STATE["listening_until"] = time.time() + 8
                else:
                    on = str(q.get("enabled", "0")) == "1"
                    STATE["wake_enabled"] = 1 if on else 0
                    STATE["wake_until"] = time.time() + int(q.get("timeout", 1200)) if on else 0.0
                self._send({"ok": True})
            return
        if u.path == "/api/volume":
            with LOCK:
                if "value" in q:
                    STATE["volume"] = max(0, min(100, int(q["value"])))
                self._send({"ok": True})
            return
        if u.path == "/reset":
            with LOCK:
                STATE["wake_enabled"] = 0
                STATE["wake_until"] = 0.0
                STATE["status"] = "Idle"
                STATE["boot"] = time.time()
                self._send({"ok": True, "reset": True})
            return
        if u.path == "/state":
            with LOCK:
                self._send(dict(STATE))
            return
        self._send({"ok": False, "error": "unknown path"})

    def log_message(self, fmt, *args):              # 静音，别刷屏
        pass


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8111)
    ap.add_argument("--host", default="127.0.0.1")
    a = ap.parse_args()
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    print("假设备已启动：http://%s:%d/api/telemetry（Ctrl+C 结束）" % (a.host, a.port))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
