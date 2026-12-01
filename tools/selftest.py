#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
功能体检 —— 查「现在这套东西还通不通」。

和 tools/check.py 的分工：
    check.py   查文件一致性（固件快照/引脚/版本号/补丁/路由…），不需要服务在跑
    selftest.py 查运行时功能（后端→设备→前端→推送链路），需要服务在跑

用法：
    python tools/selftest.py                    # 体检 http://127.0.0.1:8000
    python tools/selftest.py --port 8000        # 指定端口
    python tools/selftest.py --host 192.168.1.10
    python tools/selftest.py --move             # 额外测一次极低速运动（默认不做！）

安全约定（重要）：
    默认**不发任何运动指令**。跑体检时车自己动起来比它坏着更危险。
    只有显式加 --move 才会发一次 30% 的极短动作，且末尾一定补一条 stop。

退出码：0 = 没有 FAIL（有 WARN 也算通过）；1 = 有 FAIL。
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request

try:
    sys.stdout.reconfigure(errors="replace")
except Exception:
    pass

BASE = "http://127.0.0.1:8000"
TIMEOUT = 2.5
results: list[tuple[str, str, str]] = []   # (等级, 名称, 说明)


def add(level: str, name: str, detail: str) -> None:
    results.append((level, name, detail))


def http(method: str, path: str, body: dict | None = None, timeout: float = TIMEOUT):
    """返回 (status, parsed_json 或 None, 原始文本或错误描述)"""
    url = BASE + path
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            try:
                return r.status, json.loads(raw), raw
            except Exception:
                return r.status, None, raw
    except urllib.error.HTTPError as e:
        return e.code, None, f"HTTP {e.code}"
    except Exception as e:
        return 0, None, f"{type(e).__name__}: {e}"


# ---------------------------------------------------------------- 1. 后端
def t_health():
    st, js, raw = http("GET", "/api/health")
    if st != 200 or not js or not js.get("ok"):
        add("FAIL", "1 后端可达", f"GET /api/health 失败：{raw[:80]}")
        return None
    add("PASS", "1 后端可达", f"version={js.get('version')} 运行 {js.get('uptime')}s 客户端 {js.get('clients')}")
    return js


def t_routes():
    paths = ["/api/health", "/api/snapshot", "/api/speed", "/api/record", "/api/exports"]
    bad = []
    for p in paths:
        st, _, raw = http("GET", p)
        if st != 200:
            bad.append(f"{p}({st or raw[:20]})")
    if bad:
        add("FAIL", "2 接口齐全", "打不开：" + ", ".join(bad))
    else:
        add("PASS", "2 接口齐全", f"{len(paths)} 个 GET 接口全部 200")


# ---------------------------------------------------------------- 3. 数据源
def t_mode(health: dict | None):
    mode = (health or {}).get("mode", "?")
    if mode == "sim":
        add("WARN", "3 数据源", "sim —— 没有真机数据（USB 没插且 WiFi 没连上），界面显示的是模拟值")
    elif mode == "serial":
        add("PASS", "3 数据源", f"serial 模式，端口 {health.get('serial_port')}")
    elif mode == "wifi":
        add("PASS", "3 数据源", f"wifi 模式，设备 {health.get('device_host')}")
    else:
        add("WARN", "3 数据源", f"未知模式：{mode}")


