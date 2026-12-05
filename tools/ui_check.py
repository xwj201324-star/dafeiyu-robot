# -*- coding: utf-8 -*-
"""控制台 UI 的机器可查部分（零依赖）。

为什么有这个脚本：
2026-12-04 新增「崩溃与留证」卡片时，第一版是 fixed 浮层，把「叫醒一次 / 一键待机」
两个按钮整个盖住了 —— 截图看不出来，人眼也未必注意，但按钮点不动。
从那以后有个约定：**凡是新加浮层/卡片，必须过一遍控件遮挡检查。**

这个脚本只做"不需要浏览器"的那部分（HTTP 层）。需要真浏览器的那两条
（9 个控件 elementFromPoint、三态白屏）放在 web/前端约定.md 里，是 5 行可粘代码。

用法：
    python tools\\ui_check.py                  # 默认查 http://127.0.0.1:8000
    python tools\\ui_check.py --base http://172.21.222.142:8000
退出码：0 全过；1 有失败（便于以后接 CI）
"""

import argparse
import json
import sys
import urllib.error
import urllib.request

DEFAULT_BASE = "http://127.0.0.1:8000"

# 页面里必须出现的东西（缺一个说明前端补丁被改坏了）
REQUIRED_MARKERS = [
    ("急停 STOP", "急停按钮（最高优先级控件）"),
    ("一键待机", "唤醒卡里的待机按钮"),
    ("叫醒一次", "唤醒卡里的叫醒按钮"),
    ("crashMount", "崩溃留证卡片的挂载点"),
    ("crash-css", "崩溃卡片样式块"),
    ("crash-js", "崩溃卡片脚本块"),
]


def get(url, timeout=6):
    req = urllib.request.Request(url, headers={"User-Agent": "dfy-ui-check"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read()


def get_json(url, timeout=6):
    code, body = get(url, timeout)
    return code, json.loads(body.decode("utf-8", "ignore"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=DEFAULT_BASE)
    args = ap.parse_args()
    base = args.base.rstrip("/")

    passed, failed = [], []

    def check(name, fn):
        try:
            detail = fn()
            passed.append((name, detail))
            print("  [PASS] %s —— %s" % (name, detail))
        except AssertionError as e:
            failed.append((name, str(e)))
            print("  [FAIL] %s —— %s" % (name, e))
        except Exception as e:                     # 网络/解析异常也算失败，但要区分原因
            failed.append((name, "%s: %s" % (type(e).__name__, e)))
            print("  [FAIL] %s —— %s" % (name, e))

    print("=" * 56)
    print("  控制台 UI 检查（HTTP 层）  目标 %s" % base)
    print("=" * 56)

    def backend():
        code, h = get_json(base + "/api/health")
        assert code == 200, "health 返回 %s" % code
        assert h.get("ok") is True, "ok 不是 true"
        return "mode=%s 串口=%s" % (h.get("mode"), h.get("serial_connected"))

    def page_markers():
        code, body = get(base + "/")
        assert code == 200, "首页返回 %s" % code
        html = body.decode("utf-8", "ignore")
        missing = [w for w, _ in REQUIRED_MARKERS if w not in html]
        assert not missing, "页面缺少：%s" % "、".join(missing)
        return "%d 个关键标记都在（%.0f KB）" % (len(REQUIRED_MARKERS), len(body) / 1024.0)

    def crashes_shape():
        code, d = get_json(base + "/api/crashes")
        assert code == 200, "crashes 返回 %s" % code
        for k in ("count", "keep", "items"):
            assert k in d, "缺字段 %s" % k
        assert isinstance(d["items"], list), "items 不是数组"
        assert d["count"] >= len(d["items"]), "count 与 items 不一致"
        for it in d["items"]:
            for k in ("file", "time", "reason"):
                assert k in it, "留证条目缺字段 %s" % k
            assert "suspect" in it, "缺 suspect 字段（假数据判据靠它）"
        n_bad = sum(1 for it in d["items"] if it.get("suspect"))
        return "count=%d 返回=%d 可疑=%d" % (d["count"], len(d["items"]), n_bad)

    def storage_shape():
        code, d = get_json(base + "/api/storage")
        assert code == 200, "storage 返回 %s" % code
        live = d.get("live") or {}
        for k in ("rows", "size_kb", "errors"):
            assert k in live, "live 缺字段 %s" % k
        assert "crashes" in d, "缺 crashes 汇总"
        return "落盘 rows=%s errors=%s" % (live.get("rows"), live.get("errors"))

    def snapshot_shape():
        code, d = get_json(base + "/api/snapshot")
        assert code == 200, "snapshot 返回 %s" % code
        for k in ("status", "uptime", "motor_pwm"):
            assert k in d, "snapshot 缺字段 %s" % k
        return "status=%s pwm=%s" % (d.get("status"), d.get("motor_pwm"))

    check("后端可达", backend)
    check("页面关键标记", page_markers)
    check("/api/crashes 结构", crashes_shape)
    check("/api/storage 结构", storage_shape)
    check("/api/snapshot 结构", snapshot_shape)

    print("-" * 56)
    print("  通过 %d 项，失败 %d 项" % (len(passed), len(failed)))
    print("")
    print("  下面两条**必须用真浏览器**（脚本查不了，5 行代码在 web/前端约定.md）：")
    print("    1) 9 个控件 elementFromPoint → 确认没被任何卡片/浮层遮挡")
    print("    2) 三态白屏检查：留证 0 条 / 有数据 / 后端整站 503")
    print("")

    if failed:
        for n, why in failed:
            print("  ✗ %s：%s" % (n, why))
        return 1
    print("  全部通过。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
