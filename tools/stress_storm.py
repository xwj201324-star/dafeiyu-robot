# -*- coding: utf-8 -*-
"""指令风暴实验：用高频「前进/后退/左/右」交替去压电源和看门狗。

动机（2026-12-02 的真实复位，见 link-health README 第九节）：
那一次崩溃前 60 秒有 47 条指令，最后动作是 L=100 R=-100（两轮反向满速），
2 秒后复位，复位码 rst:0x8 TG1WDT_SYS_RST / 固件判 INT_WDT。

本脚本的安全边界（刻意收紧，不追求"压到崩"）：
  - 速度上限 80%（项目铁律：>80% 必掉电，且此刻电机取电走 USB）
  - 转向由后端限到 TURN_SPEED=45%
  - 每 1.0 秒一条指令，共 60 秒
  - 每轮检查 uptime：一发现复位立刻停手并退出（不继续压）
  - 结束时无论怎么退出都补一条 stop

用法：
    python stress_storm.py            # 默认 60 秒
    python stress_storm.py --seconds 20 --speed 60
"""
import argparse
import json
import sys
import time
import urllib.request

BASE = "http://127.0.0.1:8000"


def post(path, payload):
    req = urllib.request.Request(
        BASE + path, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=3) as r:
        return json.loads(r.read().decode("utf-8"))


def snapshot():
    with urllib.request.urlopen(BASE + "/api/snapshot", timeout=3) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=int, default=60)
    ap.add_argument("--speed", type=int, default=80)
    ap.add_argument("--interval", type=float, default=1.0)
    args = ap.parse_args()
    speed = max(10, min(80, args.speed))

    cyc = [("forward", speed), ("backward", speed), ("left", speed), ("right", speed)]
    t0 = time.time()
    sent = 0
    resets = []
    up_prev = snapshot().get("uptime")
    print("开始：%d 秒，速度 %d%%，间隔 %.1fs，起始 uptime=%s" % (args.seconds, speed, args.interval, up_prev))

    i = 0
    try:
        while time.time() - t0 < args.seconds:
            action, sp = cyc[i % len(cyc)]
            try:
                r = post("/api/control", {"action": action, "speed": sp})
                sent += 1
                if not r.get("serial_sent"):
                    print("  ! 第 %d 条未送达串口：%s" % (sent, r))
            except Exception as e:
                print("  ! 第 %d 条请求失败：%s" % (sent + 1, e))
            try:
                s = snapshot()
                up = s.get("uptime")
                if isinstance(up_prev, (int, float)) and isinstance(up, (int, float)) and up < up_prev - 5:
                    resets.append({"t": round(time.time() - t0, 1), "prev": up_prev, "now": up,
                                   "rst": s.get("last_rst"), "status": s.get("status")})
                    print("  ⚠ 检测到复位 @%.1fs：uptime %s → %s，复位原因=%s"
                          % (time.time() - t0, up_prev, up, s.get("last_rst")))
                    break
                up_prev = up
            except Exception:
                pass
            i += 1
            time.sleep(args.interval)
    finally:
        try:
            post("/api/control", {"action": "stop", "speed": 0})
            print("已补发 stop")
        except Exception as e:
            print("stop 发送失败（请手动确认车是否停下）：%s" % e)

    print("\n结果：发出 %d 条指令，用时 %.1fs" % (sent, time.time() - t0))
    print("复位次数：%d" % len(resets))
    for r in resets:
        print("  ", r)
    return 0


if __name__ == "__main__":
    sys.exit(main())