# ---------------------------------------------------------------- 4. 遥测在动
def t_fresh():
    st, a, _ = http("GET", "/api/snapshot")
    if st != 200 or not isinstance(a, dict):
        add("FAIL", "4 遥测新鲜", "拿不到 /api/snapshot")
        return
    time.sleep(1.6)
    st, b, _ = http("GET", "/api/snapshot")
    if st != 200 or not isinstance(b, dict):
        add("FAIL", "4 遥测新鲜", "第二次取 /api/snapshot 失败")
        return

    ua, ub = a.get("uptime"), b.get("uptime")
    if not isinstance(ub, (int, float)):
        add("WARN", "4 遥测新鲜", "遥测里没有 uptime 字段（设备可能没上报真数据）")
        return
    if not isinstance(ua, (int, float)):
        add("WARN", "4 遥测新鲜", f"uptime={ub}，没有前一帧可比")
        return
    d = ub - ua
    if d <= 0:
        add("FAIL", "4 遥测新鲜",
            f"1.6 秒内 uptime 没增长（{ua} → {ub}）——设备可能复位了，或数据是冻结的缓存")
    elif d > 5:
        add("WARN", "4 遥测新鲜", f"uptime 跳了 {d}s（{ua} → {ub}），采样间隔可能不准")
    else:
        add("PASS", "4 遥测新鲜", f"uptime {ua} → {ub}（+{d}s），设备在正常上报")

    status = b.get("status")
    if status:
        add("PASS", "4b 设备状态", f"status={status} rssi={b.get('rssi')} mem={b.get('mem')}")
    sim = b.get("sim_fields") or []
    if sim:
        add("WARN", "4c 模拟字段", "这些字段是模拟的，不是实测：" + ", ".join(map(str, sim)))


# ---------------------------------------------------------------- 5. 前端
def t_frontend():
    st, _, raw = http("GET", "/")
    if st != 200:
        add("FAIL", "5 前端可打开", f"GET / 返回 {st}")
        return
    marks = {
        "遥控面板": 'id="ctlDock"',
        "右侧留白": "padding-right: 236px",
        "摇杆锁": "HOLD_MAX_MS",
        "扩展2": "[扩展 2]",
    }
    missing = [k for k, v in marks.items() if v not in raw]
    if missing:
        add("FAIL", "5 前端补丁", "在线这份缺：" + ", ".join(missing))
    else:
        add("PASS", "5 前端补丁", f"{len(marks)} 处关键补丁都在线上生效的这份里")


# ---------------------------------------------------------------- 6. 推送
def t_ws(health: dict | None):
    try:
        import asyncio
        import websockets  # type: ignore
    except Exception:
        add("SKIP", "6 实时推送", "环境里没有 websockets 库，跳过（不影响其它结论）")
        return

    url = BASE.replace("http://", "ws://") + "/ws"

    async def once():
        async with websockets.connect(url, open_timeout=3) as ws:
            msg = await asyncio.wait_for(ws.recv(), timeout=4)
            return msg

    try:
        msg = asyncio.run(once())
    except Exception as e:
        add("FAIL", "6 实时推送", f"连 {url} 没拿到数据：{type(e).__name__}")
        return
    try:
        js = json.loads(msg)
        keys = ", ".join(list(js)[:6])
        add("PASS", "6 实时推送", f"收到一帧，字段：{keys}")
    except Exception:
        add("WARN", "6 实时推送", f"收到数据但不是 JSON：{str(msg)[:60]}")


# ---------------------------------------------------------------- 7. 安全参数
def t_speed():
    st, js, _ = http("GET", "/api/speed")
    if st != 200 or not js:
        add("FAIL", "7 速度上限", "GET /api/speed 失败")
        return
    mx, cur = js.get("max_safe"), js.get("speed")
    if mx != 80:
        add("WARN", "7 速度上限", f"max_safe={mx}（预期 80，实测 100% 占空比会掉电复位）")
    elif isinstance(cur, int) and cur > mx:
        add("FAIL", "7 速度上限", f"当前速度 {cur}% 已超过安全上限 {mx}%")
    else:
        add("PASS", "7 速度上限", f"当前 {cur}%，上限 {mx}%（硬件实测：100% 必掉电）")


