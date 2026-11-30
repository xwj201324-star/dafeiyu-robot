#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
验收清单生成器 —— 改完东西跑一下，它会告诉你「这次动了什么、你需要亲手验哪几件」。

用法：
    python tools/acceptance.py            # 看未提交的改动
    python tools/acceptance.py --last     # 看最后一次提交改了什么
"""

from __future__ import annotations

import subprocess
import sys

try:
    sys.stdout.reconfigure(errors="replace")
except Exception:
    pass


ROOT = r"D:\桌面文件\大肥鱼"
GIT = r"D:\esp\git\cmd\git.exe"


def git(*args: str) -> str:
    r = subprocess.run([GIT, "-C", ROOT, "-c", "core.quotepath=false", *args],
                       capture_output=True, text=True, encoding="utf-8", errors="ignore")
    # 只去掉尾部空白：git status 的第一行以空格开头（" M 路径"），
    # 用 .strip() 会吃掉状态位的空格，导致路径少一个字符。
    return r.stdout.rstrip()


def changed_files(last: bool) -> list[str]:
    if last:
        # 用 --name-status 才能识别「纯改名」，避免把搬文件误判成改动
        out = git("diff", "--name-status", "HEAD~1", "HEAD")
        res = []
        for ln in out.splitlines():
            parts = ln.split("\t")
            if len(parts) < 2:
                continue
            st = parts[0].strip()
            path = parts[-1].strip()          # 改名时最后一段是新路径
            if st == "D":
                continue                       # 删文件不涉及验收
            if st.startswith("R") and st.endswith("100"):
                continue                       # 纯改名、内容没变，不用验
            res.append(path)
        return res
    out = git("status", "--porcelain")
    lines = []
    for ln in out.splitlines():
        if not ln.strip():
            continue
        p = ln[3:].strip()
        if " -> " in p:
            p = p.split(" -> ")[-1]
        lines.append(p)
    return lines


# 规则：命中文件 -> 输出验收项
def rule_backend(f):
    return f == "app.py"


def rule_frontend(f):
    return f.endswith("web/index.html")


def rule_firmware(f):
    return f.startswith("固件源码快照") or f.endswith((".cc", ".h")) and "main/" in f


def rule_wiring(f):
    return "接线表" in f


def rule_analysis(f):
    return f.startswith("data_analysis/")


def rule_enclosure(f):
    return f.startswith("外壳/")


def rule_docs(f):
    return f.endswith(".md") or f.endswith(".png")


RULES = [
    (rule_backend, "后端 app.py", [
        "python tools/check.py 全绿",
        "重启后端，/api/health 返回 200",
        "按一次摇杆（或 curl /api/control）确认有回执",
    ], "项目总览.md 第五节"),
    (rule_frontend, "控制台前端", [
        "Ctrl+F5 强刷（缓存会让你看到旧版）",
        "顶部四灯是否与实际一致（串口/WiFi/设备）",
        "摇杆按住能连续动、松手停",
        "录制 -> 回放 有状态反馈",
        "导出 CSV 能下载",
        "拉窄窗口看手机布局有没有溢出",
    ], "项目总览.md 第六节"),
    (rule_firmware, "固件", [
        "**必须重新编译并烧录**（只改源码不烧录 = 没生效）",
        "烧录前按掉电源模块（避免双供电）",
        "烧完测：屏幕亮 -> 轮子转 -> 控制台能连上",
        "重新导出 .patch 到固件源码快照（check.py 第 1 项会查）",
    ], "复现指南.md B7"),
    (rule_wiring, "接线/引脚", [
        "对照实物一根一根核（文档对了不代表线对了）",
        "改引脚后必须重新烧录固件，否则还是旧映射",
        "通电前先测 5V 轨与共地",
    ], "硬件/接线表.md 第十节"),
    (rule_analysis, "数据分析", [
        "python analyze_telemetry.py --latest 能出图",
        "图片里的中文没有方块",
        "统计数字和上一次对比没有离奇变化",
    ], "data_analysis/analyze_telemetry.py"),
    (rule_enclosure, "外壳", [
        "打印时确认「校准尺 50mm」实测是 50mm",
        "尺寸变了要重新量 5 个实测值（接线表之外）",
    ], "外壳/外壳装配说明.md"),
    (rule_docs, "文档", [
        "python tools/check.py 的第 8 项（内链）通过",
        "从「从这里开始.md」点一遍，确保路径没断",
    ], "从这里开始.md"),
]


def main() -> int:
    last = "--last" in sys.argv
    files = changed_files(last)

    head = git("log", "-1", "--oneline")
    stat = git("diff", "--shortstat", "HEAD~1", "HEAD") if last else git("diff", "--shortstat")

    print("=" * 62)
    print("  验收清单 —— " + ("最后一次提交" if last else "当前未提交改动"))
    print("=" * 62)
    if head:
        print("  提交：", head)
    print("  改动：", stat or "（无）")
    print()

    if not files:
        print("  没有改动。")
        return 0

    print("  涉及文件：")
    for f in files[:20]:
        print("    -", f)
    if len(files) > 20:
        print(f"    … 另 {len(files) - 20} 个")
    print()

    hits = []
    for matcher, name, items, doc in RULES:
        matched = [f for f in files if matcher(f)]
        if matched:
            hits.append((name, items, doc, matched))

    if not hits:
        print("  未命中已知类别，按一般改动处理。")
        return 0

    print("  我这边会先做的（自动）：")
    print("    [ ] python tools/check.py")
    print("    [ ] 后端若在跑，确认 /api/health 正常")
    print()

    print("  需要你亲手验收：")
    for i, (name, items, doc, matched) in enumerate(hits, 1):
        print(f"  {i}. 【{name}】{'、'.join(matched[:3])}" + ("…" if len(matched) > 3 else ""))
        for it in items:
            print(f"       [ ] {it}")
        print(f"       依据：{doc}")
        print()

    print("  ⚠ 清单过一遍之前，不要认为这次改动已经完成。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
