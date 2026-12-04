# -*- coding: utf-8 -*-
"""换网自检：一键盘点「电脑 / 板子 / 中继」三个地址，并告诉你手机该输哪一个。

为什么需要它：电脑和板子的 IP 都是手机热点 DHCP 给的，换网或重启后可能变；
而语音中继地址是**烧进固件里**的（CONFIG_OTA_URL），一旦电脑 IP 变了，语音会静静地断。
这个脚本把三件事一次说清，避免"打不开网页/不能说话"时瞎猜。

零依赖（标准库）。用法：
    python tools\\check_net.py               # 完整检查（含网段扫描找板子）
    python tools\\check_net.py --no-scan     # 只看本机与后端，不扫网段
    python tools\\check_net.py --timeout 0.4 # 扫描单机超时（秒），网络慢就调大
"""

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND = "http://127.0.0.1:8000"
SNAP_DIR = os.path.join(ROOT, "固件源码快照-2026-11-30", "构建配置", "sdkconfig")


def http_json(url, timeout=3.0):
    req = urllib.request.Request(url, headers={"User-Agent": "dfy-check-net"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "ignore"))


def local_ipv4():
    """本机在 WLAN 上的 IPv4（不依赖解析，直接问系统路由）。"""
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "(Get-NetIPAddress -AddressFamily IPv4 | Where-Object {$_.InterfaceAlias -eq 'WLAN'} | Select-Object -First 1).IPAddress"],
            capture_output=True, text=True, timeout=15)
        ip = out.stdout.strip()
        if re.match(r"^\d+\.\d+\.\d+\.\d+$", ip):
            return ip
    except Exception:
        pass
    # 兜底：UDP 连一下外部地址（不会真的发包），让系统告诉我们出口 IP
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("223.5.5.5", 80))
        return s.getsockname()[0]
    except Exception:
        return ""
    finally:
        s.close()


def wifi_info():
    try:
        out = subprocess.run(["netsh", "wlan", "show", "interfaces"],
                             capture_output=True, text=True, timeout=10,
                             encoding="utf-8", errors="ignore").stdout
        ssid = re.search(r"^\s*SSID\s*:\s*(.+)$", out, re.M)
        band = re.search(r"^\s*(?:Band|频段)\s*:\s*(.+)$", out, re.M)
        return (ssid.group(1).strip() if ssid else "?"), (band.group(1).strip() if band else "?")
    except Exception:
        return "?", "?"


def scan_board(pc_ip, timeout):
    """在同一个 /24 里找板子：谁的 /api/telemetry 返回我们的 JSON。"""
    prefix = pc_ip.rsplit(".", 1)[0]
    found = []

    def probe(i):
        ip = "%s.%d" % (prefix, i)
        if ip == pc_ip:
            return None
        try:
            d = http_json("http://%s/api/telemetry" % ip, timeout)
            if isinstance(d, dict) and "status" in d and "uptime" in d:
                return ip, d
        except Exception:
            return None
        return None

    with ThreadPoolExecutor(max_workers=64) as ex:
        for r in ex.map(probe, range(1, 255)):
            if r:
                found.append(r)
    return found


def firmware_ota_url():
    """优先读「正在用的」固件工程（D:\\esp\\xiaozhi-esp32），读不到再退回仓库里的快照。

    只读快照会误报：快照是生成物，可能还没同步最新的 sdkconfig。
    """
    live = os.path.join(os.environ.get("DFY_FW_DIR", r"D:\esp\xiaozhi-esp32"), "sdkconfig")
    for path in (live, SNAP_DIR):
        try:
            with open(path, encoding="utf-8", errors="ignore") as f:
                for line in f:
                    if line.startswith("CONFIG_OTA_URL="):
                        return line.split("=", 1)[1].strip().strip('"')
        except OSError:
            continue
    return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-scan", action="store_true", help="不扫网段找板子")
    ap.add_argument("--timeout", type=float, default=0.5, help="扫描单机超时秒数")
    args = ap.parse_args()

    print("=" * 58)
    print("  大肥鱼 · 换网自检")
    print("=" * 58)

    pc_ip = local_ipv4()
    ssid, band = wifi_info()
    print("电脑  : %s    WiFi: %s (%s)" % (pc_ip or "取不到", ssid, band))
    print("控制台: http://%s:8000/" % pc_ip)
    print("中继  : http://%s:8765/" % pc_ip)

    # 后端视角
    dev_host, mode = "", ""
    try:
        h = http_json(BACKEND + "/api/health")
        dev_host = h.get("device_host") or ""
        mode = h.get("mode") or ""
        tl = h.get("telemetry_log") or {}
        print("后端  : mode=%s  device_host=%s  落盘=%s 行" % (mode, dev_host or "-", tl.get("rows", "?")))
    except Exception as e:
        print("后端  : 打不开（%s）→ 先起服务：schtasks /run /tn \"DFY-Watchdog\"" % e)

    # 找板子
    board_ip = dev_host
    if not args.no_scan:
        print("扫描  : %s.0/24 找板子（timeout %.2fs）..." % (pc_ip.rsplit(".", 1)[0], args.timeout))
        found = scan_board(pc_ip, args.timeout)
        if found:
            for ip, d in found:
                print("  找到板子 %s  status=%s rssi=%s uptime=%ss"
                      % (ip, d.get("status"), d.get("rssi"), d.get("uptime")))
            board_ip = found[0][0]
        elif dev_host:
            print("  扫描没回应（板子可能在省电/忙），但后端记录的地址是 %s" % dev_host)
            print("  试试直接开 http://%s/ ；打不开再等 5 秒重跑本脚本" % dev_host)
        else:
            print("  没找到板子（没通电 / 不在同一 WiFi / 热点开了客户端隔离）")

    if board_ip:
        print("板载页: http://%s/   （电脑关机也能用）" % board_ip)

    # 固件里写死的中继地址
    ota = firmware_ota_url()
    if ota:
        m = re.search(r"//([\d.]+):(\d+)/", ota)
        fw_ip = m.group(1) if m else ""
        if fw_ip == pc_ip:
            print("语音  : ✅ 固件里的中继地址 = 当前电脑 IP，语音可用")
        else:
            print("语音  : ⚠ 固件里写的是 %s，现在电脑是 %s → **语音会断**" % (fw_ip or "?", pc_ip))
            print("        修法：把 固件源码快照-*/构建配置/sdkconfig 的 CONFIG_OTA_URL 改成")
            print("        http://%s:8765/xiaozhi/ota/ ，然后重新编译烧录" % pc_ip)

    print("-" * 58)
    print("手机该输：")
    print("  控制台   http://%s:8000/" % pc_ip)
    if board_ip:
        print("  板载页   http://%s/" % board_ip)
    print("提示：地址前必须带 http://，否则手机浏览器会当搜索词。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
