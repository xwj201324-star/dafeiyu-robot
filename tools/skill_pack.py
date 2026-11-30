#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
把 工程手册/ 打包成 DSH 技能插件（config-only bundle），并可选安装到本机 profile。

唯一源码是 工程手册/ 目录；dist/ 里的东西全部是生成物，不要手改。

用法：
    python tools/skill_pack.py build        # 只生成 dist/dfy-engineering-playbook/
    python tools/skill_pack.py verify       # 检查生成物是否完整（不安装）
    python tools/skill_pack.py install      # 生成 + 装进 %USERPROFILE%\\.dsh\\profiles\\desktop
    python tools/skill_pack.py uninstall    # 从 profile 撤掉（package.json 从 .bak 恢复）
    python tools/skill_pack.py uninstall --keep-pkg  # 只删 node_modules 里的包，不动 package.json

安装/卸载都要重启 DSH 才生效。
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
HANDBOOK = ROOT / "工程手册"
PKG_NAME = "dfy-engineering-playbook"
SKILL_NAME = "dfy-engineering-playbook"
DIST = ROOT / "dist" / PKG_NAME
PROFILE = Path(os.environ.get("DSH_PROFILE_DIR") or (Path.home() / ".dsh" / "profiles" / "desktop"))
PROFILE_PKG = PROFILE / "package.json"
INSTALLED = PROFILE / "node_modules" / PKG_NAME

# 手册正文（顺序即生成顺序）；SKILL.md 是技能入口，其余是四篇正文 + 索引
DOCS = ["SKILL.md", "README.md", "01-取证式调试.md", "02-硬件与供电.md",
        "03-文档与流程.md", "04-工具坑.md"]

PACKAGE_JSON = {
    "name": PKG_NAME,
    "version": "1.0.0",
    "private": True,
    "description": "大肥鱼工程手册：取证式排错、硬件供电、文档防漂移、工具坑（DSH skill bundle）",
    "license": "MIT",
    "main": "./index.js",
    "files": [
        "index.js",
        "cordis.patch.yml",
        ".agents/skills/%s/" % SKILL_NAME,
    ],
    "engines": {"node": ">=20.17.0"},
    "dsh": {"bundle": {"patch": "./cordis.patch.yml"}},
}

INDEX_JS = """'use strict';

// 纯配置型 bundle：技能注册全部在 cordis.patch.yml 里。
// 加载器仍会解析包入口，所以这里必须存在，且不做任何事
// （不要在 apply 里再注册一遍 provider，会重复）。
exports.name = '%s';
exports.apply = function apply() {};
""" % PKG_NAME

PATCH_YML = """# dfy-engineering-playbook —— 纯技能 bundle（无 JS 逻辑、无 MCP、无服务端）。
#
# 它只做一件事：把包内 .agents/skills/dfy-engineering-playbook 注册成一个
# agent skill（走 in-box 插件 @deepseek-ai/dsh-skill-filesystem 的隔离实例）。
#
# 为什么用 includeDefaultRoots: false —— 只看本包目录，不去扫预设/全局的其它技能，
# 避免和其它 bundle 抢 providerName 或重复注册。
# 路径表达式在激活时求值 `!!js`，可访问 ctx.baseUrl（该 profile 目录的 file:// URL），
# 所以包无论装在哪个 profile 下都能解析到自己的文件。
# Windows 必须用 fileURLToPath 而不是 pathname（后者会给出 /C:/ 双盘符）。
- insert:
    - id: dfy-playbook-skill-fs
      name: '@deepseek-ai/dsh-skill-filesystem'
      config:
        providerName: dfy-playbook
        includeDefaultRoots: false
        customSkillDirs:
          - !!js "process.getBuiltinModule('node:url').fileURLToPath(new URL('node_modules/%s/.agents/skills/%s', baseUrl))"
""" % (PKG_NAME, SKILL_NAME)


def read(p: Path) -> str:
    return p.read_text(encoding="utf-8-sig")


