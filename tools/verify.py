# -*- coding: utf-8 -*-
"""一条命令跑完所有门禁（给"验收"用，不是给"开发"用）。

为什么要有它：
之前验收要依次跑 check.py / jscheck.py / ui_check.py / roles_check.py 四条命令，
漏跑一条就可能是假绿（2026-12-04 就有过一次"以为验过了"）。
现在一条：`python tools\\verify.py`，任何一项红就整体红。

借用 Vibe Kanban 的思路（每个任务自动跑检查再回给 Agent），但不抄它的
`--dangerously-skip-permissions`——这台机器有服务、串口和真机器人。

用法：
    python tools\\verify.py            # 全跑
    python tools\\verify.py --no-ui    # 后端没起时跳过 UI 检查
"""

import argparse
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable


def run(name, args, expect_ok=True):
    """跑一条命令，返回 (通过?, 摘要)。"""
    proc = subprocess.run([PY] + args, cwd=ROOT, capture_output=True)
    out = (proc.stdout + proc.stderr).decode("utf-8", "replace")
    ok = (proc.returncode == 0) == expect_ok
    tail = ""
    for line in reversed(out.strip().splitlines()):
        s = line.strip()
        if s and not set(s) <= set("-="):
            tail = s
            break
    return ok, tail, out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-ui", action="store_true", help="跳过 UI 检查（后端没起时）")
    args = ap.parse_args()

    checks = [
        ("一致性门禁 check.py", ["tools/check.py"], True),
        ("前端脚本语法 jscheck.py", ["tools/jscheck.py"], True),
        ("越界检查 roles_check.py（负向自测）",
         ["tools/roles_check.py", "--paths", "app.py", "--agent", "frontend"], False),
    ]
    if not args.no_ui:
        checks.append(("UI HTTP 层 ui_check.py", ["tools/ui_check.py"], True))

    print("=" * 60)
    print("  全套验收（一条命令）")
    print("=" * 60)

    failed = []
    for name, cmd, expect_ok in checks:
        ok, tail, out = run(name, cmd, expect_ok)
        shown = "通过" if ok else "失败"
        if not expect_ok:
            shown += "（本项要求被拦，被拦才算通过）"
        print("  [%s] %s —— %s" % ("PASS" if ok else "FAIL", name, shown))
        if not ok:
            failed.append((name, out))

    print("-" * 60)
    if failed:
        for name, out in failed:
            print("\n--- %s 的输出（最后 15 行）---" % name)
            for line in out.strip().splitlines()[-15:]:
                print("  " + line)
        print("\n结论：有 %d 项失败，不能提交。" % len(failed))
        return 1
    print("结论：全部通过。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