# ---------------------------------------------------------------- 10. PWA
def t_pwa():
    """手机「添加到主屏幕」能不能拿到该拿的东西"""
    st, js, raw = http("GET", "/manifest.webmanifest")
    if st != 200 or not isinstance(js, dict):
        add("FAIL", "10 PWA 清单", f"/manifest.webmanifest 打不开（{st}）")
        return
    miss = [k for k in ("name", "short_name", "start_url", "display", "icons") if not js.get(k)]
    if miss:
        add("FAIL", "10 PWA 清单", "manifest 缺字段：" + ", ".join(miss))
        return
    icons = [i.get("src") for i in js.get("icons", []) if isinstance(i, dict)]
    bad = []
    for src in icons:
        s2, _, _ = http("GET", src)
        if s2 != 200:
            bad.append(f"{src}({s2})")
    if bad:
        add("FAIL", "10 PWA 图标", "图标取不到：" + ", ".join(bad))
    elif js.get("display") != "standalone":
        add("WARN", "10 PWA 清单", f"display={js.get('display')}（想要全屏应该是 standalone）")
    else:
        add("PASS", "10 PWA 图标", f"清单 {len(icons)} 个图标全部可访问，display=standalone")

    st, _, page = http("GET", "/")
    tags = {
        'rel="manifest"': "清单链接",
        "apple-touch-icon": "iOS 图标",
        "viewport-fit=cover": "刘海屏适配",
    }
    lost = [v for k, v in tags.items() if k not in (page or "")]
    if lost:
        add("WARN", "10b PWA 页面标记", "首页缺：" + ", ".join(lost))
    else:
        add("PASS", "10b PWA 页面标记", f"{len(tags)} 个标记都在线上这份里")


# ---------------------------------------------------------------- 8. WiFi 直连
def t_device(health: dict | None):
    host = (health or {}).get("device_host") or ""
    if not host:
        add("SKIP", "8 设备 HTTP 直连", "后端还没学到设备 IP（device.json 为空）")
        return
    url = f"http://{host}/api/telemetry"
    try:
        with urllib.request.urlopen(url, timeout=2.0) as r:
            body = r.read().decode("utf-8", "replace")
        js = json.loads(body)
        add("PASS", "8 设备 HTTP 直连", f"{host} 直连正常，status={js.get('status')} rssi={js.get('rssi')}")
    except Exception as e:
        add("WARN", "8 设备 HTTP 直连", f"{host} 直连失败（{type(e).__name__}）——可能只走串口，或 IP 已变")


# ---------------------------------------------------------------- 9. 运动（可选）
def t_move():
    st, js, raw = http("POST", "/api/control", {"action": "forward", "speed": 30})
    if st != 200:
        add("FAIL", "9 运动链路", f"POST /api/control 失败：{st} {raw[:60]}")
        return
    time.sleep(0.6)
    http("POST", "/api/control", {"action": "stop", "speed": 0})   # 无论如何都要停
    add("PASS", "9 运动链路", f"发了一条 30% 前进并已 stop（返回 {js}）")


# ---------------------------------------------------------------- 主流程
def main() -> int:
    global BASE
    argv = sys.argv[1:]
    if "--host" in argv:
        BASE = "http://" + argv[argv.index("--host") + 1] + (
            "" if ":" in argv[argv.index("--host") + 1] else ":8000")
    if "--port" in argv:
        BASE = BASE.split(":8000")[0] + ":" + argv[argv.index("--port") + 1]
    else:
        BASE = BASE.rstrip("/")

    print("=" * 64)
    print("  大肥鱼 · 功能体检")
    print("  目标：" + BASE)
    print("=" * 64)

    h = t_health()
    if h is None:
        print("  [FAIL] 后端不可达 —— 先确认 app.py 在跑（后面的检查全部跳过）")
        print("-" * 64)
        print("  1 项未通过。")
        return 1

    t_routes()
    t_mode(h)
    t_fresh()
    t_frontend()
    t_ws(h)
    t_speed()
    t_device(h)
    t_pwa()
    if "--move" in argv:
        t_move()
    else:
        add("SKIP", "9 运动链路", "未测（加 --move 才会动一下；安全起见默认不动）")

    order = {"FAIL": 0, "WARN": 1, "SKIP": 2, "PASS": 3}
    for level, name, detail in sorted(results, key=lambda r: order[r[0]]):
        print(f"  [{level}] {name}")
        if level != "PASS" or "-v" in argv:
            print(f"         {detail}")

    fails = sum(1 for r in results if r[0] == "FAIL")
    warns = sum(1 for r in results if r[0] == "WARN")
    print("-" * 64)
    if fails:
        print(f"  {fails} 项未通过" + (f"，{warns} 项提醒" if warns else "") + " —— 去看对应那条的说明。")
        return 1
    print(f"  功能正常" + (f"（{warns} 项提醒，不是故障）" if warns else "") + "。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
