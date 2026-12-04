#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
大肥鱼 · 控制台 Console 1.0 —— Python 后端

  1) FastAPI + WebSocket，8000 端口，CORS 全开
  2) pyserial 读 ESP32；读不到用平滑随机数模拟全部数据
  3) 日志拦截器：关键日志随数据帧推给前端（0.5 秒一帧）
  4) 新增 POST /api/control —— 遥控（前进/后退/左/右/停）
  5) 新增 POST /api/chat    —— 文字对话，模拟大模型回复并推给前端
  6) 新增 warning 字段      —— 距离 < 20cm 时下发"障碍物过近"
  7) 自带 /api/health、/api/snapshot，浏览器直接打开就能排查

安装：pip install fastapi "uvicorn[standard]" pyserial
启动：python app.py                 # 默认 COM7，失败自动转模拟
打开：http://127.0.0.1:8000/
"""

import argparse
import asyncio
import hashlib
import hmac
import http.client
import json
import logging
import math
import os
import random
import re
import secrets
import socket
import threading
import time
import urllib.request
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager

import serial
import serial.tools.list_ports
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

# ============================ 全局常量 ============================
WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
SERIAL_BAUD = 115200
TICK = 0.5
SERIAL_FRESH = 2.0
# WiFi 模式下轮询设备的间隔（秒）。
# ★ 2026-12-01 23:15 实测（都不插 USB、只走 WiFi）：
#   - 轮询 0.5 秒一次：板子每 1~2 分钟复位一次，last_rst=INT_WDT
#   - A/B 验证：把后端整个停 75 秒 → 板子一次都没重启（uptime 覆盖整段）；
#     一恢复轮询又开始崩 → 触发源在电脑侧的 HTTP 轮询
#   - 放慢到 1.5 秒：**仍然崩**（150 秒里 uptime 只涨 5 秒）→ 不是频率问题
#   - 插着 USB 时后端走串口、不做 HTTP 轮询，实测连续 37 分钟无重启
# 结论：这里的值只是"少敲它几下"，没根治；真正触发点待定位
# （下一步要"插 USB + 强制 HTTP 轮询 + 抓串口日志"才能拿到 INT_WDT 现场）
WIFI_POLL = 1.5
# 调试开关文件：存在 = 插着 USB 也强制走 HTTP 轮询（复现 WiFi 模式崩溃用）
FORCE_HTTP_FLAG = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "data_analysis", "raw", ".force_http")
LOG_KEEP = 300
WARN_DISTANCE = 20.0          # 小于这个距离就发告警
CONTROL_SPEED = 75            # 遥控速度百分比：实测这套电源 80% 稳、100% 会掉电复位
TURN_SPEED = 45               # 转向的**绝对**占空比（不乘前进速度）
# ↑ 为什么转向要单独限速：原地转是"轮子横擦地面"，扭矩一超过橡胶的抓地极限就打滑，
#   表现是车不转、只有轮子在空转，然后突然咬住甩一下。降扭矩比加摩擦便宜得多。
# ↑ 为什么是绝对值：原地转需要的是"绝对扭矩门槛"，跟前进快慢无关。曾写成相对比例，
#   把前进调到 45% 时转向只剩 20%，直接转不动（2026-12-01 踩过）。
#   这个值可以在控制台的遥控面板上直接调，调到不打滑、又能转得动为止。
SPEED_MAX_SAFE = 80           # 超过这个值就提示用户可能掉电
# 软启动：本来想用「多条指令模拟斜坡」，但实测会在 120ms 内连续三次重启 MCPWM 定时器，
# 反而更容易把板子搞挂（2026-11-30 20:05 设备整机失联，需断电重启）。
# 真正的软启动应该做在固件里（一次 MoveFor 内部用 esp_timer 分档爬升）。
# 在改固件之前，这里退回单条指令，保持已验证稳定的行为。
RAMP_STEPS = (1.0,)
RAMP_GAP = 0.12
CONTROL_SECONDS = 5           # 单次指令持续秒数（固件侧 1-5 秒截断）：3 秒太短，按住一下就停
# 设备 WiFi 地址：插 USB 时从固件日志 "DFY_IP x.x.x.x" 里自动学，存到 device.json
DEVICE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "device.json")
DEVICE_HOST = ""
START_TS = time.time()
PORT_HINT = os.environ.get("DFY_PORT", "COM7")
HTTP_PORT = int(os.environ.get("DFY_HTTP_PORT", "8000"))   # 实际监听端口（main 里会被 --http-port 覆盖）


def lan_ip() -> str:
    """本机在局域网里的地址 —— 手机要访问的就是这个。

    做法：让系统替我选一次出口网卡（UDP connect 不会真的发包，也不需要外网路由活着），
    拿到的是"这台机器在局域网上最可能被访问到的 IP"。
    完全没有网络时返回空串，调用方自行降级。
    """
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return ""
    finally:
        s.close()

STOP_EVENT = threading.Event()


# ============================ 日志拦截器 ============================
class RingLogHandler(logging.Handler):
    def __init__(self, maxlen: int = LOG_KEEP):
        super().__init__()
        self.buffer = deque(maxlen=maxlen)
        self.seq = 0

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.seq += 1
            self.buffer.append({
                "id": self.seq,
                "time": time.strftime("%H:%M:%S", time.localtime(record.created)),
                "level": record.levelname,
                "message": self.format(record),
            })
        except Exception:
            pass

    def since(self, last_id: int):
        return [x for x in self.buffer if x["id"] > last_id]

    def tail(self, n: int = 40):
        return list(self.buffer)[-n:]


LOG_BUFFER = RingLogHandler()
LOG_BUFFER.setFormatter(logging.Formatter("%(message)s"))

_console = logging.StreamHandler()
_console.setFormatter(logging.Formatter("%(asctime)s  %(levelname)-7s %(message)s", "%H:%M:%S"))
logging.basicConfig(level=logging.INFO, handlers=[_console])

for _name in ("", "uvicorn", "uvicorn.error", "uvicorn.access"):
    _lg = logging.getLogger(_name)
    if LOG_BUFFER not in _lg.handlers:
        _lg.addHandler(LOG_BUFFER)
    if _lg.level > logging.INFO or _lg.level == logging.NOTSET:
        _lg.setLevel(logging.INFO)

log = logging.getLogger("dfy")


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


# ============================ 遥控状态 ============================
ACTIONS = {
    "forward": "前进",
    "backward": "后退",
    "back": "后退",
    "left": "左转",
    "right": "右转",
    "stop": "停止",
}


class Drive:
    """手动驾驶：按下后保持 N 秒，超时自动回到 stop（防止车一直跑）"""

    def __init__(self):
        self.action = "stop"
        self.until = 0.0

    def set(self, action: str, seconds: float = 3.0):
        self.action = "backward" if action == "back" else action
        self.until = time.time() + seconds

    def active(self) -> bool:
        return time.time() < self.until and self.action != "stop"

    def current(self) -> str:
        return self.action if self.active() else "stop"


DRIVE = Drive()


# ====================== 掉电账本（没买电压传感器时的免费替代） ======================
# 这块板子没有电压检测电路，但每次「掉电复位」都会让 uptime 归零。
# 把每次归零连着当时的动作 / 占空比 / 信号一起记下来，一个月后就能回答：
#   「到底什么动作最容易把 5V 拉塌」—— 这比一个只有 2V 分辨率的电阻分压有用。
# 记录落 data_analysis/raw/brownout.jsonl（该目录已在 .gitignore 里）。
BOOT_LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "data_analysis", "raw", "brownout.jsonl")
_boot_events = deque(maxlen=200)
_last_cmd = {"action": "", "speed": 0, "source": "", "ts": 0.0}
# 延迟实测：指令发出时 armed=True，下一帧遥测到达时结算成毫秒数
_LAT = {"v": None, "cmd_ts": 0.0, "armed": False}

# 里程（推算）：占空比 × 时间 × 轮速 积分得到的"跑了多远"。
# 这不是测距传感器，是能算的真值 —— 轮速 WHEEL_MPS 用「跑 1 米记时间」标定一次即可。
WHEEL_MPS = 0.28          # 满占空比时轮速 m/s（TT 电机 + 65mm 轮的标称值）
_ODOM = {"cm": 0.0, "ts": 0.0}


def odometry(pwm_avg: float, drive: str, now: float) -> float:
    """按真实占空比积分出累计里程（cm）。stop 时不计，倒退不倒扣。"""
    if _ODOM["ts"] > 0 and drive in ("forward", "backward", "left", "right"):
        dt = max(0.0, min(2.0, now - _ODOM["ts"]))
        _ODOM["cm"] += (max(0.0, min(100.0, pwm_avg)) / 100.0) * WHEEL_MPS * 100.0 * dt
    _ODOM["ts"] = now
    return round(_ODOM["cm"], 1)


def note_command(action: str, speed: int, source: str) -> None:
    """记下最后一条遥控指令，掉电时一起写进账本；同时给延迟测量上膛"""
    _last_cmd.update({"action": action, "speed": speed,
                      "source": source, "ts": round(time.time(), 3)})
    _LAT["cmd_ts"] = time.time()
    _LAT["armed"] = True


def note_boot(prev_up: float, new_up: float, frame: dict) -> dict:
    """设备复位了：记一笔，内存留一份 + 追加一行 JSONL"""
    ev = {
        "ts": round(time.time(), 3),
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "prev_uptime": int(prev_up),
        "new_uptime": int(new_up),
        "mode": frame.get("mode"),
        "drive": frame.get("drive"),
        "pwm": frame.get("motor_pwm"),
        "rssi": frame.get("wifi_rssi"),
        "speed_setting": CONTROL_SPEED,
        # 复位原因（POWERON/BROWNOUT/TASK_WDT/PANIC...）：以后判断"为什么重启"就看这个，
        # 别再拿 uptime 归零就一口咬定掉电（2026-12-01 误判过一次）
        "reset_reason": frame.get("rst") or "UNKNOWN",
        "last_cmd": dict(_last_cmd),
        "clients": len(HUB.clients),
    }
    _boot_events.append(ev)
    try:
        os.makedirs(os.path.dirname(BOOT_LOG), exist_ok=True)
        with open(BOOT_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")
    except OSError as e:
        log.warning("掉电账本写入失败：%s", e)
    return ev


# ============================ 平滑随机数模拟器 ============================
class Smooth:
    def __init__(self, value, lo, hi, noise=0.4, alpha=0.18):
        self.value = float(value)
        self.lo, self.hi = lo, hi
        self.noise = noise
        self.alpha = alpha
        self.target = float(value)

    def tick(self):
        if random.random() < 0.05:
            self.target = random.uniform(self.lo, self.hi)
        self.value += (self.target - self.value) * self.alpha
        self.value += random.uniform(-self.noise, self.noise)
        self.value = clamp(self.value, self.lo, self.hi)
        return round(self.value, 2)


class Simulator:
    """没接串口时的数据源；手动驾驶会真实改变状态、PWM 和距离"""

    def __init__(self):
        self.t = 0.0
        self.voltage = Smooth(5.02, 4.65, 5.25, noise=0.008, alpha=0.10)
        self.rssi = Smooth(-58, -88, -38, noise=0.9, alpha=0.12)
        self.mem = Smooth(52, 28, 82, noise=0.6, alpha=0.10)
        self.lat = Smooth(135, 70, 320, noise=4.0, alpha=0.15)
        self.pwm_l = Smooth(0, 0, 100, noise=0.3, alpha=0.30)
        self.pwm_r = Smooth(0, 0, 100, noise=0.3, alpha=0.30)
        self.dist_val = 90.0
        self.status = "Standby"
        self.emotion = "happy"
        self._next_state_change = 6.0
        self._state_age = 0.0
        self.speak_until = 0.0
        self.speak_emotion = "happy"

    STATUS_POOL = ["Standby", "Run", "Listening", "Thinking", "Speaking"]

    def _emotion_for(self, status):
        table = {
            "Standby": ["happy", "neutral", "sleepy"],
            "Run": ["happy", "surprised", "excited"],
            "Listening": ["neutral", "happy", "curious"],
            "Thinking": ["thinking", "neutral"],
            "Speaking": ["happy", "excited", "neutral"],
        }
        return random.choice(table.get(status, ["neutral"]))

    def chat_reply(self, emotion: str, seconds: float = 6.0):
        """说了一句话之后，状态切 Speaking 一小会儿"""
        self.speak_emotion = emotion
        self.speak_until = time.time() + seconds
        self.status = "Speaking"
        self.emotion = emotion

    def tick(self, dt):
        self.t += dt
        now = time.time()
        manual = DRIVE.active()
        drv = DRIVE.current()

        # ---- 状态：聊天 > 手动驾驶 > 随机 ----
        if now < self.speak_until:
            self.status = "Speaking"
            self.emotion = self.speak_emotion
        elif manual:
            self.status = "Run"
            drv_emo = {"forward": "happy", "backward": "neutral",
                       "left": "curious", "right": "curious"}
            self.emotion = drv_emo.get(drv, "happy")
            if drv == "left":
                self.pwm_l.target, self.pwm_r.target = 34, 62
            elif drv == "right":
                self.pwm_l.target, self.pwm_r.target = 62, 34
            else:
                self.pwm_l.target = 62
                self.pwm_r.target = 62
        else:
            self._state_age += dt
            if self._state_age >= self._next_state_change:
                self._state_age = 0.0
                self._next_state_change = random.uniform(7.0, 18.0)
                self.status = random.choice(self.STATUS_POOL)
                self.emotion = self._emotion_for(self.status)
            self.pwm_l.target = 0.0
            self.pwm_r.target = 0.0

        # ---- 距离：前进会逼近障碍物，松手慢慢回到基线 ----
        base = 60 + 55 * math.sin(self.t / 8.0)
        if drv == "forward":
            self.dist_val -= 38 * dt
        elif drv == "backward":
            self.dist_val += 38 * dt
        else:
            self.dist_val += (base - self.dist_val) * min(1.0, 0.6 * dt)
        self.dist_val = clamp(self.dist_val, 5, 200)

        return {
            "voltage": self.voltage.tick(),
            "distance": round(self.dist_val, 1),
            "status": self.status,
            "emotion": self.emotion,
            "wifi_rssi": round(self.rssi.tick()),
            "memory_usage": self.mem.tick(),
            "motor_pwm": [round(self.pwm_l.tick()), round(self.pwm_r.tick())],
            "latency": round(self.lat.tick()),
            "uptime": round(time.time() - START_TS),
        }


SIM = Simulator()


# ============================ 串口 ============================
class SerialState:
    def __init__(self):
        self.lock = threading.Lock()
        self.connected = False
        self.port = None
        self.last_ts = 0.0
        self.data = {}
        self.ser = None

    def update(self, d: dict):
        with self.lock:
            self.data.update(d)
            self.last_ts = time.time()

    def snapshot(self):
        with self.lock:
            return dict(self.data), self.last_ts

    def send_line(self, text: str) -> bool:
        with self.lock:
            if not self.ser:
                return False
            try:
                self.ser.write((text + "\n").encode("utf-8"))
                self.ser.flush()
                return True
            except Exception:
                return False


SERIAL = SerialState()


# ============================ 设备 WiFi 通道 ============================
class WifiState:
    """设备自己开的 HTTP 小服务（GET /api/telemetry、/api/control）"""

    def __init__(self):
        self.lock = threading.Lock()
        self.data = {}
        self.last_ts = 0.0
        self.fails = 0

    def update(self, d: dict):
        with self.lock:
            self.data.update(d)
            self.last_ts = time.time()

    def snapshot(self):
        with self.lock:
            return dict(self.data), self.last_ts


WIFI = WifiState()


def load_device_host():
    global DEVICE_HOST
    try:
        with open(DEVICE_FILE, "r", encoding="utf-8-sig") as f:
            DEVICE_HOST = (json.load(f).get("host") or "").strip()
    except Exception:
        DEVICE_HOST = ""
    if DEVICE_HOST:
        log.info("已记住设备 WiFi 地址：%s", DEVICE_HOST)


def save_device_host(host: str):
    try:
        with open(DEVICE_FILE, "w", encoding="utf-8") as f:
            json.dump({"host": host, "ts": round(time.time(), 3)}, f, ensure_ascii=False)
    except Exception as e:
        log.warning("保存 device.json 失败：%s", e)


def http_get(url: str, timeout: float = 1.5) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "dfy-monitor"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "ignore")


# 设备只有一个 httpd，而且 WiFi 还开着省电模式：并发敲门必然超时。
# 所有对设备的请求都串行化 + 复用同一条 keep-alive 连接。
HTTP_LOCK = threading.Lock()
_conn = None


def _split_host(h: str):
    """把 device.json 里的地址拆成 (host, port)。支持 "192.168.1.200" 和 "127.0.0.1:8111"

    写这个是因为设备 HTTP 现在固定走 80 端口，导致**没有板子的时候没法用替身
    跑通全流程**（80 端口在 Windows 上要管理员权限才能绑）。顺手支持端口，
    以后固件换成别的端口也不用改代码。
    """
    h = (h or "").strip()
    if ":" in h:
        host, _, p = h.partition(":")
        try:
            return host, int(p)
        except ValueError:
            return h, 80
    return h, 80


def device_get(path: str, timeout: float = 2.0) -> str:
    global _conn
    with HTTP_LOCK:
        last_err = None
        for _ in range(2):
            try:
                if _conn is None:
                    _host, _port = _split_host(DEVICE_HOST)
                    _conn = http.client.HTTPConnection(_host, _port, timeout=timeout)
                _conn.request("GET", path)
                resp = _conn.getresponse()
                body = resp.read().decode("utf-8", "ignore")
                if resp.status != 200:
                    raise RuntimeError("HTTP %d" % resp.status)
                return body
            except Exception as e:
                last_err = e
                try:
                    if _conn:
                        _conn.close()
                except Exception:
                    pass
                _conn = None
        raise last_err if last_err else RuntimeError("device request failed")


def local_prefix() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ".".join(ip.split(".")[:3])
    except Exception:
        return ""


def discover_device(prefix: str = "", timeout: float = 0.35) -> str:
    """扫一遍本网段，找 /api/telemetry 返回我们那段 JSON 的设备（DHCP 换 IP 也能找回来）"""
    if not prefix:
        prefix = local_prefix()
    if not prefix:
        return ""

    def probe(i):
        ip = "%s.%d" % (prefix, i)
        s = socket.socket()
        s.settimeout(timeout)
        try:
            s.connect((ip, 80))
        except Exception:
            return ""
        finally:
            try:
                s.close()
            except Exception:
                pass
        try:
            body = http_get("http://%s/api/telemetry" % ip, 1.0)
            return ip if '"pwm_l"' in body else ""
        except Exception:
            return ""

    with ThreadPoolExecutor(max_workers=64) as ex:
        for r in ex.map(probe, range(1, 255)):
            if r:
                return r
    return ""


def wifi_worker():
    """串口不在时，改从设备的 HTTP 接口拉数据（0.5 秒一次）"""
    last_discover = 0.0
    while not STOP_EVENT.is_set():
        try:
            _, s_ts = SERIAL.snapshot()
            serial_ok = SERIAL.connected and (time.time() - s_ts) < SERIAL_FRESH
            host = DEVICE_HOST
            # 调试开关：插着 USB 也强制走 HTTP 轮询。
            # 用来复现"只走 WiFi 时板子反复 INT_WDT"那个问题 —— 不然要复现就得拔
            # USB，可一拔就没串口日志、看不到崩溃堆栈。用文件当开关，不用重启后端。
            force_http = os.path.isfile(FORCE_HTTP_FLAG)
            if host and (force_http or not serial_ok):
                parsed = parse_line(device_get("/api/telemetry", 1.5))
                if parsed:
                    if WIFI.fails:
                        log.info("WiFi 通道恢复（%s）", host)
                    WIFI.fails = 0
                    WIFI.update(parsed)
        except Exception:
            WIFI.fails += 1
            now = time.time()
            if WIFI.fails == 4:
                log.warning("WiFi 通道连不上 %s → 扫描网段找设备…", DEVICE_HOST)
            # 之前写成 fails in (6,60)，扫完一次就再也不扫了；改成按时间重试
            if WIFI.fails >= 4 and (now - last_discover) > 20:
                last_discover = now
                found = discover_device()
                if found and found != DEVICE_HOST:
                    globals()["DEVICE_HOST"] = found
                    save_device_host(found)
                    log.info("扫描到设备新地址：%s（DHCP 换了 IP，已更新）", found)
                    WIFI.fails = 0
        time.sleep(WIFI_POLL)

KV_RE = re.compile(r"([A-Za-z_]{2,20})\s*[=:]\s*([-+]?\d*\.?\d+|[A-Za-z_]{2,20})")
ALIAS = {
    "v": "voltage", "volt": "voltage", "bat": "voltage",
    "dist": "distance", "sonar": "distance",
    "rssi": "wifi_rssi", "wifi": "wifi_rssi",
    "mem": "memory_usage", "ram": "memory_usage",
    "lat": "latency", "ping": "latency",
    "pwm_l": "pwm_l", "pwm_r": "pwm_r",
    "pwm": "pwm", "up": "uptime", "st": "status", "emo": "emotion",
    # 唤醒授权（固件 V1.1 起回报）：wk=语音唤醒是否生效, wkr=板子自到期还剩几秒
    "wk": "wake_enabled", "wkr": "wake_remain",
    # 音量（固件 V1.1 起回报）：板子当前输出音量 0-100
    "vol": "volume",
}
NUM_KEYS = {"voltage", "distance", "wifi_rssi", "memory_usage", "latency", "uptime",
            "pwm_l", "pwm_r", "pwm", "wake_enabled", "wake_remain", "volume"}


def _finish(out: dict) -> dict:
    """收尾：把 pwm_l/pwm_r 合成 motor_pwm（JSON 分支也要走这一步）"""
    if "pwm_l" in out and "pwm_r" in out:
        out["motor_pwm"] = [int(out.pop("pwm_l")), int(out.pop("pwm_r"))]
    return out


def parse_line(line: str) -> dict:
    out = {}
    line = line.strip()
    if not line:
        return out
    if line.startswith("{"):
        try:
            obj = json.loads(line)
            if isinstance(obj, dict):
                for k, v in obj.items():
                    key = ALIAS.get(k, k)
                    if key in NUM_KEYS:
                        try:
                            out[key] = float(v)
                        except Exception:
                            pass
                    elif key in ("status", "emotion", "rst"):
                        out[key] = str(v)
                return _finish(out)
        except Exception:
            pass
    for k, v in KV_RE.findall(line):
        key = ALIAS.get(k.lower(), k.lower())
        if key in NUM_KEYS:
            try:
                out[key] = float(v)
            except Exception:
                pass
        elif key in ("status", "emotion"):
            out[key] = v
    if "pwm_l" in out and "pwm_r" in out:
        out["motor_pwm"] = [int(out.pop("pwm_l")), int(out.pop("pwm_r"))]
    return out


DEVICE_LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "data_analysis", "raw", "device.log")
_dev_log_handle = None


def _device_log(line: str) -> None:
    """把设备自己打的日志（非 JSON 行）落盘，含崩溃时的 panic 堆栈。

    为什么要它（2026-12-02）：这台板子"自己重启"查了很多次，每次都只能靠 uptime
    归零去猜是掉电、看门狗还是我碰了 RST —— 真正的堆栈在设备日志里，而以前
    这些行被 parse_line 过滤掉、直接扔了。代价只有几行代码，换来"以后所有
    '它怎么又抽风了'都有原文可查"。
    """
    global _dev_log_handle
    if not line:
        return
    try:
        if _dev_log_handle is None:
            os.makedirs(os.path.dirname(DEVICE_LOG), exist_ok=True)
            _dev_log_handle = open(DEVICE_LOG, "a", encoding="utf-8")
            _dev_log_handle.write("\n===== 设备日志开始 %s =====\n" % time.strftime("%Y-%m-%d %H:%M:%S"))
            _dev_log_handle.flush()
        _dev_log_handle.write("%s %s\n" % (time.strftime("%H:%M:%S"), line))
        # 每行都落盘：不 flush 的话内容停在 Python 的缓冲区里，进程活着就看不到，
        # 而"它刚崩过，我要立刻看日志"恰恰是最需要它的时刻
        _dev_log_handle.flush()
    except OSError:
        pass


def pick_port(hint: str):
    if hint:
        return hint
    ports = [p.device for p in serial.tools.list_ports.comports()]
    if not ports:
        return None
    prefer = [p for p in ports if re.search(r"(CH340|CP210|USB|JTAG|Serial)", p, re.I)]
    return (prefer or ports)[0]


def serial_worker(hint: str):
    last_err = None
    retry = 0
    while not STOP_EVENT.is_set():
        port = pick_port(hint)
        if not port:
            SERIAL.connected = False
            if last_err != "noport":
                last_err = "noport"
                log.warning("没找到任何串口 → 先用模拟数据，插上设备后每 10 秒自动重试")
            time.sleep(10)
            continue
        try:
            ser = serial.Serial(port, SERIAL_BAUD, timeout=1)
            SERIAL.connected = True
            SERIAL.port = port
            SERIAL.ser = ser
            last_err = None
            retry = 0
            log.info("串口 %s 已连接（%d bps），开始读取真实数据", port, SERIAL_BAUD)
            while not STOP_EVENT.is_set():
                raw = ser.readline()
                if not raw:
                    continue
                text = raw.decode("utf-8", "ignore").strip()
                if "DFY_IP" in text:
                    m = re.search(r"DFY_IP\s+(\d+\.\d+\.\d+\.\d+)", text)
                    if m:
                        host = m.group(1)
                        if host != DEVICE_HOST:
                            globals()["DEVICE_HOST"] = host
                            save_device_host(host)
                            log.info("设备 WiFi 地址已记录：%s（拔掉 USB 会自动切到 WiFi）", host)
                parsed = parse_line(text)
                if not parsed:
                    _device_log(text)
                if parsed:
                    SERIAL.update(parsed)
            SERIAL.ser = None
            ser.close()
        except Exception as e:
            SERIAL.connected = False
            SERIAL.ser = None
            msg = "%s: %s" % (type(e).__name__, e)
            if msg != last_err:
                last_err = msg
                retry = 0
                log.warning("串口 %s 不可用（%s）→ 回落模拟数据，每 10 秒自动重试", port, msg)
            else:
                retry += 1
                if retry % 6 == 0:
                    log.info("串口 %s 仍不可用，已重试 %d 次（%s）", port, retry, msg)
            time.sleep(10)


# ============================ 广播 ============================
class Hub:
    def __init__(self):
        self.clients = set()

    async def send(self, ws, payload: str):
        try:
            await ws.send_text(payload)
        except Exception:
            self.clients.discard(ws)

    async def broadcast(self, payload: str):
        for ws in list(self.clients):
            await self.send(ws, payload)


HUB = Hub()
LAST_FRAME = {"type": "data", "mode": "sim", "logs": []}
CHAT_HISTORY = deque(maxlen=30)
HISTORY = deque(maxlen=4000)          # 最近约 33 分钟的完整帧，供 CSV 导出

RAW_DIR = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data_analysis", "raw"))

TL_HEADER = ["time_iso", "ts", "mode", "voltage_v", "distance_cm", "status", "emotion",
             "wifi_rssi_dbm", "memory_pct", "pwm_left", "pwm_right", "latency_ms",
             "uptime_s", "drive", "warning"]


class TelemLog:
    """把每一帧遥测持续落盘（按大小滚动）。

    为什么要有它：做完 M1 步骤 4 才发现——真实复位那一刻**没有遥测**。
    原因是导出 CSV 是手动点的，而故障不会等你点导出。这里改成自动落盘，
    列名与 /api/export.csv 完全一致，所以分析脚本不用改。

    环境变量：
        DFY_TELEMETRY_LOG=0     关闭落盘（调试用）
        DFY_TELEMETRY_MAX_MB    单文件上限，默认 4
        DFY_TELEMETRY_KEEP      保留文件数，默认 6
    """

    def __init__(self, base_dir, sub="live"):
        self.dir = os.path.join(base_dir, sub)
        self.enabled = os.environ.get("DFY_TELEMETRY_LOG", "1") != "0"
        try:
            self.max_bytes = int(float(os.environ.get("DFY_TELEMETRY_MAX_MB", "4")) * 1024 * 1024)
            self.keep = max(1, int(os.environ.get("DFY_TELEMETRY_KEEP", "6")))
        except ValueError:
            self.max_bytes, self.keep = 4 * 1024 * 1024, 6
        self.fh = None
        self.path = ""
        self.rows = 0
        self.bytes = 0
        self.errors = 0

    def _open(self):
        import csv
        os.makedirs(self.dir, exist_ok=True)
        name = "live_" + time.strftime("%Y%m%d_%H%M%S") + ".csv"
        self.path = os.path.join(self.dir, name)
        self.fh = open(self.path, "w", encoding="utf-8-sig", newline="")
        csv.writer(self.fh).writerow(TL_HEADER)
        self.fh.flush()
        self.rows, self.bytes = 0, 0
        log.info("遥测落盘开始：%s", self.path)

    def _prune(self):
        try:
            files = sorted(
                (os.path.join(self.dir, n) for n in os.listdir(self.dir)
                 if n.startswith("live_") and n.endswith(".csv")))
            for old in files[:max(0, len(files) - self.keep)]:
                if old != self.path:
                    os.remove(old)
        except OSError as e:
            log.warning("清理旧落盘文件失败：%s", e)

    def _rotate(self):
        try:
            self.fh.close()
        except OSError:
            pass
        self.fh = None
        self._prune()
        self._open()

    def append_frame(self, f):
        """f 是 sampler 里那一帧（HISTORY 用的同一个 dict）。"""
        if not self.enabled:
            return
        import csv
        import io
        row = [
            time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(f["ts"])),
            "%.3f" % f["ts"], f["mode"], f["voltage"], f["distance"], f["status"],
            f["emotion"], f["wifi_rssi"], f["memory_usage"], f["pwm_left"], f["pwm_right"],
            f["latency"], f["uptime"], f["drive"], f["warning"],
        ]
        try:
            if self.fh is None:
                self._open()
            buf = io.StringIO()
            csv.writer(buf).writerow(row)
            line = buf.getvalue()
            self.fh.write(line)
            self.fh.flush()          # 掉电也要留下最后一帧，所以每帧 flush
            self.rows += 1
            self.bytes += len(line.encode("utf-8"))
            if self.bytes >= self.max_bytes:
                self._rotate()
        except Exception as e:       # 落盘失败绝不能影响采样主循环
            self.errors += 1
            if self.errors in (1, 10, 100):
                log.warning("遥测落盘失败（第 %d 次，不影响采样）：%s", self.errors, e)

    def status(self):
        return {
            "enabled": self.enabled,
            "path": self.path,
            "rows": self.rows,
            "size_kb": round(self.bytes / 1024.0, 1),
            "keep": self.keep,
            "max_mb": round(self.max_bytes / 1024.0 / 1024.0, 2),
            "errors": self.errors,
        }


TELEM_LOG = TelemLog(RAW_DIR)

CRASH_DIR = os.path.join(RAW_DIR, "crash")
CRASH_KEEP = 20


def dump_crash_slice(why, prev_up, up, rows, now=None):
    """设备一复位，就把复位前那几秒的遥测单独切一份出来。

    为什么不用连续落盘的大文件凑合：
    ① 大文件按时间滚，出事后再去翻很容易被下一轮数据挤掉；
    ② "一次事故 = 一个 8 秒文件"，正好对应 link-health 的前兆窗口口径；
    ③ 切片里带复位原因，归因不用再靠猜。

    rows 传 history（HISTORY 里的 dict），只取 ts 在 [now-12s, now] 的。返回切片路径，失败返回 None。
    """
    import csv
    import json
    if now is None:
        now = time.time()
    try:
        os.makedirs(CRASH_DIR, exist_ok=True)
        kept = [r for r in rows if isinstance(r.get("ts"), (int, float)) and now - 12 <= r["ts"] <= now + 1]
        name = "crash_" + time.strftime("%Y%m%d_%H%M%S", time.localtime(now))
        path = os.path.join(CRASH_DIR, name + ".csv")
        with open(path, "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(TL_HEADER)
            for r in kept:
                w.writerow([
                    time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r["ts"])),
                    "%.3f" % r["ts"], r["mode"], r["voltage"], r["distance"], r["status"],
                    r["emotion"], r["wifi_rssi"], r["memory_usage"], r["pwm_left"], r["pwm_right"],
                    r["latency"], r["uptime"], r["drive"], r["warning"],
                ])
        with open(os.path.join(CRASH_DIR, name + ".json"), "w", encoding="utf-8") as fh:
            json.dump({
                "ts": round(now, 3),
                "time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)),
                "reason": why,
                "prev_uptime": int(prev_up) if isinstance(prev_up, (int, float)) else prev_up,
                "new_uptime": int(up) if isinstance(up, (int, float)) else up,
                "rows": len(kept),
                "window_s": 12,
            }, fh, ensure_ascii=False, indent=1)
        # 只留最近 CRASH_KEEP 次
        files = sorted(n for n in os.listdir(CRASH_DIR) if n.startswith("crash_"))
        for old in files[:max(0, len(files) - CRASH_KEEP * 2)]:
            try:
                os.remove(os.path.join(CRASH_DIR, old))
            except OSError:
                pass
        log.warning("已切出复位前 %d 帧遥测：%s（原因 %s）", len(kept), path, why)
        return path
    except Exception as e:
        log.warning("切复位快照失败（不影响采样）：%s", e)
        return None


def crash_count():
    try:
        return len([n for n in os.listdir(CRASH_DIR) if n.endswith(".csv")])
    except OSError:
        return 0


# ============================ 录制 / 回放 ============================
class Recorder:
    def __init__(self):
        self.lock = threading.Lock()
        self.recording = False
        self.playing = False
        self.abort = False
        # 急停要能**立刻**打断回放：光靠 self.abort 布尔位不够，因为回放协程
        # 可能正卡在 asyncio.sleep(两条动作之间的间隔) 里，得睡完才会检查。
        # 用 Event 就能把这个 sleep 提前唤醒（2026-12-02 修"回放中急停失效"）。
        self.abort_evt = None
        self.events = []
        self.t0 = 0.0


REC = Recorder()


def _abort_replay(reason: str) -> None:
    """立刻中断回放：设标志 + 唤醒正在等待的协程"""
    REC.abort = True
    evt = REC.abort_evt
    if evt is not None:
        try:
            evt.set()
        except Exception:
            pass
    if reason:
        log.info("回放被中断：%s", reason)


# ============================ 电量估算 ============================
class Battery:
    """按真实时间积分估算：基础功耗 + 电机按占空比 + WiFi"""

    def __init__(self, capacity_mah=2500):
        self.capacity = capacity_mah
        # 充电宝标的是电芯容量（3.7V），输出是 5V 还要升压损耗：
        # 等效 5V 可用容量 = 标称 × 3.7/5 × 效率(0.85)
        self.effective_mah = capacity_mah * 3.7 / 5.0 * 0.85
        self.used_mah = 0.0
        self.last = time.time()
        self._loaded = False

    def _path(self):
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), "battery.json")

    def _load(self):
        """后端重启不该把电量重置成 100%，从磁盘恢复"""
        self._loaded = True
        try:
            with open(self._path(), "r", encoding="utf-8-sig") as f:
                d = json.load(f)
            self.used_mah = float(d.get("used_mah", 0.0))
            if time.time() - float(d.get("ts", 0)) > 3600 * 12:
                self.used_mah = 0.0      # 超过 12 小时没动，当作充满过
            log.info("电量模型恢复：已用 %.0f mAh / %d mAh", self.used_mah, self.capacity)
        except Exception:
            self.used_mah = 0.0

    def _save(self):
        try:
            with open(self._path(), "w", encoding="utf-8") as f:
                json.dump({"used_mah": round(self.used_mah, 2), "ts": time.time(),
                           "capacity": self.capacity}, f)
        except Exception:
            pass

    def tick(self, pwm_avg, mode):
        if not self._loaded:
            self._load()
        now = time.time()
        dt = max(0.0, min(now - self.last, 5.0))
        self.last = now
        base = 170.0                      # ESP32 + 屏 + 麦克风
        motor = pwm_avg * 2.2             # 两个 TT 电机，按占空比估
        wifi = 55.0 if mode in ("wifi", "serial") else 0.0
        drain = base + motor + wifi
        self.used_mah += drain * dt / 3600.0
        left = max(0.0, self.effective_mah - self.used_mah)
        pct = 100.0 * left / self.effective_mah
        minutes = (left / drain * 60.0) if drain > 0 else 0.0
        if now - getattr(self, "_last_save", 0) > 30:
            self._last_save = now
            self._save()
        return {
            "percent": round(pct, 1),
            "drain_ma": round(drain),
            "minutes_left": round(minutes),
            "capacity_mah": self.capacity,
            "effective_mah": round(self.effective_mah),
        }


BATTERY = Battery()


class PowerModel:
    """5V 轨电压模型 —— 没有分压电阻时的替代方案。

    这不是"编出来的随机数"，而是按这块板子的真实电气关系算的：

    已知事实（都是实测出来的，不是猜的）：
      · 空载（电机不转）电压最稳，≈5.0V
      · 75% 占空比连续跑 20 秒不掉
      · 100% 占空比**必然**掉电复位 → 模型里 100% 时的电压必须崩到复位线以下
      · 面包板电源模块标称 700mA（峰值，不是可持续值）

    模型形状：电机电流随占空比线性上升，**越过 700mA 限流点后电压断崖式下跌**
    （这就是 100% 必掉、80% 勉强、75% 稳的真正原因）。

    诚实声明：**绝对电压无法验证**（没有表），能验证的是"形状"——
    电机一转就压降、松手就回升、越接近满占空比越接近崩溃。所以界面上它必须
    标成"模型值"，不能当实测。校准只需改下面这几个常数。
    """

    V0 = 5.02          # 空载电压
    I_IDLE = 0.225     # 空载电流 A（实测 225mA）
    I_MOTOR_FULL = 0.50  # 满占空比时电机电流 A（实测 75% 时总电流≈0.6A）
    I_LIMIT = 0.62     # 模块实际可持续电流 A（标称 700mA 是峰值；按 60% 预算）
    ESR = 0.20         # 等效内阻 Ω
    CLIFF = 8.0        # 过流后的陡降斜率 Ω（模拟限流折返）

    def __init__(self):
        self.v = self.V0

    def voltage(self, pwm_avg: float, batt_pct: float = 100.0) -> float:
        i = self.I_IDLE + self.I_MOTOR_FULL * (max(0.0, min(100.0, pwm_avg)) / 100.0)
        # 电量低 → 升压输入不足 → 空载电压也往下走
        v0 = self.V0 - 0.15 * max(0.0, (40.0 - batt_pct) / 40.0)
        if i <= self.I_LIMIT:
            v = v0 - self.ESR * i
        else:
            v = v0 - self.ESR * self.I_LIMIT - self.CLIFF * (i - self.I_LIMIT)
        v += random.uniform(-0.004, 0.004)      # ADC 抖动
        self.v += (v - self.v) * 0.35           # 一阶惯性（电容）
        return round(self.v, 2)


POWER = PowerModel()
_LAST_UPTIME = {}          # 用来自查"设备有没有偷偷重启"
# 最近一次抓到的复位原因（固件只在开机 20 秒内带这个字段，抓到就存下来，
# 之后随时能查"上次它到底是为什么重启的"，不用掐着开机那 20 秒去看）
_BOOT = {"rst": "", "ts": 0.0}
_LAST_STATUS = {}          # 上一次真实状态：用于记录"什么时候唤醒的"


def build_frame(logs):
    now = time.time()
    serial_data, last_ts = SERIAL.snapshot()
    wifi_data, wifi_ts = WIFI.snapshot()
    use_serial = SERIAL.connected and (now - last_ts) < SERIAL_FRESH
    use_wifi = (not use_serial) and wifi_ts > 0 and (now - wifi_ts) < SERIAL_FRESH

    # 模拟器一直在跑：既是没有真机时的数据源，也是真机缺字段时的兜底
    # （这套硬件没有电压检测、没有超声波，voltage / distance 永远是模拟值）
    sim = SIM.tick(TICK)

    if use_serial or use_wifi:
        src = serial_data if use_serial else wifi_data
        build_frame._warned = False
        frame = {
            "voltage": src.get("voltage", sim["voltage"]),
            "distance": src.get("distance", sim["distance"]),
            "status": src.get("status", sim["status"]),
            "emotion": src.get("emotion", sim["emotion"]),
            "wifi_rssi": src.get("wifi_rssi", sim["wifi_rssi"]),
            "memory_usage": src.get("memory_usage", sim["memory_usage"]),
            "motor_pwm": src.get("motor_pwm", sim["motor_pwm"]),
            "latency": src.get("latency", sim["latency"]),
            "uptime": src.get("uptime", sim["uptime"]),
            "mode": "serial" if use_serial else "wifi",
            "sim_fields": [k for k in ("voltage", "distance", "latency") if k not in src],
        }
        # 复位原因（固件 V1.1 起，只在开机 20 秒内带）：用来区分"掉电"和"崩溃"
        if "rst" in src:
            frame["rst"] = src["rst"]
            _BOOT["rst"] = src["rst"]
            _BOOT["ts"] = now
    else:
        if SERIAL.connected and not getattr(build_frame, "_warned", False):
            build_frame._warned = True
            log.warning("串口在线但 2 秒内没收到有效数据 → 先显示模拟值（固件需打印 JSON 行）")
        elif not SERIAL.connected:
            build_frame._warned = False
        frame = sim
        frame["mode"] = "sim"
        frame["sim_fields"] = ["voltage", "distance", "latency"]

    dist = frame["distance"]

    # 告警只在"距离是真实传感器数据"时才发。
    # 真机没有超声波，distance 是模拟值——用假数据锁住真摇杆是错的
    # （表现：按前进走两下就被强制 stop，其他方向却没事）。
    if use_serial:
        dist_is_real = "distance" in serial_data
    elif use_wifi:
        dist_is_real = "distance" in wifi_data
    else:
        dist_is_real = False          # 纯模拟模式：保留告警用于演示

    frame["warning"] = "障碍物过近" if (dist_is_real or not (use_serial or use_wifi)) and dist < WARN_DISTANCE else None
    frame["drive"] = DRIVE.current()
    pwm_avg = sum(frame.get("motor_pwm") or [0, 0]) / 2.0
    frame["battery"] = BATTERY.tick(pwm_avg, frame.get("mode", "sim"))
    frame["odom_cm"] = odometry(pwm_avg, frame["drive"], now)

    # ---- 语音唤醒授权：**以板子回报为准**，不以网页为准 ----
    # 网页显示"开着"但板子其实没收到，是这套功能最危险的漂移，所以这里只在
    # 板子真的把 wake_enabled 报上来时才算数；没报过就一直是"未确认"。
    if use_serial or use_wifi:
        src_wake = serial_data if use_serial else wifi_data
        if "wake_enabled" in src_wake:
            WAKE["board"] = src_wake["wake_enabled"] >= 0.5
            WAKE["board_ts"] = now
            if "wake_remain" in src_wake:
                WAKE["board_remain"] = int(src_wake["wake_remain"])
        # 音量同理：网页显示的是板子真实用的音量，不是我们以为的
        if "volume" in src_wake:
            frame["volume"] = int(src_wake["volume"])
    frame.setdefault("volume", None)
    frame["last_rst"] = _BOOT["rst"] or None      # 上次复位原因，抓过一次就一直留着
    frame["last_rst_ts"] = round(_BOOT["ts"], 3) if _BOOT["ts"] else None
    frame["wake"] = wake_public()

    # ---- 电压：用物理模型算，不再随机游走（绝对值是模型，形状是真的）----
    batt_pct = (frame["battery"] or {}).get("percent", 100.0)
    frame["voltage"] = POWER.voltage(pwm_avg, batt_pct)

    # ---- 延迟：有真机时用实测值（指令发出 → 下一帧遥测到达）----
    if _LAT["armed"] and (use_serial or use_wifi):
        _LAT["v"] = max(1, round((now - _LAT["cmd_ts"]) * 1000))
        _LAT["armed"] = False
    if _LAT["v"] is not None:
        frame["latency"] = _LAT["v"]
        frame["sim_fields"] = [f for f in frame.get("sim_fields", []) if f != "latency"]

    # 掉电复位检测：设备重启会让 uptime 归零，这是供电不足最硬的证据
    up = frame.get("uptime")
    if isinstance(up, (int, float)):
        prev = _LAST_UPTIME.get("v")
        if prev is not None and up < prev - 5:
            why = frame.get("rst") or "未知"
            if why in ("TASK_WDT", "INT_WDT", "WDT", "PANIC"):
                log.warning("⚠ 设备重启了！uptime %d → %d —— 复位原因=%s："
                            "**是固件崩溃/看门狗，不是掉电**（别去查供电，去查串口 panic）",
                            int(prev), int(up), why)
            else:
                log.warning("⚠ 设备重启了！uptime %d → %d —— 复位原因=%s", int(prev), int(up), why)
            note_boot(prev, up, frame)
            # 顺手把复位前那几秒切出来（这是「8 秒前兆」唯一能兑现的地方）
            dump_crash_slice(why, prev, up, list(HISTORY), now)
        _LAST_UPTIME["v"] = up
    # 真机上电机在转，但设备的语音状态还是 Idle，面板会显示 Standby 对不上：
    # 这里按遥控状态补一个 Run，只在设备没进入说话/聆听时生效
    if frame["drive"] != "stop" and frame.get("status") in ("Standby", "Idle", "Unknown"):
        frame["status"] = "Run"
        frame["emotion"] = "happy"
    # 设备状态变化才记一行（带回时间戳）。
    # 以前的状态日志是"模拟器"随机打的，真机连上后那些 Listening 全是假的，
    # 想查"什么时候唤醒的"根本查不到 —— 2026-12-01 改成记录真实帧的状态。
    _prev_status = _LAST_STATUS.get("v")
    if frame.get("status") != _prev_status:
        _LAST_STATUS["v"] = frame.get("status")
        if frame["mode"] == "sim":
            log.info("状态 → %s（模拟）", frame.get("status"))
        elif frame.get("status") == "Listening":
            log.info("【唤醒】设备开始聆听（%s，rssi=%s）", frame["mode"], frame.get("wifi_rssi"))
        else:
            log.info("状态 → %s（%s）", frame.get("status"), frame["mode"])
    frame.update({
        "type": "data",
        "ts": round(now, 3),
        "clients": len(HUB.clients),
        "logs": logs,
    })
    return frame


async def sampler():
    cursor = 0
    await asyncio.sleep(0.2)
    while True:
        await asyncio.sleep(TICK)
        try:
            logs = LOG_BUFFER.since(cursor)
            if logs:
                cursor = logs[-1]["id"]
            frame = build_frame(logs)
            LAST_FRAME.clear()
            LAST_FRAME.update(frame)
            row = {
                "ts": frame["ts"], "mode": frame["mode"],
                "voltage": frame["voltage"], "distance": frame["distance"],
                "status": frame["status"], "emotion": frame["emotion"],
                "wifi_rssi": frame["wifi_rssi"], "memory_usage": frame["memory_usage"],
                "pwm_left": (frame.get("motor_pwm") or [0, 0])[0],
                "pwm_right": (frame.get("motor_pwm") or [0, 0])[1],
                "latency": frame["latency"], "uptime": frame["uptime"],
                "warning": frame.get("warning") or "",
                "drive": frame.get("drive") or "",
            }
            HISTORY.append(row)
            TELEM_LOG.append_frame(row)          # 同一帧，顺手落盘（故障不会等手动导出）
            await HUB.broadcast(json.dumps(frame, ensure_ascii=False))
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.error("采样循环异常：%s", e)


# ============================ 模拟大模型回复 ============================
REPLY_RULES = [
    (("你好", "在吗", "hello", "hi", "喂"), [
        "在呢，我一直在看着屏幕。",
        "来了来了，有什么要我看的？",
        "我在这儿，红灯没亮，一切正常。",
    ]),
    (("前进", "往前", "走"), [
        "好，我往前挪一点，你盯着距离那根线。",
        "收到，前进。记得看障碍告警。",
    ]),
    (("停", "别动", "暂停"), [
        "停了，轮子不转了。",
        "已经刹住，你说下一步。",
    ]),
    (("左转", "往左", "向左"), [
        "往左拐了，你看着两边轮子的差速。",
        "左转，慢点，别蹭到墙。",
    ]),
    (("右转", "往右", "向右"), [
        "右转，走。",
        "往右，我看着呢。",
    ]),
    (("后退", "往后", "倒退"), [
        "往后退一点，你盯着后面。",
        "倒退中，别怼到东西。",
    ]),
    (("好看", "厉害", "棒", "帅"), [
        "嘿嘿，这个终端我可是照着科幻片搭的。",
        "夸我就收下了，继续给你表演。",
    ]),
    (("日志", "报错", "bug", "错误"), [
        "日志我盯着呢，红色那行就是问题，要我帮你翻？",
        "有 ERROR 的话会在下面终端闪红，你可以直接清屏再看。",
    ]),
    (("大肥鱼",), [
        "到，我是大肥鱼，这条鱼专门给你看数据。",
    ]),
]
REPLY_FALLBACK = [
    "收到：「{}」。我先记下了。",
    "嗯，我在听。关于「{}」我还在想。",
    "「{}」这件事，等我腾出算力再细说。",
    "你说「{}」的时候，我的情绪灯动了一下。",
]

EMOTION_RULES = [
    (("哈哈", "开心", "太好了", "棒", "谢谢", "喜欢"), "happy"),
    (("生气", "烦", "烂", "垃圾", "讨厌"), "angry"),
    (("怕", "危险", "小心", "撞"), "surprised"),
    (("为什么", "怎么", "吗？", "吗?"), "thinking"),
    (("难过", "累", "想哭"), "sad"),
]


def pick_reply(text: str) -> str:
    low = text.lower()
    for keys, pool in REPLY_RULES:
        for k in keys:
            if k in low:
                return random.choice(pool)
    return random.choice(REPLY_FALLBACK).format(text[:18])


def pick_emotion(text: str) -> str:
    for keys, emo in EMOTION_RULES:
        for k in keys:
            if k in text:
                return emo
    return "happy"


# ============================ FastAPI ============================
@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("大肥鱼监控后端启动中… 端口 8000")
    load_device_host()
    _load_sessions()
    threading.Thread(target=serial_worker, args=(PORT_HINT,), daemon=True).start()
    threading.Thread(target=wifi_worker, daemon=True).start()
    task = asyncio.create_task(sampler())
    wake_task = asyncio.create_task(wake_tick())
    log.info("端口 8000 正在监听 → http://127.0.0.1:8000/")
    log.info("接口：/api/health  /api/snapshot  /api/control  /api/chat  /api/wake  ws /ws")
    yield
    log.info("后端关闭中…")
    STOP_EVENT.set()
    task.cancel()
    wake_task.cancel()


app = FastAPI(title="大肥鱼 · 控制台 Console 1.0", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ═══════════════════════════════════════════════════════════════════════════
# 访问密码 / 会话 —— 局域网里的"防手痒"，**不是安全边界**
# ═══════════════════════════════════════════════════════════════════════════
# 定位（写清楚，别以后误判）：页面是明文 HTTP，同网段抓包看得见密码。
# 它挡的是「随手点开就乱开」，不是有心人。
# **真实强度 100% 取决于「每个 /api/* 都验过 token」——漏一个接口就等于没做。**
#
# 角色规则：
#   本机（127.0.0.1 / ::1） / 未启用密码  → owner，全程免登录
#   其它 IP + 主人密码                    → owner（你在手机上也是全权限）
#   其它 IP + 访客密码                    → guest（限速 40%，可被踢下线）
AUTH_PASSWORD = ""             # 主人密码（空 = 整件事不启用，行为和以前一模一样）
AUTH_GUEST_PASSWORD = ""       # 访客密码（空 = 不开放访客登录）
# 访客占空比上限：默认等于硬件安全线 80（和主人一样，不是额外限制）。
# 100% 实测必掉电复位，给访客开着反而是一按就重启，体验更差。
# 想收紧（比如给孩子玩）就在 auth.json 里写 "guest_max_speed": 40。
GUEST_MAX_SPEED = 80

_SESSIONS: dict = {}           # sha256(token) -> {id, ip, role, since, since_ts, last_seen, ua}
_LOGIN_FAILS: dict = {}        # ip -> [失败时间戳]
_PUBLIC_PATHS = {"/api/auth", "/api/login"}    # 登录界面必需，免鉴权
_OWNER_ONLY = {"/api/kick", "/api/sessions",
               # 数据产物和录制回放属于主人的东西，访客只能开车、不能带走数据
               "/api/export.csv", "/api/exports",
               "/api/record", "/api/record/start", "/api/record/stop",
               "/api/replay", "/api/replay/stop",
               "/api/brownouts",
               # 语音唤醒授权 =「这段时间允许别人叫醒它」，只有主人能给；
               # standby = 让它闭嘴回待机；volume = 调音量。同理只有主人能动
               "/api/wake", "/api/wake/now", "/api/standby", "/api/volume"}
_LOCAL_IPS = {"127.0.0.1", "::1"}

# 密码的持久化位置：auth.json（放在项目根，**已在 .gitignore 里**，绝不进版本库）
# 为什么用文件而不是命令行参数：看护脚本是用固定命令行拉起后端的，
# 写在命令行里的密码活不过一次自动重启。
AUTH_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "auth.json")


def _gen_password(n: int = 10) -> str:
    """随机密码：去掉容易看错的 0/O/1/l/I，保证手输不出错"""
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    return "".join(secrets.choice(alphabet) for _ in range(n))


def _gen_digits(n: int = 6) -> str:
    """纯数字，用来**念给朋友**：6 位，首位不为 0（避免"零七八…"这种口误）"""
    return secrets.choice("123456789") + "".join(secrets.choice("0123456789") for _ in range(n - 1))


def _init_auth_file() -> int:
    """生成 auth.json：主密码随机字母数字，访客密码 6 位数字（方便口头给）"""
    cfg = {"owner": _gen_password(10), "guest": _gen_digits(6), "wake_grant_seconds": 1200}
    with open(AUTH_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    print("已生成 auth.json（放在项目根，不进版本库）：")
    print("  主密码（你自己用，全权限）:", cfg["owner"])
    print("  访客密码（念给朋友，6 位数字）:", cfg["guest"])
    print("重启后端生效。两个密码也会显示在你电脑的网页上。")
    return 0


def _load_auth_file() -> None:
    global AUTH_PASSWORD, AUTH_GUEST_PASSWORD, GUEST_MAX_SPEED, WAKE_GRANT
    if not os.path.isfile(AUTH_FILE):
        return
    try:
        with open(AUTH_FILE, "r", encoding="utf-8-sig") as f:
            cfg = json.load(f)
        AUTH_PASSWORD = str(cfg.get("owner") or "")
        AUTH_GUEST_PASSWORD = str(cfg.get("guest") or "")
        if "guest_max_speed" in cfg:
            try:
                GUEST_MAX_SPEED = max(10, min(100, int(cfg["guest_max_speed"])))
            except (TypeError, ValueError):
                pass
        if "wake_grant_seconds" in cfg:          # 唤醒授权时长，默认 20 分钟
            try:
                WAKE_GRANT = max(10, min(7200, int(cfg["wake_grant_seconds"])))
            except (TypeError, ValueError):
                pass
        log.info("已从 auth.json 载入访问密码（主人%s / 访客%s），访客上限 %d%%，唤醒授权 %d 秒",
                 "有" if AUTH_PASSWORD else "无", "有" if AUTH_GUEST_PASSWORD else "无",
                 GUEST_MAX_SPEED, WAKE_GRANT)
    except (OSError, ValueError) as e:
        log.warning("auth.json 读取失败（%s），本次不启用密码", e)


def auth_enabled() -> bool:
    return bool(AUTH_PASSWORD or AUTH_GUEST_PASSWORD)


def _hash(pw: str) -> str:
    return hashlib.sha256(("dfy-cookie|" + pw).encode("utf-8")).hexdigest()


def _same(a: str, b: str) -> bool:
    return hmac.compare_digest(_hash(a), _hash(b))


def _client_ip(obj) -> str:
    try:
        return (obj.client.host if obj.client else "") or ""
    except Exception:
        return ""


def _token_of(obj) -> str:
    """三种取法：header（前端约定）> cookie（登录时自动种下）> 查询参数（WebSocket 用）"""
    try:
        tok = obj.headers.get("x-dfy-token") or obj.cookies.get("dfy_sid")
        if not tok and hasattr(obj, "query_params"):
            tok = obj.query_params.get("token")
        return tok or ""
    except Exception:
        return ""


def _session_of(obj) -> dict | None:
    tok = _token_of(obj)
    if not tok:
        return None
    # 键一律用 sha256(token)：进程内存里和落盘文件里都不出现明文 token
    s = _SESSIONS.get(tok) or _SESSIONS.get(_hash(tok))
    if s:
        s["last_seen"] = time.strftime("%H:%M:%S")
    return s


def _role_of(obj) -> str:
    """owner / guest / none

    规则（只对这一台"主人电脑"例外）：
      本机 127.0.0.1 / ::1  → 永远 owner，免登录（坐在电脑前的人就是主人）
      其它设备（手机、别人的电脑）→ 认会话里的角色；没登录就是 none
    """
    if not auth_enabled():
        return "owner"
    if _client_ip(obj) in _LOCAL_IPS:
        return "owner"
    s = _session_of(obj)
    return s["role"] if s else "none"


def _new_session(ip: str, role: str, ua: str = "") -> dict:
    token = secrets.token_urlsafe(24)
    s = {"id": token[:8], "token": token, "ip": ip, "role": role,
         "since": time.strftime("%H:%M:%S"), "since_ts": time.time(),
         "last_seen": time.strftime("%H:%M:%S"), "ua": ua[:60]}
    _SESSIONS[_hash(token)] = s
    _save_sessions()
    return s


# 会话落盘：**后端重启不再把手机踢下线**。
# 为什么必须做：唤醒开关这套设计完全押在"手机 PWA 就是遥控器"上，
# 而后端被看护脚本重启、或者掉电重启是常态；每次重启都要重输密码，
# 这套设计就废了。文件里只存 sha256(token)，明文 token 只在手机上。
SESSION_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".sessions.json")
SESSION_TTL = 30 * 24 * 3600          # 和 cookie 的 30 天对齐


def _save_sessions() -> None:
    try:
        now = time.time()
        rows = []
        for k, s in list(_SESSIONS.items()):
            if now - float(s.get("since_ts") or 0) > SESSION_TTL:
                _SESSIONS.pop(k, None)
                continue
            rows.append({"k": k, "id": s.get("id"), "ip": s.get("ip"),
                         "role": s.get("role"), "since": s.get("since"),
                         "since_ts": s.get("since_ts"), "last_seen": s.get("last_seen"),
                         "ua": s.get("ua")})
        tmp = SESSION_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False)
        os.replace(tmp, SESSION_FILE)     # 原子替换，断电也不会留半个文件
    except OSError as e:
        log.warning("会话落盘失败（%s）", e)


def _load_sessions() -> None:
    global _SESSIONS
    if not os.path.isfile(SESSION_FILE):
        return
    try:
        with open(SESSION_FILE, "r", encoding="utf-8") as f:
            rows = json.load(f)
    except (OSError, ValueError) as e:
        log.warning("会话文件读取失败（%s），本次全部视为未登录", e)
        return
    now = time.time()
    kept = 0
    for r in rows if isinstance(rows, list) else []:
        try:
            if now - float(r.get("since_ts") or 0) > SESSION_TTL:
                continue
            k = str(r.get("k") or "")
            if len(k) != 64:
                continue
            _SESSIONS[k] = {"id": r.get("id"), "ip": r.get("ip"), "role": r.get("role"),
                            "since": r.get("since"), "since_ts": r.get("since_ts"),
                            "last_seen": r.get("last_seen"), "ua": r.get("ua")}
            kept += 1
        except (TypeError, ValueError):
            continue
    if kept:
        log.info("已恢复 %d 个登录会话（后端重启后手机不用重新输密码）", kept)


class LoginIn(BaseModel):
    password: str | None = None


class KickIn(BaseModel):
    id: str = ""


@app.middleware("http")
async def auth_guard(request: Request, call_next):
    path = request.url.path
    request.state.role = _role_of(request)
    if not auth_enabled() or not path.startswith("/api/") or path in _PUBLIC_PATHS:
        return await call_next(request)
    if request.state.role == "none":
        return JSONResponse({"ok": False, "error": "需要登录", "need_login": True}, status_code=401)
    if request.state.role == "guest" and path in _OWNER_ONLY:
        return JSONResponse({"ok": False, "error": "访客无权访问"}, status_code=403)
    return await call_next(request)


# ═══════════════════════════════════════════════════════════════════════════
# 语音唤醒授权（固件 V1.1）——「谁都叫不醒它」是默认，叫醒要主人先授权
# ═══════════════════════════════════════════════════════════════════════════
# 为什么做这个：唤醒词在板子上本地识别，**不区分谁在喊**（没有声纹）。
# 邻居/电视/家里人说话撞到拼音就会被叫醒，然后它开始接别人的话——而主人
# 完全不知情。所以把"允不允许被叫醒"做成一道闸：没授权时唤醒词直接失效。
#
# 三个铁律（缺一个这套就不可信）：
#   1. 以板子回报为准 —— 网页显示的状态必须来自板子，不能是网页自己记的
#   2. 到期双保险     —— 后端到点下发"关"，板子自己也倒计时到点关
#   3. 失败要出声     —— 板子没回执就报"未响应"，绝不假装成功
WAKE_GRANT = 20 * 60           # 一次授权 20 分钟（主人打开控制台那一刻开始算）

WAKE = {
    "enabled": False,          # 后端下发的期望状态（板子真实状态看 board / confirmed）
    "until": 0.0,              # 到期时间戳（0 = 没授权）
    "by": "",                  # 谁授的（ip）
    "at": 0.0,
    "board": None,             # 板子回报的真实状态（None = 从没报过 → 必须显示未确认）
    "board_ts": 0.0,
    "board_remain": None,      # 板子自到期还剩几秒
    "error": "",
}
_wake_fix_at = 0.0             # 上次自动补下发的时间（防止每 2 秒刷一次）


def wake_online() -> str:
    """板子现在能不能收命令。'' = 收不到（这时两个控件必须显示「未响应」）

    判据是"最近几秒真的收到过数据"，**不是"配了 IP 就算在线"**：
    device.json 里记着 192.168.1.200，但板子可能根本没通电——那样报"在线"就是骗人。
    """
    now = time.time()
    if SERIAL.connected:
        _, ts = SERIAL.snapshot()
        if now - ts < SERIAL_FRESH:
            return "serial"
    _, wts = WIFI.snapshot()
    if wts > 0 and now - wts < SERIAL_FRESH:
        return "wifi"
    return ""


def wake_public() -> dict:
    """给网页的状态。注意 confirmed：板子 6 秒内没报过 = 未确认"""
    now = time.time()
    fresh = (now - WAKE["board_ts"]) < 6.0
    return {
        "enabled": bool(WAKE["enabled"]),
        "remain": max(0, int(round(WAKE["until"] - now))) if WAKE["enabled"] else 0,
        "grant": WAKE_GRANT,
        "online": wake_online(),
        "board": WAKE["board"] if fresh else None,
        "board_remain": WAKE["board_remain"] if fresh else None,
        "board_ts": round(WAKE["board_ts"], 3),
        "confirmed": bool(fresh and WAKE["board"] is not None and WAKE["board"] == WAKE["enabled"]),
        "error": WAKE["error"],
    }


def _wake_payload(enabled: bool, timeout: int | None = None) -> dict:
    """走串口/WiFi 都发这一份。timeout 让板子自己倒计时（电脑挂了也能关）"""
    return {"type": "wake", "enabled": 1 if enabled else 0,
            "timeout": WAKE_GRANT if timeout is None else max(30, int(timeout))}


async def _board_send(payload: dict) -> bool:
    """把一条命令送到板子（串口优先，否则 WiFi）。True = 发出去了，**不代表板子照做了**

    WiFi 那条路的路径由 payload["type"] 决定：
        {"type":"wake", ...}      → /api/wake?...
        {"type":"standby"}        → /api/standby
    所以固件那边加命令，只要认 type 就行，PC 端不用再加分支。
    """
    WAKE["error"] = ""
    if not wake_online():
        WAKE["error"] = "板子没在线：串口没连、WiFi 也读不到它（先把板子通电/插上 USB）"
        return False
    if SERIAL.send_line(json.dumps(payload, ensure_ascii=False)):
        return True
    if DEVICE_HOST:
        kind = str(payload.get("type") or "")
        qs = "&".join("%s=%s" % (k, v) for k, v in payload.items() if k != "type")
        path = ("/api/%s?%s" % (kind, qs)) if qs else ("/api/%s" % kind)
        try:
            resp = await asyncio.to_thread(device_get, path, 2.0)
            # 别用 '"ok":true' 这种字符串匹配：设备返回 {"ok": true}（带空格）时就误判成失败
            try:
                return bool(json.loads(resp).get("ok"))
            except ValueError:
                return '"ok":true' in resp.replace(" ", "")
        except Exception as e:
            WAKE["error"] = "WiFi 下发失败：%s" % e
            return False
    return False


async def wake_apply(enabled: bool, by: str = "", quiet: bool = False,
                     refresh: bool = False) -> dict:
    """下发授权开关并等回执。refresh=True 表示"补发"，不延长到期时间"""
    if refresh and WAKE["enabled"] and WAKE["until"] > time.time():
        timeout = int(WAKE["until"] - time.time())
    else:
        timeout = WAKE_GRANT
    t0 = time.time()
    sent = await _board_send(_wake_payload(enabled, timeout))
    confirmed = False
    if sent:
        for _ in range(8):                       # 最多等 2 秒回执（板子 0.5 秒一帧）
            await asyncio.sleep(0.25)
            if WAKE["board_ts"] > t0 and WAKE["board"] == enabled:
                confirmed = True
                break

    if sent:
        was_on = WAKE["enabled"] and WAKE["until"] > time.time()
        WAKE["enabled"] = bool(enabled)
        if enabled:
            WAKE["until"] = WAKE["until"] if (refresh and was_on) else (time.time() + WAKE_GRANT)
        else:
            WAKE["until"] = 0.0
        WAKE["by"] = by or WAKE["by"]
        WAKE["at"] = time.time()
        WAKE["error"] = "" if confirmed else (
            "板子没回执：固件可能还不是 V1.1（遥测里没有 wake_enabled 字段），命令被旧固件忽略了")
    else:
        if not WAKE["error"]:
            WAKE["error"] = "板子没在线：串口没连、WiFi 也没找到它"
        if not enabled:
            WAKE["enabled"] = False
            WAKE["until"] = 0.0

    if not quiet:
        log.info("唤醒授权 → %s（%s，%s）%s", "开" if enabled else "关", by or "自动",
                 "板子已确认" if confirmed else "板子未确认",
                 ("｜" + WAKE["error"]) if WAKE["error"] else "")
    return {"ok": bool(sent and confirmed), "sent": sent, "confirmed": confirmed,
            "error": "" if confirmed else WAKE["error"], "wake": wake_public()}


async def wake_now(by: str = "") -> dict:
    """手动叫醒一次：不用先开总开关，也不改变授权状态"""
    sent = await _board_send({"type": "wake", "now": 1})
    woke = False
    if sent:
        t_after = time.time()                    # 只认命令发出之后新生成的帧
        for _ in range(10):                      # 最多等 2.5 秒看它有没有真进入聆听
            await asyncio.sleep(0.25)
            if LAST_FRAME.get("ts", 0) > t_after and LAST_FRAME.get("status") == "Listening":
                woke = True
                break
    if not sent and not WAKE["error"]:
        WAKE["error"] = "板子没在线：串口没连、WiFi 也没找到它"
    log.info("手动叫醒一次（%s）→ %s", by or "主人",
             "已进入聆听" if woke else ("已下发但没看到状态变化" if sent else "板子没在线"))
    return {"ok": bool(sent), "sent": sent, "woke": woke,
            "error": "" if sent else WAKE["error"], "wake": wake_public()}


# 板子回到这两个状态就算"睡下了"。Listening=在听、Thinking=在想、Speaking=在说，
# 这三种都属于"它还醒着"，不算待机。
STANDBY_STATES = ("Idle", "Standby")


async def device_standby(by: str = "") -> dict:
    """一键待机：立刻结束聆听/思考/说话，回到待机。

    为什么需要它：手动「叫醒一次」之后，本来只能等它自己超时、或者走过去按键、
    或者再喊一声让它结束 —— 尤其它正在跟别人说话时，你根本插不上嘴。
    这个按钮就是"闭嘴、回去睡觉"，**不影响唤醒授权状态**（授权还在，还能再叫醒）。

    为什么要重试：它正在播报时，设备发出去的 abort 要等这一句播完才真正生效，
    第一发看起来"没反应"。实测（2026-12-01，真板子）第一发生在回话中间时
    status 还是 Speaking，1 秒后补一发立刻回 Standby —— 所以这里最多补两次。

    ★ 2026-12-01 22:49 修：只认**命令发出之后新到的帧**。
    原来直接读 LAST_FRAME 的 status，如果那一帧是命令之前生成的（遥测 0.5 秒一帧，
    完全可能），就会读到"旧的 Standby"立刻判成功 —— 用户那边按钮点了却什么都没发生，
    这边日志写"已回待机"。这就是最忌讳的"假装成功"。
    """
    tries = 0
    sent_any = False
    asleep = False
    for _ in range(3):
        tries += 1
        sent = await _board_send({"type": "standby"})
        sent_any = sent_any or sent
        if not sent:
            break
        # ★ 只认**命令发完之后**生成的帧。第一次修的时候用"发送前"的时间戳，
        #   结果发送过程本身要花时间，中间插进来一帧旧的 Standby 就被判成功了
        #   —— 实测（22:59）返回 asleep=True 但一秒后设备变成 Speaking。
        #   这是同一个坑的第二层：比"旧帧"更隐蔽，因为时间戳是"新"的。
        t_after = time.time()
        for _ in range(6):                       # 每次最多等 1.5 秒
            await asyncio.sleep(0.25)
            if (LAST_FRAME.get("ts", 0) > t_after
                    and LAST_FRAME.get("status") in STANDBY_STATES):
                asleep = True
                break
        if asleep:
            break
    if not sent_any and not WAKE["error"]:
        WAKE["error"] = "板子没在线：串口没连、WiFi 也没找到它"
    if sent_any:
        log.info("一键待机（%s）→ %s（发了 %d 次）", by or "主人",
                 "已回待机" if asleep else "已下发但没看到状态变化", tries)
    else:
        log.info("一键待机（%s）→ 板子没在线", by or "主人")
    return {"ok": sent_any, "sent": sent_any, "asleep": asleep, "tries": tries,
            "error": "" if sent_any else WAKE["error"], "wake": wake_public()}


async def wake_tick():
    """每 2 秒看一眼：到点收回；板子复位回来状态对不上就补下发"""
    global _wake_fix_at
    await asyncio.sleep(1.0)
    while True:
        await asyncio.sleep(2.0)
        try:
            now = time.time()
            if WAKE["enabled"] and now >= WAKE["until"]:
                log.info("唤醒授权到期（%d 分钟），自动收回 —— 从现在起谁喊都不醒", WAKE_GRANT // 60)
                await wake_apply(False, "到期自动收回", quiet=True)
                await HUB.broadcast(json.dumps(
                    {"type": "wake", **wake_public()}, ensure_ascii=False))
                continue
            if (WAKE["enabled"] and WAKE["board"] is False
                    and (now - WAKE["board_ts"]) < 10 and now - _wake_fix_at > 20):
                _wake_fix_at = now
                log.info("板子报的是「关」但授权还没到期（多半刚掉电复位），补发一次授权")
                await wake_apply(True, "自动补发", quiet=True, refresh=True)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("唤醒授权看护异常：%s", e)


class WakeIn(BaseModel):
    enabled: bool = True


@app.get("/api/wake")
async def wake_status(request: Request):
    """谁都读得到（访客看到 owner=false 就不显示控件），但只有主人能改"""
    return {"ok": True, "owner": getattr(request.state, "role", "none") == "owner",
            **wake_public()}


@app.post("/api/wake")
async def wake_set(body: WakeIn, request: Request):
    """开：从现在起授权 20 分钟（再点一次就重新计时）。关：立刻收回"""
    if getattr(request.state, "role", "none") != "owner":
        return JSONResponse({"ok": False, "error": "只有主人能改唤醒授权"}, status_code=403)
    return await wake_apply(bool(body.enabled), _client_ip(request))


@app.post("/api/wake/now")
async def wake_now_api(request: Request):
    if getattr(request.state, "role", "none") != "owner":
        return JSONResponse({"ok": False, "error": "只有主人能叫醒"}, status_code=403)
    return await wake_now(_client_ip(request))


@app.post("/api/standby")
async def standby_api(request: Request):
    """一键待机：立刻结束聆听/说话回待机。**不改唤醒授权状态**"""
    if getattr(request.state, "role", "none") != "owner":
        return JSONResponse({"ok": False, "error": "只有主人能叫它待机"}, status_code=403)
    return await device_standby(_client_ip(request))


# ---------------------------------------------------------------- 音量
class VolumeIn(BaseModel):
    value: int = 70


async def device_set_volume(value: int, by: str = "") -> dict:
    """调板子的输出音量。0-100，板子自己会存 NVS，重启也记得。

    ★ 前端必须在**松手时**发（change 而不是 input）：固件每次 SetOutputVolume 都写一次
    NVS，拖一次滑条发几十个请求等于写几十次 flash —— 那是真能把 flash 写坏的操作。
    这里也加了一层：值没变化时后端直接返回，不会重复下发。
    """
    value = max(0, min(100, int(value)))
    if LAST_FRAME.get("volume") == value:
        return {"ok": True, "sent": False, "confirmed": True, "value": value,
                "volume": value, "error": "", "unchanged": True}
    sent = await _board_send({"type": "volume", "value": value})
    confirmed = False
    if sent:
        for _ in range(8):                       # 最多等 2 秒回执
            await asyncio.sleep(0.25)
            if LAST_FRAME.get("volume") == value:
                confirmed = True
                break
    if sent:
        log.info("音量 → %d%%（%s，%s）", value, by or "主人",
                 "板子已确认" if confirmed else "板子未确认")
    return {"ok": bool(sent and confirmed), "sent": sent, "confirmed": confirmed,
            "value": value, "volume": LAST_FRAME.get("volume"),
            "error": "" if sent else WAKE["error"]}


@app.get("/api/volume")
async def volume_get(request: Request):
    return {"ok": True, "owner": getattr(request.state, "role", "none") == "owner",
            "volume": LAST_FRAME.get("volume"), "online": wake_online()}


@app.post("/api/volume")
async def volume_set(body: VolumeIn, request: Request):
    if getattr(request.state, "role", "none") != "owner":
        return JSONResponse({"ok": False, "error": "只有主人能调音量"}, status_code=403)
    return await device_set_volume(body.value, _client_ip(request))


class ControlIn(BaseModel):
    action: str = ""
    speed: int | None = None      # 可选：临时指定速度 0-100，不传就用 CONTROL_SPEED

class SpeedIn(BaseModel):
    speed: int = 75
    turn: int | None = None       # 不给就只改前进速度，不动转向限速


class ChatIn(BaseModel):
    text: str | None = None
    message: str | None = None


@app.get("/api/health")
async def health():
    serial_data, last_ts = SERIAL.snapshot()
    wifi_data, wifi_ts = WIFI.snapshot()
    serial_ok = SERIAL.connected and (time.time() - last_ts) < SERIAL_FRESH
    wifi_ok = wifi_ts > 0 and (time.time() - wifi_ts) < SERIAL_FRESH
    batt = LAST_FRAME.get("battery") or {}
    ip = lan_ip()          # 只查一次：手机要访问的就是这个地址
    return JSONResponse({
        "ok": True,
        "version": "1.0.0",
        "uptime": round(time.time() - START_TS),
        "mode": "serial" if serial_ok else ("wifi" if wifi_ok else "sim"),
        "serial_connected": SERIAL.connected,
        "serial_port": SERIAL.port,
        "device_host": DEVICE_HOST,
        "lan_ip": ip,
        "lan_url": f"http://{ip}:{HTTP_PORT}/" if ip else "",
        "clients": len(HUB.clients),
        "logs_cached": len(LOG_BUFFER.buffer),
        "drive": DRIVE.current(),
        "battery": batt,
        "recording": REC.recording,
        "playing": REC.playing,
        "recorded": len(REC.events),
        "telemetry_log": TELEM_LOG.status(),
        "crash_slices": crash_count(),
        # 四灯自检：每一环单独判定
        "lights": {
            "backend": True,
            "serial": bool(serial_ok),
            # 「WiFi」灯问的是**板子有没有连上 WiFi**，不是"数据有没有走 WiFi"。
            # 走串口时设备照样在 WiFi 上，串口遥测里也带着 rssi —— 用它判断，
            # 否则串口模式永远显示 WiFi 红，容易误判成"板子掉网了"。
            "wifi": bool(wifi_ok) or bool(
                serial_ok
                and isinstance(LAST_FRAME.get("wifi_rssi"), (int, float))
                and (LAST_FRAME.get("wifi_rssi") or 0) < 0
            ),
            "device": bool(serial_ok or wifi_ok),
        },
    })


@app.get("/api/snapshot")
async def snapshot():
    return JSONResponse(LAST_FRAME)


async def _send_steps(action: str, speed: int):
    """软启动：把一条指令拆成几档速度发下去，压住电机启动冲击电流。
    stop 不拆，立刻发（安全优先）。"""
    if action == "stop":
        steps = [0]
    else:
        steps = []
        for k in RAMP_STEPS:
            sp = max(1, min(100, int(round(speed * k))))
            if not steps or sp != steps[-1]:
                steps.append(sp)

    for i, sp in enumerate(steps):
        if i:
            await asyncio.sleep(RAMP_GAP)
        payload = json.dumps({
            "type": "control", "action": action, "speed": sp, "seconds": CONTROL_SECONDS,
        })
        if SERIAL.send_line(payload):
            continue
        if DEVICE_HOST:
            path = "/api/control?action=%s&speed=%d&seconds=%d" % (action, sp, CONTROL_SECONDS)
            try:
                resp = await asyncio.to_thread(device_get, path, 2.0)
                if '"ok":true' not in resp:
                    log.warning("「%s」被设备拒绝了（%s）——检查固件版本", ACTIONS.get(action, action), resp[:40])
                    return
            except Exception as e:
                log.warning("「%s」没送到车（%s）——多半是供电不稳或 WiFi 抖动，车会按上一条指令继续走，5 秒后自停",
                            ACTIONS.get(action, action), e)
                return
        else:
            return


async def apply_control(action: str, speed: int, source: str = "remote"):
    """真正下发一条遥控指令（串口优先，否则走 WiFi）。/api/control 和 /api/chat 共用。"""
    # ★ 人工操作优先级最高（2026-12-02 修"回放中急停失效"）：
    #   以前回放用自己的协程按时间表发指令，急停只是"再发一条 stop"，
    #   但回放下一步照样继续发 —— 表现就是"按急停没反应，必须等它播完"。
    #   现在只要不是回放自己发的指令，一律先打断回放，再执行。
    if source != "replay" and REC.playing:
        _abort_replay("急停" if action == "stop" else ("人工遥控：" + ACTIONS.get(action, action)))
    # 转向用**绝对**占空比，不乘前进速度。
    # 踩过的坑（2026-12-01）：一开始写成"相对前进速度的比例"，结果把前进调到 45% 时
    # 转向只剩 20%，扭矩不够克服原地转的静摩擦 → 车完全不动，看着像指令被切断。
    # 原地转需要的扭矩是"绝对的门槛值"，跟前进快慢无关，所以这里必须给绝对值。
    if action in ("left", "right"):
        speed = max(10, min(100, TURN_SPEED))
    with REC.lock:
        if REC.recording and source != "replay":
            REC.events.append({"t": round(time.time(), 3), "action": action, "speed": speed})
    DRIVE.set(action, CONTROL_SECONDS)
    note_command(action, speed, source)

    if action == "stop":
        # 停车必须立刻、不等软启动
        payload = json.dumps({"type": "control", "action": "stop", "speed": 0,
                              "seconds": CONTROL_SECONDS})
        sent = SERIAL.send_line(payload)
        via = "serial" if sent else "sim"
        if not sent and DEVICE_HOST:
            sent = True
            via = "wifi"
            asyncio.create_task(_send_steps("stop", 0))
    else:
        # 软启动：先回执，再在后台按 40% → 72% → 100% 递进
        via = "serial" if SERIAL.connected else ("wifi" if DEVICE_HOST else "sim")
        sent = via != "sim"
        asyncio.create_task(_send_steps(action, speed))

    mode = "serial" if SERIAL.connected else ("wifi" if via == "wifi" else "sim")
    log.info("遥控指令 %s（%s，速度 %d%%，来源 %s）→ %s", ACTIONS.get(action, action), mode, speed, source,
             "串口" if via == "serial" else ("WiFi" if via == "wifi" else "模拟"))

    await HUB.broadcast(json.dumps({
        "type": "ack", "action": action, "cn": ACTIONS.get(action, action),
        "mode": mode, "via": via, "source": source, "ts": round(time.time(), 3),
    }, ensure_ascii=False))
    return mode, via, sent


# 聊天里认得出的动作词
CHAT_INTENTS = [
    (("前进", "往前", "向前", "往前走", "forward", "go"), "forward"),
    (("后退", "往后", "倒退", "back"), "backward"),
    (("左转", "往左", "向左", "left"), "left"),
    (("右转", "往右", "向右", "right"), "right"),
    (("停下", "停车", "别动", "停止", "停", "stop"), "stop"),
]


def detect_intent(text: str) -> str:
    low = text.lower()
    for keys, action in CHAT_INTENTS:
        for k in keys:
            if k in low:
                return action
    return ""


@app.get("/api/speed")
async def get_speed():
    return {"ok": True, "speed": CONTROL_SPEED, "max_safe": SPEED_MAX_SAFE, "turn": TURN_SPEED}


@app.post("/api/speed")
async def set_speed(body: SpeedIn, request: Request):
    global CONTROL_SPEED, TURN_SPEED
    # 速度是全局设置（主人也在用），访客不许改 —— 它自己的上限在 /api/control 里另行压住
    if getattr(request.state, "role", "owner") == "guest":
        return JSONResponse({"ok": False, "error": "访客不能修改全局速度"}, status_code=403)
    CONTROL_SPEED = max(0, min(100, int(body.speed)))
    if body.turn is not None:
        TURN_SPEED = max(10, min(100, int(body.turn)))
    if CONTROL_SPEED > SPEED_MAX_SAFE:
        log.warning("输出比例设为 %d%% —— 超过 %d%% 时电机电流过大，板子可能掉电复位",
                    CONTROL_SPEED, SPEED_MAX_SAFE)
    else:
        log.info("输出比例设为 %d%%，转向限速 %d%%", CONTROL_SPEED, TURN_SPEED)
    return {"ok": True, "speed": CONTROL_SPEED, "max_safe": SPEED_MAX_SAFE, "turn": TURN_SPEED}


@app.get("/api/record")
async def record_info():
    with REC.lock:
        return {
            "ok": True,
            "recording": REC.recording,
            "playing": REC.playing,
            "count": len(REC.events),
            "duration": round(time.time() - REC.t0, 1) if REC.t0 else 0.0,
            "events": list(REC.events),
        }


@app.post("/api/record/start")
async def record_start():
    with REC.lock:
        REC.recording = True
        REC.events = []
        REC.t0 = time.time()
    log.info("开始录制动作序列（从现在起，你的每次遥控都会记下来）")
    return {"ok": True}


@app.post("/api/record/stop")
async def record_stop():
    with REC.lock:
        REC.recording = False
        count = len(REC.events)
        dur = round(time.time() - REC.t0, 1) if REC.t0 else 0.0
    log.info("录制结束：%d 条动作 / %.1f 秒", count, dur)
    return {"ok": True, "count": count, "duration": dur}


@app.post("/api/replay")
async def replay_start():
    with REC.lock:
        if REC.recording:
            return {"ok": False, "error": "正在录制中，先停止录制"}
        if not REC.events:
            return {"ok": False, "error": "还没有录到动作"}
        if REC.playing:
            return {"ok": False, "error": "已经在回放"}
        events = list(REC.events)
        REC.playing = True
        REC.abort = False
        REC.abort_evt = asyncio.Event()

    log.info("开始回放 %d 条动作", len(events))

    async def _wait(delay: float) -> bool:
        """等到 delay 秒，或被急停提前唤醒。返回 True = 被打断"""
        if delay <= 0:
            return REC.abort
        evt = REC.abort_evt
        if evt is None:
            await asyncio.sleep(delay)
            return REC.abort
        try:
            await asyncio.wait_for(evt.wait(), timeout=delay)
            return True
        except asyncio.TimeoutError:
            return REC.abort

    async def _run():
        try:
            start = time.time()
            base = events[0]["t"]
            for ev in events:
                if REC.abort:
                    break
                delay = (ev["t"] - base) - (time.time() - start)
                if await _wait(delay):
                    break
                await apply_control(ev["action"], ev.get("speed", CONTROL_SPEED), source="replay")
            await apply_control("stop", 0, source="replay")
        except Exception as e:
            log.warning("回放出错：%s", e)
        finally:
            REC.playing = False
            REC.abort_evt = None
            log.info("回放结束")

    asyncio.create_task(_run())
    return {"ok": True, "count": len(events)}


@app.post("/api/replay/stop")
async def replay_stop():
    _abort_replay("收到停止回放请求")
    REC.playing = False
    await apply_control("stop", 0, source="replay")
    log.info("回放已中断")
    return {"ok": True}


@app.get("/api/export.csv")
async def export_csv():
    import csv
    import io

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["time_iso", "ts", "mode", "voltage_v", "distance_cm", "status", "emotion",
                "wifi_rssi_dbm", "memory_pct", "pwm_left", "pwm_right", "latency_ms",
                "uptime_s", "drive", "warning"])
    for f in HISTORY:
        w.writerow([
            time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(f["ts"])),
            f"{f['ts']:.3f}", f["mode"], f["voltage"], f["distance"], f["status"],
            f["emotion"], f["wifi_rssi"], f["memory_usage"], f["pwm_left"], f["pwm_right"],
            f["latency"], f["uptime"], f["drive"], f["warning"],
        ])
    name = "dfy_telemetry_" + time.strftime("%Y%m%d_%H%M%S") + ".csv"

    # 关键：无论浏览器把下载文件放哪，后端都在 D 盘存一份，便于直接用脚本分析
    raw_dir = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data_analysis", "raw"))
    try:
        os.makedirs(raw_dir, exist_ok=True)
        disk_path = os.path.join(raw_dir, name)
        with open(disk_path, "w", encoding="utf-8-sig", newline="") as fh:
            fh.write(buf.getvalue())
        log.info("CSV 已存到 D 盘：%s（%d 行）", disk_path, len(HISTORY))
    except Exception as e:
        log.warning("CSV 落盘失败（不影响下载）：%s", e)

    return Response(
        content="\ufeff" + buf.getvalue(),      # BOM：Excel 打开不乱码
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="%s"' % name},
    )


@app.get("/api/exports")
async def list_exports():
    """列出已经存到 D 盘的所有 CSV，给分析脚本挑文件用"""
    raw_dir = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data_analysis", "raw"))
    rows = []
    if os.path.isdir(raw_dir):
        for n in sorted(os.listdir(raw_dir), reverse=True):
            if n.endswith(".csv"):
                p = os.path.join(raw_dir, n)
                rows.append({"name": n, "path": p, "size": os.path.getsize(p),
                             "mtime": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(os.path.getmtime(p)))})
    return {"ok": True, "dir": raw_dir, "count": len(rows), "files": rows[:30]}


@app.post("/api/control")
async def control(body: ControlIn, request: Request):
    action = (body.action or "").strip().lower()
    if action not in ACTIONS:
        log.warning("收到未知遥控指令：%r（已忽略）", action)
        return JSONResponse(
            {"ok": False, "error": "unknown action", "allowed": sorted(ACTIONS)},
            status_code=400,
        )

    speed = CONTROL_SPEED
    if isinstance(body.speed, int):
        speed = max(0, min(100, body.speed))

    # 访客限速：**后端强制**。前端把滑条卡在 40 只是提示，绕过界面直接调接口也必须被压住
    if getattr(request.state, "role", "owner") == "guest":
        speed = min(speed, GUEST_MAX_SPEED)
        if action in ("left", "right"):
            speed = min(speed, TURN_SPEED, GUEST_MAX_SPEED)

    mode, via, sent = await apply_control(action, speed)
    return {"ok": True, "action": action, "cn": ACTIONS[action],
            "mode": mode, "via": via, "serial_sent": sent,
            "speed": speed}      # 实际生效速度（访客会被压到 40），方便验证限速



@app.post("/api/chat")
async def chat(body: ChatIn, request: Request):
    text = (body.text or body.message or "").strip()
    if not text:
        return JSONResponse({"ok": False, "error": "empty text"}, status_code=400)
    if len(text) > 300:
        text = text[:300]

    reply = pick_reply(text)
    emotion = pick_emotion(text)
    SIM.chat_reply(emotion, 6.0)

    # 文字里含动作词 → 真的执行（"前进" 不再只是嘴上说说）
    intent = detect_intent(text)
    acted = ""
    if intent:
        _sp = CONTROL_SPEED
        if getattr(request.state, "role", "owner") == "guest":
            _sp = min(_sp, GUEST_MAX_SPEED)      # 文字指令也不能绕过访客限速
        mode, via, _sent = await apply_control(intent, _sp, source="chat")
        acted = intent
        log.info("聊天触发动作：%s（%s）", ACTIONS[intent], mode)

    now = round(time.time(), 3)
    user_msg = {"role": "user", "text": text, "ts": now}
    bot_msg = {"role": "assistant", "text": reply, "ts": round(time.time(), 3),
               "emotion": emotion, "action": acted}
    CHAT_HISTORY.append(user_msg)
    CHAT_HISTORY.append(bot_msg)

    log.info("用户：%s", text)
    log.info("大肥鱼：%s", reply)

    for m in (user_msg, bot_msg):
        await HUB.broadcast(json.dumps({"type": "chat", **m}, ensure_ascii=False))

    return {"ok": True, "reply": reply, "emotion": emotion, "action": acted}


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    # 未登录不许订阅遥测（HTTP 中间件管不到 WebSocket，必须在这里单独把关）
    if auth_enabled() and _role_of(ws) == "none":
        await ws.close(code=4401, reason="需要登录")
        return
    await ws.accept()
    HUB.clients.add(ws)
    peer = ws.client.host if ws.client else "?"
    # 访客拿不到聊天历史（那是主人的对话内容），日志可以给（是操作反馈，不含隐私）
    is_guest = auth_enabled() and _role_of(ws) == "guest"
    log.info("前端已连接（%s），当前在线 %d 个，角色=%s",
             peer, len(HUB.clients), "访客" if is_guest else "主人")
    try:
        await ws.send_json({
            "type": "hello",
            "mode": LAST_FRAME.get("mode", "sim"),
            "logs": LOG_BUFFER.tail(40),
            "snapshot": LAST_FRAME,
            "chat": [] if is_guest else list(CHAT_HISTORY),
        })
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        log.info("前端断开（%s）", peer)
    except Exception as e:
        log.warning("WebSocket 异常：%s", e)
    finally:
        HUB.clients.discard(ws)
        log.info("前端已移除，当前在线 %d 个", len(HUB.clients))


@app.get("/api/auth")
async def auth_info(request: Request):
    """登录层用它决定：要不要显示密码框 / 当前是什么角色

    `required` 的语义是「**这条连接还需要登录吗**」，不是「有没有开密码」：
    本机（127.0.0.1）和已登录的设备都会拿到 false，页面直接打开，不弹登录框。
    主人还能额外拿到两个密码明文（用来发给朋友），访客拿不到。
    """
    role = request.state.role
    out = {"ok": True, "enabled": auth_enabled(),
           "required": auth_enabled() and role == "none",
           "role": role, "guest_max_speed": GUEST_MAX_SPEED}
    if auth_enabled() and role == "owner":
        out["owner_password"] = AUTH_PASSWORD
        out["guest_password"] = AUTH_GUEST_PASSWORD
    return out


@app.post("/api/login")
async def login(body: LoginIn, request: Request):
    if not auth_enabled():
        return {"ok": True, "token": "", "role": "owner"}

    ip = _client_ip(request)
    now = time.time()
    fails = [t for t in _LOGIN_FAILS.get(ip, []) if now - t < 60.0]
    _LOGIN_FAILS[ip] = fails
    if len(fails) >= 5:                      # 一分钟 5 次，挡住暴力猜
        return JSONResponse({"ok": False, "error": "尝试过于频繁，请稍后再试"}, status_code=429)

    pw = body.password or ""
    role = ""
    if AUTH_PASSWORD and _same(pw, AUTH_PASSWORD):
        role = "owner"
    elif AUTH_GUEST_PASSWORD and _same(pw, AUTH_GUEST_PASSWORD):
        role = "guest"
    if not role:
        fails.append(now)
        log.warning("登录失败：%s", ip)
        return JSONResponse({"ok": False, "error": "密码错误"}, status_code=401)

    _LOGIN_FAILS.pop(ip, None)
    s = _new_session(ip, role, request.headers.get("user-agent", ""))
    resp = JSONResponse({"ok": True, "token": s["token"], "role": role})
    # 同时种 cookie：WebSocket 握手和 location.href 下载都会自动带上。
    # 30 天 = "记住这台设备"，你自己手机只输一次；朋友用别人的设备仍然要输。
    resp.set_cookie("dfy_sid", s["token"], httponly=True, samesite="lax", max_age=30 * 24 * 3600)
    log.info("登录成功：%s（%s）", ip, "主人" if role == "owner" else "访客")
    return resp


@app.post("/api/logout")
async def logout(request: Request):
    tok = _token_of(request)
    if tok:
        _SESSIONS.pop(tok, None)
        _SESSIONS.pop(_hash(tok), None)
        _save_sessions()
    resp = JSONResponse({"ok": True})
    resp.delete_cookie("dfy_sid")
    return resp


@app.get("/api/sessions")
async def list_sessions(request: Request):
    me = _session_of(request)
    out = []
    for s in _SESSIONS.values():
        out.append({"id": s["id"], "ip": s["ip"], "role": s["role"],
                    "since": s["since"], "last_seen": s["last_seen"],
                    "you": bool(me and s["id"] == me["id"])})
    return {"ok": True, "sessions": out, "guest_max_speed": GUEST_MAX_SPEED}


@app.post("/api/kick")
async def kick(body: KickIn, request: Request):
    """主人把某个访客踢下线：token 立刻失效，对方下一次请求就是 401"""
    me = _session_of(request)
    if me is not None and me["id"] == body.id:
        return JSONResponse({"ok": False, "error": "不能踢自己"}, status_code=400)
    victim = [t for t, s in _SESSIONS.items() if s["id"] == body.id]
    if not victim:
        return JSONResponse({"ok": False, "error": "会话不存在或已下线"}, status_code=404)
    for t in victim:
        _SESSIONS.pop(t, None)
    _save_sessions()
    log.info("已踢下线：%s", body.id)
    return {"ok": True, "id": body.id}


# ---------- 复位留证 / 落盘状态（给前端「崩溃与留证」卡片，纯只读）----------
CRASH_NAME_RE = re.compile(r"^crash_\d{8}_\d{6}\.(csv|json)$")


def _crash_items():
    items = []
    try:
        names = os.listdir(CRASH_DIR)
    except OSError:
        return items                     # 目录还没有 = 还没复位过，不是错误
    for name in names:
        m = CRASH_NAME_RE.match(name)
        if not m or m.group(1) != "json":
            continue
        path = os.path.join(CRASH_DIR, name)
        try:
            # utf-8-sig：容忍带 BOM 的 meta（PowerShell 之类写出来的 json 会有 BOM，
            # 用 utf-8 读会抛 ValueError 然后被静默跳过 —— 于是"有文件但列表为空"）
            with open(path, encoding="utf-8-sig") as f:
                meta = json.load(f)
        except (OSError, ValueError):
            continue
        csvpath = path[:-5] + ".csv"
        try:
            size = os.path.getsize(csvpath)
        except OSError:
            size = 0
        # 完整性校验：真的留证是 dump_crash_slice 写的（表头 time_iso,voltage_v,…），
        # 行数必须等于 meta.rows。对不上就标 suspect —— 界面要能区分"真事故"和"测试假数据"。
        # （2026-12-04 血的教训：3 份 UI 测试造的假留证被当成真实故障记录了一轮回答。）
        suspect = ""
        try:
            with open(csvpath, encoding="utf-8-sig") as f:
                header = f.readline().strip()
                body_lines = sum(1 for _ in f)
            if not header.startswith("time_iso,"):
                suspect = "表头不是留证格式"
            elif meta.get("rows") is not None and int(meta.get("rows")) != body_lines:
                suspect = "行数 %d ≠ meta.rows %s" % (body_lines, meta.get("rows"))
        except (OSError, ValueError) as e:
            suspect = "CSV 读不出来：%s" % e
        items.append({
            "file": os.path.basename(csvpath),
            "meta_file": name,
            "time": meta.get("time"),
            "reason": meta.get("reason"),
            "prev_uptime": meta.get("prev_uptime"),
            "new_uptime": meta.get("new_uptime"),
            "rows": meta.get("rows"),
            "window_s": meta.get("window_s"),
            "size_kb": round(size / 1024.0, 1),
            "has_csv": bool(size),
            "suspect": suspect,
        })
    items.sort(key=lambda x: x.get("time") or "", reverse=True)
    return items


@app.get("/api/crashes")
async def list_crashes(limit: int = 20):
    """复位留证列表：每次设备复位切出的「复位前 12 秒」遥测（新的在前）。

    只读。没有目录时返回空列表 + count=0，前端据此显示空状态，不要报错。
    原因字段的读法：USB/POWERON = 人为或工具导致，BROWNOUT = 供电，TASK_WDT/INT_WDT/PANIC = 固件。
    """
    n = max(1, min(limit, 100))
    items = _crash_items()
    return {"count": len(items), "keep": CRASH_KEEP, "items": items[:n], "dir": CRASH_DIR}


@app.get("/api/crashes/{name}")
async def get_crash(name: str):
    """下载某次留证（.csv / .json）。文件名必须符合 crash_YYYYMMDD_HHMMSS.ext，防路径穿越。"""
    if not CRASH_NAME_RE.match(name):
        return JSONResponse({"ok": False, "error": "bad name"}, status_code=400)
    path = os.path.join(CRASH_DIR, name)
    if not os.path.isfile(path):
        return JSONResponse({"ok": False, "error": "not found"}, status_code=404)
    with open(path, "rb") as f:
        body = f.read()
    media = ("text/csv; charset=utf-8" if name.endswith(".csv")
             else "application/json; charset=utf-8")
    return Response(content=body, media_type=media,
                    headers={"Content-Disposition": 'attachment; filename="%s"' % name})


@app.get("/api/storage")
async def storage():
    """落盘状态：连续遥测正在写哪个文件、写了多少行、有没有报错；以及留证份数。"""
    return {
        "live": TELEM_LOG.status(),
        "crashes": {"count": crash_count(), "keep": CRASH_KEEP, "dir": CRASH_DIR},
        "raw_dir": RAW_DIR,
    }


@app.get("/api/brownouts")
async def list_brownouts(limit: int = 50):
    """掉电账本：设备每次 uptime 归零都记一笔。

    这块板子没有电压检测电路，但掉电复位必然让 uptime 归零 —— 这是供电不足
    唯一"硬"的证据。把当时的动作/占空比/信号一起记下来，才能回答
    「到底什么动作最容易把 5V 拉塌」。落盘在 data_analysis/raw/brownout.jsonl。
    """
    n = max(1, min(limit, 200))
    evs: list[dict] = []
    total = 0
    # 以文件为准：后端重启后内存就空了，账本不能跟着失忆
    try:
        if os.path.isfile(BOOT_LOG):
            with open(BOOT_LOG, "r", encoding="utf-8") as f:
                lines = f.readlines()
            total = len(lines)
            for line in lines[-n:]:
                line = line.strip()
                if not line:
                    continue
                try:
                    evs.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        pass
    if not evs:                       # 文件还没有 → 用本进程内存里的
        evs = list(_boot_events)[-n:]
        total = max(total, len(_boot_events))
    return {"ok": True, "total": total, "log": BOOT_LOG, "events": evs}


# ---------------------------------------------------------------- 单实例锁
LOCK_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".backend.lock")
_lock_handle = None


def _acquire_single_instance() -> None:
    """保证同一时间只有一个后端进程：拿不到锁就立刻退出。

    为什么不用"探测端口"：两个进程同时探测时都能通过（竞态），
    于是会出现"一个占串口、一个占端口"的诡异状态。文件锁由操作系统仲裁，没有竞态。
    """
    global _lock_handle
    try:
        import msvcrt
    except ImportError:                    # 非 Windows：跳过（本项目只在 Windows 跑）
        return
    try:
        _lock_handle = open(LOCK_FILE, "a+")
        msvcrt.locking(_lock_handle.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        print("已经有一个后端在跑（单实例锁被占用），本实例退出，不抢串口。")
        raise SystemExit(0)


if os.path.isdir(WEB_DIR):
    # PWA：Windows 上 Python 的 mimetypes 未必认识 .webmanifest，
    # 不注册就会按 application/octet-stream 发出去，浏览器直接拒绝解析清单。
    import mimetypes
    mimetypes.add_type("application/manifest+json", ".webmanifest")
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="大肥鱼 · 控制台 Console 1.0 后端")
    ap.add_argument("--port", default=PORT_HINT, help="ESP32 串口号，默认 COM7")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--http-port", type=int, default=8000)
    ap.add_argument("--password", default=os.environ.get("DFY_PASSWORD", ""),
                    help="主人密码。设了才启用登录（手机/客人访问要输）；本机永远免登录")
    ap.add_argument("--guest-password", default=os.environ.get("DFY_GUEST_PASSWORD", ""),
                    help="访客密码。用它可以登录，但权限受限于访客角色")
    ap.add_argument("--init-auth", action="store_true",
                    help="生成随机密码并写入 auth.json，然后退出（不启动服务）")
    args = ap.parse_args()
    if args.init_auth:
        raise SystemExit(_init_auth_file())

    # ---- 单实例保护（2026-12-01 加）----
    # 踩过的坑：看护任务和手动重启撞在一起，各起一个后端 ——
    # 一个占着串口、另一个占着 8000，结果就是"设备离线 + 页面数据不动"，
    # 看起来像设备坏了。端口探测有竞态（两边同时探测都能过），所以用**文件锁**：
    # 操作系统保证只有一个进程能拿到锁，其余立刻退出。
    _acquire_single_instance()
    PORT_HINT = args.port
    _load_auth_file()                       # 先读文件（看护重启后靠它）
    if args.password:                       # 命令行显式给了就覆盖文件
        AUTH_PASSWORD = args.password
    if args.guest_password:
        AUTH_GUEST_PASSWORD = args.guest_password
    if auth_enabled():
        log.info("访问密码已启用：主人密码%s，访客密码%s，访客限速 %d%%",
                 "有" if AUTH_PASSWORD else "未设",
                 "有" if AUTH_GUEST_PASSWORD else "未设", GUEST_MAX_SPEED)
        if not AUTH_PASSWORD:
            log.warning("只设了访客密码、没设主人密码 —— 手机上将没有全权限账号")

    import uvicorn
    HTTP_PORT = args.http_port
    uvicorn.run(app, host=args.host, port=args.http_port, log_level="info")