def write(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")


# ---------------------------------------------------------------- build
def build() -> Path:
    if not HANDBOOK.is_dir():
        raise SystemExit("找不到 工程手册/ 目录")
    missing = [d for d in DOCS if not (HANDBOOK / d).is_file()]
    if missing:
        raise SystemExit("工程手册 缺文件：" + ", ".join(missing))

    if DIST.exists():
        shutil.rmtree(DIST)

    skill_dir = DIST / ".agents" / "skills" / SKILL_NAME
    for d in DOCS:
        write(skill_dir / d, read(HANDBOOK / d))

    write(DIST / "package.json", json.dumps(PACKAGE_JSON, ensure_ascii=False, indent=2) + "\n")
    write(DIST / "index.js", INDEX_JS)
    write(DIST / "cordis.patch.yml", PATCH_YML)

    lic = ROOT / "LICENSE"
    if lic.is_file():
        shutil.copyfile(lic, DIST / "LICENSE")

    write(DIST / "README.md", f"""# {PKG_NAME}

「大肥鱼」项目的工程手册，打包成 DSH（DeepSeek Harness）技能。

装好后，任何会话只要碰上「掉电 / 连不上 / 改了没效果 / 文档和现实对不上」这类现场，
就会加载这本手册里的 32 条带证据的案例与固定排查顺序。

## 内容

| 文件 | 内容 |
|---|---|
| `SKILL.md` | 技能入口：何时用、五条铁律、使用纪律 |
| `01-取证式调试.md` | 先分层再动手、假绿证伪、并发 vs 环境 |
| `02-硬件与供电.md` | 电账、占空比上限、烧录顺序、假传感器 |
| `03-文档与流程.md` | 文档防漂移、检查的边界、版本两条线、红线 |
| `04-工具坑.md` | PowerShell / git / 串口 / 编码 / 大单文件 |

## 安装（本机）

```powershell
python tools/skill_pack.py install
```

它会：① 生成这个包；② 拷到 `~/.dsh/profiles/<profile>/node_modules/`；
③ 在 profile 的 `package.json` 里登记依赖与 bundle（原文件备份为 `.bak`）。
装完技能目录通常当场更新；没出现就重启 DSH。

## 卸载

```powershell
python tools/skill_pack.py uninstall
```

## 手工安装（给不想跑脚本的人）

把本目录整体拷到 `<profile>/node_modules/{PKG_NAME}/`，
然后在 `<profile>/package.json` 的 `dsh.profile.bundles` 数组里加一行
`"{PKG_NAME}"`，重启 DSH。
""")
    return DIST


# ---------------------------------------------------------------- verify
def verify() -> int:
    bad = []
    need = [DIST / "package.json", DIST / "index.js", DIST / "cordis.patch.yml"]
    need += [DIST / ".agents" / "skills" / SKILL_NAME / d for d in DOCS]
    for p in need:
        if not p.is_file():
            bad.append("缺 " + str(p.relative_to(ROOT)))

    # SKILL.md 的 frontmatter 必须有 name / description，否则不会被正确索引
    skill_md = DIST / ".agents" / "skills" / SKILL_NAME / "SKILL.md"
    if skill_md.is_file():
        text = read(skill_md)
        parts = text.split("---")
        if not text.startswith("---") or len(parts) < 3:
            bad.append("SKILL.md frontmatter 格式不对（必须以 --- 开头并闭合）")
        else:
            for key in ("name:", "description:"):
                if key not in parts[1]:
                    bad.append("SKILL.md frontmatter 缺 " + key)

    yml = (DIST / "cordis.patch.yml")
    if yml.is_file():
        t = read(yml)
        if f"node_modules/{PKG_NAME}/.agents/skills/{SKILL_NAME}" not in t:
            bad.append("cordis.patch.yml 里的路径和包名/技能名对不上")
        if "dsh-skill-filesystem" not in t:
            bad.append("cordis.patch.yml 没有注册 skill-filesystem")

    # 生成物必须和源码同步
    for d in DOCS:
        src, dst = HANDBOOK / d, DIST / ".agents" / "skills" / SKILL_NAME / d
        if src.is_file() and dst.is_file() and read(src) != read(dst):
            bad.append(f"{d} 与 工程手册/ 不一致（重新 build）")

    if bad:
        print("FAIL")
        for b in bad:
            print("  - " + b)
        return 1
    print(f"OK  {DIST.relative_to(ROOT)}  ({len(need)} 个文件齐全，与源码同步)")
    return 0


# ---------------------------------------------------------------- install
def install() -> int:
    build()
    if verify() != 0:
        print("生成物不合格，已中止安装。")
        return 1
    if not PROFILE.is_dir():
        print(f"找不到 profile：{PROFILE}")
        return 1

    if INSTALLED.exists():
        shutil.rmtree(INSTALLED)
    shutil.copytree(DIST, INSTALLED)
    print(f"已拷贝 -> {INSTALLED}")

    raw = read(PROFILE_PKG)
    bak = PROFILE_PKG.with_suffix(".json.bak-dfy-playbook")
    if not bak.exists():
        bak.write_text(raw, encoding="utf-8")          # 备份只在第一次做，避免覆盖好版本
        print(f"已备份 -> {bak.name}")

    data = json.loads(raw)
    changed = []

    deps = data.setdefault("dependencies", {})
    spec = "file:" + DIST.as_posix()
    if deps.get(PKG_NAME) != spec:
        deps[PKG_NAME] = spec
        changed.append("dependencies")

    bundles = data.setdefault("dsh", {}).setdefault("profile", {}).setdefault("bundles", [])
    if PKG_NAME not in bundles:
        bundles.append(PKG_NAME)
        changed.append("dsh.profile.bundles")

    if changed:
        PROFILE_PKG.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("已登记：" + ", ".join(changed))
    else:
        print("已经是登记状态，无需改动。")

    print("\n装好了。技能目录通常当场就更新（2026-11-30 实测：装完本会话即可用）；")
    print("若没出现，再完全退出 DSH 重开。")
    print("万一启动异常，在终端跑这一句恢复：")
    print(f'  python "{ROOT / "tools" / "skill_pack.py"}" uninstall')
    return 0


# ---------------------------------------------------------------- uninstall
def uninstall(keep_pkg: bool = False) -> int:
    if INSTALLED.exists():
        shutil.rmtree(INSTALLED)
        print(f"已删除 {INSTALLED}")
    else:
        print("node_modules 里没有它，跳过。")

    if keep_pkg:
        print("按要求保留 package.json 不动。")
        return 0

    bak = PROFILE_PKG.with_suffix(".json.bak-dfy-playbook")
    if bak.is_file():
        PROFILE_PKG.write_text(read(bak), encoding="utf-8")
        print(f"package.json 已从 {bak.name} 恢复")
    else:
        print("没有备份可恢复；如需手工清理，删掉 package.json 里的 "
              f"{PKG_NAME} 依赖和 bundles 条目即可。")
    print("重启 DSH 后技能即消失。")
    return 0


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    cmd = args[0] if args else "build"
    if cmd == "build":
        build()
        return verify()
    if cmd == "verify":
        return verify()
    if cmd == "install":
        return install()
    if cmd == "uninstall":
        return uninstall("--keep-pkg" in sys.argv)
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
