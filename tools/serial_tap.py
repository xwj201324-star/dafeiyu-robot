# -*- coding: utf-8 -*-
"""抓原始串口：把板子 USB 串口上的每一行原样打出来（含 ESP_LOG 和 panic）。

为什么要这个工具：后端 app.py 只认以 "{" 开头的 JSON 遥测行（其余当噪声丢掉），
所以设备自己打的日志、尤其是**崩溃时的 panic backtrace**，在后端日志里完全看不到。
排查"喊一声就重启"这类问题，必须像这样抓原始字节。

用法（**必须先把 app.py 停掉，它占着串口**）：
    D:\\Aurabot\\work\\venv-monitor\\Scripts\\python.exe tools\\serial_tap.py COM7 90

输出：每行前面是相对开始时的秒数。
"""

import sys
import time

import serial


def main() -> int:
    port = sys.argv[1] if len(sys.argv) > 1 else "COM7"
    secs = float(sys.argv[2]) if len(sys.argv) > 2 else 60.0

    s = None
    for _ in range(20):                      # 等后端把串口让出来
        try:
            s = serial.Serial(port, 115200, timeout=0.2)
            break
        except Exception as e:
            print("[tap] 打开 %s 失败：%s（1 秒后重试）" % (port, e), flush=True)
            time.sleep(1.0)
    if s is None:
        print("[tap] 放弃：串口一直打不开", flush=True)
        return 1

    print("[tap] 开始抓 %s，%d 秒。现在去喊板子。" % (port, int(secs)), flush=True)
    t0 = time.time()
    last_beat = 0.0
    while True:
        el = time.time() - t0
        if el >= secs:
            break
        try:
            line = s.readline()
        except Exception as e:
            print("[tap] 读失败：%s" % e, flush=True)
            break
        if line:
            txt = line.decode("utf-8", "ignore").rstrip("\r\n")
            if txt.strip():
                print("%7.2fs %s" % (el, txt), flush=True)
        elif el - last_beat >= 5.0:
            last_beat = el
            print("[tap] ……还在听（%.0fs）" % el, flush=True)
    try:
        s.close()
    except Exception:
        pass
    print("[tap] 结束", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
