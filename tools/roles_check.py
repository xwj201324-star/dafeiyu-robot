# -*- coding: utf-8 -*-
"""越界检查：按「域」判断这次提交该不该由这个角色做。

为什么要有它（2026-12-05）：
多个 Agent / 多个窗口同时干活，光靠"协议里写了谁改什么"没用——那还是自觉。
这个脚本把协议变成可执行的判据：**提交信息里带 `Agent: <角色>`，改了不属于自己的域就红。**

约定（和 协同协议.md 一致）：
    角色           允许改的域
    backend        backend / tools / contract / docs / firmware
    coordinator    docs
    frontend       frontend
    AYAN           （全部，主人不受限）

用法：
    python tools\\roles_check.py                      # 查暂存区（默认，pre-commit 用这条）
    python tools\\roles_check.py --paths a.py web/index.html --agent frontend   # 手动查一组文件
    python tools\\roles_check.py --msg-file .git/COMMIT_EDITMSG                # 指定提交信息文件

退出码：0 通过；1 越界或缺 `Agent:` 尾注。
"""

import argparse
import os
import re
import subprocess
import sys

# hook 里没有 PYTHONIOENCODING；Windows 控制台是 GBK，不设会把 ✓ 这类字符打崩（2026-12-05 踩过）
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GIT = "D:/esp/git/cmd/git.exe" if os.path.exists("D:/esp/git/cmd/git.exe") else "git"

# 角色 → 允许的域（和 协同协议.md 第二节一致；改这里必须同步改协议）
#
# 注意 backend 包含 frontend：它是**集成者**（负责验收与合并），必须能把别人改好的
# 前端文件提交上去。这个脚本管的是「提交/合并」权限，不是「改文件」权限——
# 改文件权限仍按 工程规范.md 三b，靠 diff 审查。2026-12-05 测试时因这里少了 frontend，
# 后端提交前端交付被自己拦下，才发现"提交权在后端"和"后端不许碰 web/"是矛盾的。
ROLE_DOMAINS = {
    "backend": {"backend", "tools", "contract", "docs", "frontend", "firmware"},
    "coordinator": {"docs"},
    "frontend": {"frontend"},
    "AYAN": {"backend", "tools", "contract", "docs", "frontend", "firmware"},
}

# 路径前缀 → 域（顺序敏感：先匹配先返回）
DOMAIN_RULES = [
    ("app.py", "backend"),
    ("web/", "frontend"),
    ("tools/", "tools"),
    ("robot/", "tools"),
    ("固件源码快照", "firmware"),
    ("固件备份", "firmware"),
    ("协同协议.md", "contract"),
    ("工程规范.md", "contract"),
    ("web/前端约定.md", "contract"),
    ("项目总览.md", "docs"),
    ("文档/", "docs"),
    ("工程手册/", "docs"),
    ("data_analysis/raw/", "data-forbidden"),
    ("data_analysis/live/", "data-forbidden"),
]

# 谁都不许提交这些（无论什么角色）
FORBIDDEN_ALWAYS = [
    "data_analysis/raw/",
    "auth.json",
    "device.json",
    "battery.json",
    ".sessions.json",
]


def domain_of(path):
    """按最长前缀匹配。

    坑（2026-12-05 测试发现）：规则表里 `web/` 写在 `web/前端约定.md` 前面时，
    契约文件会被误判成 frontend 域，于是后端提交契约就被自己拦了。
    按前缀长度从长到短匹配，更具体的规则永远优先。
    """
    p = path.replace("\\", "/")
    for pref, dom in sorted(DOMAIN_RULES, key=lambda x: -len(x[0])):
        if p == pref or p.startswith(pref):
            return dom
    if p.endswith(".md"):
        return "docs"
    return "unknown"


