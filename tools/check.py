#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
工程一致性自检 —— 提交前跑一遍。

解决的问题：「代码改了、文档还是旧的」这类不同步错误。
只要有一项不过，退出码非 0，git 会拒绝提交（见 .git/hooks/pre-commit）。

用法：
    python tools/check.py          # 跑检查
    python tools/check.py -v       # 附带详细信息
"""

from __future__ import annotations

import os
import re
import subprocess
import sys

try:
    sys.stdout.reconfigure(errors="replace")
except Exception:
    pass


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ESP = r"D:\esp\xiaozhi-esp32"
GIT = r"D:\esp\git\cmd\git.exe"
SNAP = os.path.join(ROOT, "固件源码快照-2026-11-30")
BOARD_CFG = os.path.join(ESP, "main", "boards", "bread-compact-wifi-lcd", "config.h")

VERBOSE = "-v" in sys.argv

results: list[tuple[str, bool, str]] = []


def read(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8-sig", errors="ignore") as f:
            return f.read()
    except FileNotFoundError:
        return ""


def run(cmd: list[str], cwd: str | None = None) -> str:
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="ignore")
    return (r.stdout or "") + (r.stderr or "")


# ---------------------------------------------------------------- 1. 固件快照
def check_firmware_snapshot():
    if not os.path.isdir(ESP):
        return False, f"找不到固件源码树：{ESP}"
    if not os.path.isdir(SNAP):
        return False, "找不到固件快照目录"
    out = run([GIT, "-C", ESP, "-c", "core.quotepath=false", "status", "--porcelain"])
    changed = []
    for line in out.splitlines():
        if not line.strip():
            continue
        p = line[3:].strip()
        if " -> " in p:
            p = p.split(" -> ")[-1]
        changed.append(p.replace("\\", "/"))

    missing = []
    for p in changed:
        if not p.startswith("main/"):
            continue
        if not os.path.isfile(os.path.join(SNAP, p)):
            missing.append(p)

    if missing:
        return False, "固件有改动但没进快照：" + ", ".join(missing[:5])
    return True, f"{len(changed)} 个改动全部已快照"


# ---------------------------------------------------------------- 2. 引脚一致
def check_pins():
    if not os.path.isfile(BOARD_CFG):
        return False, f"找不到板级配置：{BOARD_CFG}"
    cfg = read(BOARD_CFG)
    pins = dict(re.findall(r"#define\s+(\w+)\s+GPIO_NUM_(\d+|NC)", cfg))

    # 接线表是"引脚"的权威单一事实源（总览只做引用），所以只认接线表
    wiring = read(os.path.join(ROOT, "硬件", "接线表.md"))
    if not wiring:
        return False, "找不到 硬件/接线表.md"

    want = [
        "MOTOR_L_IN1", "MOTOR_L_IN2", "MOTOR_R_IN1", "MOTOR_R_IN2",
        "DISPLAY_CLK_PIN", "DISPLAY_MOSI_PIN", "DISPLAY_CS_PIN", "DISPLAY_DC_PIN", "DISPLAY_RST_PIN",
        "AUDIO_I2S_MIC_GPIO_WS", "AUDIO_I2S_MIC_GPIO_SCK", "AUDIO_I2S_MIC_GPIO_DIN",
        "AUDIO_I2S_SPK_GPIO_DOUT", "AUDIO_I2S_SPK_GPIO_BCLK", "AUDIO_I2S_SPK_GPIO_LRCK",
        "TOUCH_BUTTON_GPIO", "BUILTIN_LED_GPIO",
    ]
    bad = []
    checked = 0
    for key in want:
        val = pins.get(key)
        if val is None or val == "NC":
            continue
        checked += 1
        if not re.search(rf"(?<!\d){re.escape(val)}(?!\d)", wiring):
            bad.append(f"{key}={val}")

    if bad:
        return False, "接线表里找不到这些引脚（配置改过但文档没同步）：" + ", ".join(bad)
    return True, f"{checked} 个引脚在接线表中均可查到"


# ---------------------------------------------------------------- 3. 版本号
def check_version():
    app = read(os.path.join(ROOT, "app.py"))
    m = re.search(r'"version":\s*"([\d.]+)"', app)
    if not m:
        return False, "app.py 里找不到 version 字段"
    ver = m.group(1)
    total = read(os.path.join(ROOT, "项目总览.md"))
    readme = read(os.path.join(ROOT, "README.md"))

    if f"console {ver}" not in total.lower():
        return False, f"项目总览里没写 `console {ver}`（app.py 是 {ver}）"
    if "Console 1.0" not in readme and "console 1.0" not in readme.lower():
        return False, "README 里没写控制台版本号 Console 1.0"
    return True, f"控制台版本 {ver} 三处一致"


# ---------------------------------------------------------------- 4. 前端补丁
def check_frontend_patches():
    html = read(os.path.join(ROOT, "web", "index.html"))
    if not html:
        return False, "找不到 web/index.html"
    markers = {
        "右侧留白 236px": "padding-right: 236px",
        "三态徽章": "WiFi 无线",
        "摇杆安全锁": "HOLD_MAX_MS",
        "遥控面板": 'id="ctlDock"',
        "扩展2（四灯/录制/电量/CSV/声波）": "[扩展 2]",
        "聊天指令提示": "输入指令试试",
        "PWA 清单": 'rel="manifest"',
        "手机布局补丁5": 'id="tune-css"',
        "防误触补丁": 'id="touch-guard"',
    }
    missing = [name for name, pat in markers.items() if pat not in html]
    if missing:
        return False, "前端补丁丢失：" + ", ".join(missing)
    return True, f"{len(markers)} 处补丁全部在位"


# ---------------------------------------------------------------- 5. API 路由
def check_api_routes():
    app = read(os.path.join(ROOT, "app.py"))
    routes = set(re.findall(r'@app\.(?:get|post)\("([^"]+)"\)', app))
    if not routes:
        return False, "app.py 里没解析到任何路由"
    total = read(os.path.join(ROOT, "项目总览.md"))
    missing = sorted(r for r in routes if r not in total)
    if missing:
        return False, "这些路由没写进项目总览：" + ", ".join(missing)
    return True, f"{len(routes)} 个路由都已在文档中登记"


# ---------------------------------------------------------------- 6. 运行时文件
def check_runtime_files():
    out = run([GIT, "-C", ROOT, "-c", "core.quotepath=false", "ls-files"])
    files = [f.strip() for f in out.splitlines() if f.strip()]
    # 反例要按"类别"想，不能只按"文件名"想：2026-12-04 中继口令 relay-token.txt
    # 被提交进公开仓库，就是因为下面只列了 device.json / battery.json。
    bad = [f for f in files
           if f in ("device.json", "battery.json")
           or f.startswith("data_analysis/raw/")
           or f.startswith("robot/relay/") and (
               f.endswith(".log") or "token" in f.lower()
               or f.startswith("robot/relay/dsh-port"))
           or f.endswith((".mp4", ".wav", ".env"))
           or f.endswith(".token")]
    if bad:
        return False, "运行时/私有文件被提交进 git：" + ", ".join(bad[:5])
    return True, f"{len(files)} 个受控文件里无运行时产物"


# ---------------------------------------------------------------- 7. 语法
def check_syntax():
    targets = ["app.py", os.path.join("data_analysis", "analyze_telemetry.py")]
    # tools/ 下的脚本也要编译（它们自己出语法错时，检查会连着一起崩）
    tools_dir = os.path.join(ROOT, "tools")
    if os.path.isdir(tools_dir):
        targets += [os.path.join("tools", f) for f in sorted(os.listdir(tools_dir))
                    if f.endswith(".py")]
    bad = []
    for rel in targets:
        path = os.path.join(ROOT, rel)
        if not os.path.isfile(path):
            continue
        r = subprocess.run([sys.executable, "-m", "py_compile", path],
                           capture_output=True, text=True, encoding="utf-8", errors="ignore")
        if r.returncode != 0:
            bad.append(rel)
    if bad:
        return False, "语法错误：" + ", ".join(bad)
    return True, f"{len(targets)} 个 Python 文件编译通过"


# ---------------------------------------------------------------- 8. 文档内链
def check_md_links():
    """文档里写的相对链接必须真能打开（文件挪了位置最容易断）"""
    from pathlib import Path
    root = Path(ROOT)
    bad = []
    count = 0
    skip_dirs = {"归档", ".git", "node_modules", "build"}
    for md in root.rglob("*.md"):
        if any(p in skip_dirs for p in md.parts):
            continue
        text = read(str(md))
        for m in re.finditer(r"\[[^\]]*\]\(([^)\s]+)\)", text):
            target = m.group(1).strip()
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            target = target.split("#")[0]
            if not target:
                continue
            count += 1
            p = (md.parent / target).resolve()
            if not p.exists():
                bad.append(f"{md.relative_to(root)} -> {target}")
    if bad:
        return False, "文档链接失效：" + "; ".join(bad[:5])
    return True, f"{count} 个文档内链全部有效"


# ---------------------------------------------------------------- 9. 工程手册
def check_handbook():
    """经验条目必须四段齐全（现象/证据/结论/最后验证），否则等于没记"""
    hb = os.path.join(ROOT, "工程手册")
    if not os.path.isdir(hb):
        return False, "找不到 工程手册/ 目录"
    must = ["README.md", "01-取证式调试.md", "02-硬件与供电.md",
            "03-文档与流程.md", "04-工具坑.md"]
    lost = [f for f in must if not os.path.isfile(os.path.join(hb, f))]
    if lost:
        return False, "工程手册缺文件：" + ", ".join(lost)

    fields = ("**现象", "**证据", "**结论", "**最后验证")
    entries = 0
    bad = []
    for name in must[1:]:
        text = read(os.path.join(hb, name))
        parts = text.split("\n### ")
        for block in parts[1:]:
            title = block.splitlines()[0].strip()
            entries += 1
            miss = [f for f in fields if f not in block.split("\n## ")[0]]
            if miss:
                bad.append(f"{name}「{title[:12]}」缺 " + "/".join(m[2:] for m in miss))
    if bad:
        return False, "条目格式不全：" + "; ".join(bad[:4])
    return True, f"{entries} 条经验全部四段齐全"


# ---------------------------------------------------------------- 主流程
CHECKS = [
    ("1 固件快照是否落后", check_firmware_snapshot),
    ("2 引脚与文档一致", check_pins),
    ("3 版本号一致", check_version),
    ("4 前端补丁完整", check_frontend_patches),
    ("5 API 路由已登记", check_api_routes),
    ("6 运行时文件未入库", check_runtime_files),
    ("7 Python 语法", check_syntax),
    ("8 文档内链有效", check_md_links),
    ("9 工程手册条目格式", check_handbook),
]


def main() -> int:
    print("=" * 60)
    print("  工程一致性自检")
    print("=" * 60)
    failed = 0
    for name, fn in CHECKS:
        try:
            ok, detail = fn()
        except Exception as e:  # 单项异常不该让整个检查崩掉
            ok, detail = False, f"检查异常：{e}"
        flag = "PASS" if ok else "FAIL"
        print(f"  [{flag}] {name}")
        if not ok or VERBOSE:
            print(f"         {detail}")
        if not ok:
            failed += 1

    print("-" * 60)
    if failed:
        print(f"  {failed} 项未通过 —— 修好再提交。")
        return 1
    print("  全部通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
