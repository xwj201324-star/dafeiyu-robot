# -*- coding: utf-8 -*-
"""唤醒授权全流程自测（**不需要板子**，靠 tools/fake_device.py 当替身）。

验的是这四件板子不在场也能验的事：
    1. 板子在线时，开授权能拿到回执（confirmed=true）
    2. 「叫醒一次」能让设备真的进入 Listening
    3. 授权到期，后端自己收回（板子也会自己关 = 双保险）
    4. 板子掉电复位后，只要授权没到期，后端会自动补发

前置条件（脚本会检查）：
    * 后端在 127.0.0.1:8000 跑着
    * 后端指向假设备：device.json = {"host": "127.0.0.1:8111"}
    * 假设备在 127.0.0.1:8111 跑着

用法：python tools/wake_e2e.py
"""

import json
import sys
import time
import urllib.request

BACKEND = "http://127.0.0.1:8000"
FAKE = "http://127.0.0.1:8111"
FAILS = []


def call(url, data=None, timeout=12):
    body = json.dumps(data).encode() if data is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=body, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def check(name, ok, detail=""):
    print(("  PASS " if ok else "  FAIL ") + name + (("  " + str(detail)) if detail else ""))
    if not ok:
        FAILS.append(name)


def wait_for(fn, seconds, step=0.5):
    """等到 fn() 为真，返回 (是否等到, 等了多久)"""
    t0 = time.time()
    while time.time() - t0 < seconds:
        if fn():
            return True, round(time.time() - t0, 1)
        time.sleep(step)
    return False, round(time.time() - t0, 1)


def main():
    print("== 0. 环境检查 ==")
    st = call(BACKEND + "/api/wake")
    grant = int(st.get("grant") or 0)
    check("后端在线且是主人身份", st.get("ok") and st.get("owner") is True, st.get("role"))
    # ★ 必须真正连到替身（wifi=127.0.0.1:8111）。真板子插着 USB 时，_board_send 会优先走
    #   串口把命令发给真板子，替身这边什么都收不到 —— 测试会"半对半错"，最容易骗自己。
    if st.get("online") != "wifi":
        print("  中止：后端现在走的是 %r 通道，不是替身。" % st.get("online"))
        print("        跑这一套之前请先停掉后端、把 USB 拔掉（或者让 device.json 指向替身且真板子不在线）。")
        return 2
    check("后端能看到假设备（online=wifi）", st.get("online") == "wifi", st.get("online"))
    check("板子回报的初始状态是关", st.get("board") in (False, 0, None), st.get("board"))
    if grant > 60:
        print("  注意：当前授权时长 %d 秒，本次自测会很久。" % grant)
        print("        把 auth.json 的 wake_grant_seconds 临时改成 15 再跑。")

    print("== 1. 开授权，要回执 ==")
    r = call(BACKEND + "/api/wake", {"enabled": True})
    check("下发成功且板子回执", r.get("ok") is True and r.get("confirmed") is True,
          "ok=%s sent=%s confirmed=%s err=%s" % (r.get("ok"), r.get("sent"), r.get("confirmed"), r.get("error")))
    check("状态变成「已授权 + 有倒计时」",
          r["wake"]["enabled"] is True and r["wake"]["remain"] > 0, "remain=%s" % r["wake"]["remain"])
    fstate = call(FAKE + "/state")
    check("替身板子真的收到了 enable", fstate.get("wake_enabled") == 1, fstate.get("wake_enabled"))

    print("== 2. 叫醒一次（不用先开总开关也行）==")
    r = call(BACKEND + "/api/wake/now", {})
    check("叫醒命令发出去了", r.get("ok") is True, "sent=%s err=%s" % (r.get("sent"), r.get("error")))
    check("设备状态确实进入 Listening", r.get("woke") is True, "woke=%s" % r.get("woke"))

    print("== 2b. 一键待机（叫醒之后不用走过去按键）==")
    r = call(BACKEND + "/api/standby", {})
    check("待机命令发出去了", r.get("ok") is True, "sent=%s err=%s" % (r.get("sent"), r.get("error")))
    check("设备确实回到待机", r.get("asleep") is True, "asleep=%s" % r.get("asleep"))
    check("待机不影响授权状态", r["wake"]["enabled"] is True, r["wake"]["enabled"])

    print("== 2c. 音量调节 ==")
    call(BACKEND + "/api/volume", {"value": 60})
    r = call(BACKEND + "/api/volume", {"value": 35})
    check("调音量成功且板子回执", r.get("ok") is True and r.get("confirmed") is True,
          "ok=%s confirmed=%s 板子报回=%s" % (r.get("ok"), r.get("confirmed"), r.get("volume")))
    check("板子实际音量已变", call(FAKE + "/state").get("volume") == 35,
          call(FAKE + "/state").get("volume"))
    r2 = call(BACKEND + "/api/volume", {"value": 35})
    check("同值重复发不会重复下发（保护 flash）", r2.get("unchanged") is True and r2.get("sent") is False,
          "unchanged=%s sent=%s" % (r2.get("unchanged"), r2.get("sent")))

    print("== 3. 授权到期，后端自动收回 ==")
    ok, took = wait_for(lambda: call(BACKEND + "/api/wake").get("enabled") is False, grant + 12)
    check("到期后自动变成「未授权」", ok, "等了 %.1f 秒" % took)
    st = call(BACKEND + "/api/wake")
    check("倒计时归零", st.get("remain") == 0, st.get("remain"))
    ok, took = wait_for(lambda: call(FAKE + "/state").get("wake_enabled") == 0, 6)
    check("替身板子也真的关了（板子自到期生效）", ok, "等了 %.1f 秒" % took)

    print("== 4. 掉电复位后自动补发 ==")
    r = call(BACKEND + "/api/wake", {"enabled": True})
    check("重新授权成功", r.get("confirmed") is True, r.get("error"))
    call(FAKE + "/reset")
    check("模拟板子复位（板子这边变回 0）", call(FAKE + "/state").get("wake_enabled") == 0)
    ok, took = wait_for(lambda: call(BACKEND + "/api/wake").get("board") is True, 26)
    check("后端自动把授权补发回去", ok, "等了 %.1f 秒" % took)
    call(BACKEND + "/api/wake", {"enabled": False})

    print()
    if FAILS:
        print("结果：%d 项失败 → %s" % (len(FAILS), "；".join(FAILS)))
        return 1
    print("结果：全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