def staged_files():
    """暂存区文件列表。

    两个坑（2026-12-05 踩过，脚本在 hook 里直接崩）：
      1) 必须加 `-c core.quotepath=false`，否则中文路径被转义成 \346\226\207...
      2) 不能用 text=True 让 Python 猜编码（Windows 会按 cp936 解 UTF-8，中文路径直接抛异常），
         改为拿 bytes 自己按 utf-8 解。
    """
    out = subprocess.run([GIT, "-c", "core.quotepath=false", "diff", "--cached", "--name-only"],
                         cwd=ROOT, capture_output=True)
    return [x.strip() for x in out.stdout.decode("utf-8", "replace").splitlines() if x.strip()]


def read_agent(msg_file):
    """读角色，优先顺序：环境变量 DFY_AGENT → 提交信息里的 `Agent: xxx` 尾注。

    为什么要环境变量：用 `git commit -F 文件` 时，pre-commit 跑的那一刻
    `.git/COMMIT_EDITMSG` 里可能还是上一次提交的旧信息（2026-12-05 实际踩到：
    新消息写的是 backend，钩子读到的却是上一轮测试留下的 coordinator，于是把自己拦了）。
    `-m "..."` 的情况下 COMMIT_EDITMSG 是新的，所以两条路都保留。
    """
    env = os.environ.get("DFY_AGENT", "").strip()
    if env:
        return env
    if not msg_file or not os.path.isfile(msg_file):
        return ""
    with open(msg_file, encoding="utf-8", errors="ignore") as f:
        for line in f:
            m = re.match(r"^\s*Agent\s*:\s*([A-Za-z]+)\s*$", line)
            if m:
                return m.group(1)
    return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--paths", nargs="*", help="要检查的文件列表（默认用暂存区）")
    ap.add_argument("--agent", help="角色（不给就去 COMMIT_EDITMSG 里找 Agent: 尾注）")
    ap.add_argument("--msg-file", default=os.path.join(ROOT, ".git", "COMMIT_EDITMSG"))
    args = ap.parse_args()

    files = args.paths if args.paths else staged_files()
    if not files:
        print("[roles] 没有要检查的改动，跳过")
        return 0

    agent = (args.agent or read_agent(args.msg_file)).strip()
    if not agent:
        print("[roles] 缺 `Agent:` 尾注。请在提交信息里加一行，例如：")
        print("        Agent: backend      （后端 / 工具 / 契约 / 文档）")
        print("        Agent: frontend     （只改 web/）")
        print("        Agent: coordinator  （只改 .md 文档）")
        print("        Agent: AYAN         （主人本人，不受限）")
        return 1

    if agent not in ROLE_DOMAINS:
        print("[roles] 未知角色 %r；可用：%s" % (agent, "、".join(ROLE_DOMAINS)))
        return 1

    allowed = ROLE_DOMAINS[agent]
    bad_domain, bad_forbidden, unknown = [], [], []

    for f in files:
        p = f.replace("\\", "/")
        if any(p == x or p.startswith(x) for x in FORBIDDEN_ALWAYS):
            bad_forbidden.append(f)
            continue
        dom = domain_of(f)
        if dom == "data-forbidden":
            bad_forbidden.append(f)
        elif dom == "unknown":
            unknown.append(f)
        elif dom not in allowed:
            bad_domain.append((f, dom))

    if bad_forbidden:
        print("[roles] [X] 这些文件谁都不许提交：")
        for f in bad_forbidden:
            print("        %s" % f)
    if bad_domain:
        print("[roles] [X] 角色 %s 越界（不在它允许的域里）：" % agent)
        for f, dom in bad_domain:
            print("        %-40s 域=%s" % (f, dom))
        print("        角色 %s 允许的域：%s" % (agent, "、".join(sorted(allowed))))
    if unknown:
        print("[roles] ? 这些路径没登记域（先在 DOMAIN_RULES 里加规则）：")
        for f in unknown:
            print("        %s" % f)

    if bad_forbidden or bad_domain or unknown:
        print("[roles] 结论：拦截。改协议或改分工，不要 --no-verify 绕过。")
        return 1

    print("[roles] [OK] %d 个文件都在角色 %s 的域内" % (len(files), agent))
    return 0


if __name__ == "__main__":
    sys.exit(main())
