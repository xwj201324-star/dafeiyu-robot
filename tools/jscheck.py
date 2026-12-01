#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
前端脚本语法自检 —— 改完 web/index.html 交付前跑一遍。

为什么需要它：
    页面是单文件、一万多行内联 JS。改错一个符号，浏览器不会给任何提示，
    表现是"整页看着加载了但什么都不动"（WebSocket 不连、按钮按了没反应），
    2026-12-01 就因此白排查了一轮。

用法：
    python tools/jscheck.py          # 检查所有内联 <script> 块
    python tools/jscheck.py -v       # 连通过的块也打印

要点：
    · 只检查内联脚本，外链 <script src> 跳过
    · **先剥掉 HTML 注释再提取**：文件里有中文注释写着 "<script>" 字样，
      直接正则抓会把注释正文当代码，产生误报（踩过）。
    · node 路径：环境变量 NODE > DSH 运行时自带的 node > PATH 里的 node
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile

try:
    sys.stdout.reconfigure(errors="replace")
except Exception:
    pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "web", "index.html")
VERBOSE = "-v" in sys.argv

NODE_CANDIDATES = [
    os.environ.get("NODE", ""),
    r"C:\Users\Ayan\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\node\bin\node.exe",
    "node",
]


def find_node() -> str:
    for p in NODE_CANDIDATES:
        if not p:
            continue
        if os.path.isabs(p) and os.path.isfile(p):
            return p
        if not os.path.isabs(p):
            from shutil import which
            w = which(p)
            if w:
                return w
    return ""


def read(path: str) -> str:
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        return f.read()


def main() -> int:
    if not os.path.isfile(PAGE):
        print("找不到 web/index.html")
        return 1

    node = find_node()
    if not node:
        print("找不到 node（可用环境变量 NODE 指定），跳过检查")
        return 0

    src = read(PAGE)
    # 先剥 HTML 注释：注释里可能出现 "<script>" 字样，不剥会误抓
    stripped = re.sub(r"<!--.*?-->", "", src, flags=re.S)
    blocks = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", stripped, re.S)

    print("=" * 60)
    print("  前端脚本语法自检")
    print("=" * 60)
    print(f"  内联脚本块：{len(blocks)} 个   node：{os.path.basename(node)}")

    tmpdir = tempfile.mkdtemp(prefix="jscheck-")
    bad = 0
    for i, code in enumerate(blocks):
        if not code.strip():
            continue
        path = os.path.join(tmpdir, f"chunk{i}.js")
        with open(path, "w", encoding="utf-8") as f:
            f.write(code)
        r = subprocess.run([node, "--check", path], capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        if r.returncode != 0:
            bad += 1
            print(f"  [FAIL] 第 {i} 块（{len(code)} 字符）")
            for line in (r.stderr or "").strip().splitlines()[:6]:
                print("         " + line.strip())
        elif VERBOSE:
            print(f"  [PASS] 第 {i} 块（{len(code)} 字符）")

    print("-" * 60)
    if bad:
        print(f"  {bad} 块有语法错误 —— 修好再交付（页面会因为一处语法错误整体失效）。")
        return 1
    print("  全部通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
