#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
生成 PWA 图标（不依赖任何外部素材，避免假 logo）。

配色取自控制台自己的 CSS 变量：
    背景 #05060a（全黑底）  主色 #00e5ff（霓虹青）
字形用系统里的微软雅黑，纯文字「鱼」——这是这个项目唯一的身份符号，
比拿一张界面截图当图标清楚得多。

用法：
    python tools/make_icons.py
输出：
    web/icons/icon-192.png         普通图标
    web/icons/icon-512.png         普通图标（大）
    web/icons/icon-512-maskable.png  安卓自适应图标（满幅底 + 中心安全区）
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "web" / "icons"

BG = (5, 6, 10, 255)          # #05060a
CYAN = (0, 229, 255, 255)     # #00e5ff
GLOW = (0, 229, 255, 60)

FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyhbd.ttc",   # 微软雅黑 Bold
    r"C:\Windows\Fonts\msyh.ttc",     # 微软雅黑
    r"C:\Windows\Fonts\simhei.ttf",   # 黑体
]


def load_font(size: int) -> ImageFont.FreeTypeFont:
    for p in FONT_CANDIDATES:
        if Path(p).is_file():
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    raise SystemExit("找不到可用中文字体（试过：" + ", ".join(FONT_CANDIDATES) + "）")


def draw_glyph(img: Image.Image, cx: int, cy: int, font: ImageFont.FreeTypeFont) -> None:
    d = ImageDraw.Draw(img)
    box = d.textbbox((0, 0), "鱼", font=font)
    w, h = box[2] - box[0], box[3] - box[1]
    # 垂直居中要扣掉字形上下的空白（CJK 字体 baseline 偏下）
    x = cx - w / 2 - box[0]
    y = cy - h / 2 - box[1]
    d.text((x, y), "鱼", font=font, fill=CYAN)


def rounded(size: int, radius: int, fill) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=fill)
    return img


def make_icon(size: int) -> Image.Image:
    img = rounded(size, radius=int(size * 0.19), fill=BG)
    # 描一圈很细的青色边，让图标在深色壁纸/浅色壁纸上都能分辨
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([1, 1, size - 2, size - 2], radius=int(size * 0.19),
                        outline=(0, 229, 255, 110), width=max(1, size // 170))
    draw_glyph(img, size // 2, size // 2, load_font(int(size * 0.62)))
    return img


def make_maskable(size: int) -> Image.Image:
    """满幅底（不被圆角裁掉），字形缩到中心 ~56%，落在安全区内"""
    img = Image.new("RGBA", (size, size), BG)
    draw_glyph(img, size // 2, size // 2, load_font(int(size * 0.46)))
    return img


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    big = make_icon(512)
    big.save(OUT / "icon-512.png")
    big.resize((192, 192), Image.LANCZOS).save(OUT / "icon-192.png")
    make_maskable(512).save(OUT / "icon-512-maskable.png")
    for f in ("icon-192.png", "icon-512.png", "icon-512-maskable.png"):
        print(f"  {f}  {(OUT / f).stat().st_size} B")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
