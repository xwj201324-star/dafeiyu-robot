#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
大肥鱼 V1.0 · 遥测数据分析脚本
====================================================

读取大屏「导出 CSV 数据」得到的文件，生成三联图并打印统计摘要。

用法
----
    # 1. 装依赖（只需一次）
    pip install pandas matplotlib

    # 2. 直接跑（默认读同目录的 sample_telemetry.csv）
    python analyze_telemetry.py

    # 3. 或者指定文件
    python analyze_telemetry.py --csv "C:\\path\\dfy_telemetry_20261130_190000.csv"

输出
----
    robot_telemetry_report.png   三联图（保存到当前工作目录）
    终端打印：平均延迟 / 最大电压跌落 / 最常触发状态 / 总运行时间

CSV 列（由 app.py 的 /api/export.csv 产生）
    time_iso, ts, mode, voltage_v, distance_cm, status, emotion,
    wifi_rssi_dbm, memory_pct, pwm_left, pwm_right, latency_ms,
    uptime_s, drive, warning
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # 无界面后端：脚本直接出图，不需要弹窗

import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

# ============================================================ 配置
# 默认数据文件：和本脚本放在同一目录。换文件时改这里，或者用 --csv 传参。
CSV_PATH = Path(__file__).with_name("sample_telemetry.csv")
OUTPUT_IMAGE = "robot_telemetry_report.png"

# 配色（沿用大屏的赛博风格）
BG = "#05060a"
PANEL = "#0a1018"
FG = "#c6d8e8"
GRID = "#1b2836"
CYAN = "#00e5ff"
PURPLE = "#a855f7"
GREEN = "#22ff88"
YELLOW = "#ffcc33"
RED = "#ff2d55"

REQUIRED_COLUMNS = [
    "time_iso", "voltage_v", "status", "emotion",
    "wifi_rssi_dbm", "pwm_left", "pwm_right", "latency_ms", "uptime_s",
]

# 中文字体：Windows 优先微软雅黑，其次黑体，最后退回 DejaVu（无非中文时可用）
plt.rcParams.update({
    "font.sans-serif": ["Microsoft YaHei", "SimHei", "DejaVu Sans"],
    "font.family": "sans-serif",
    "axes.unicode_minus": False,      # 负号显示成正号方块的老问题
    "figure.facecolor": BG,
    "savefig.facecolor": BG,
    "axes.facecolor": PANEL,
    "axes.edgecolor": GRID,
    "axes.labelcolor": FG,
    "axes.titlecolor": FG,
    "text.color": FG,
    "xtick.color": "#8fa4b8",
    "ytick.color": "#8fa4b8",
    "grid.color": GRID,
    "grid.linestyle": "--",
    "grid.linewidth": 0.6,
    "legend.facecolor": PANEL,
    "legend.edgecolor": GRID,
    "figure.autolayout": False,
})


# ============================================================ 读取
def load_data(csv_path: Path) -> pd.DataFrame:
    """读取并清洗遥测 CSV。"""
    if not csv_path.exists():
        raise FileNotFoundError(
            f"找不到数据文件：{csv_path}\n"
            f"请确认路径，或在命令行用 --csv 指定。"
        )

    # utf-8-sig：文件带 BOM（Excel 兼容），不带会读出 \ufeff 前缀
    df = pd.read_csv(csv_path, encoding="utf-8-sig")

    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"CSV 缺少列：{missing}\n实际列：{list(df.columns)}")

    # 时间列：time_iso 优先，解析失败就退回 ts（unix 秒）
    if "time_iso" in df.columns:
        df["time"] = pd.to_datetime(df["time_iso"], errors="coerce")
    if "time" not in df.columns or df["time"].isna().all():
        df["time"] = pd.to_datetime(df["ts"], unit="s", errors="coerce")

    df = df.dropna(subset=["time"]).sort_values("time").reset_index(drop=True)
    if df.empty:
        raise ValueError("CSV 里没有有效数据行")

    # 数值列强制转 float（坏值变 NaN，不影响整体）
    num_cols = ["voltage_v", "latency_ms", "wifi_rssi_dbm", "pwm_left",
                "pwm_right", "uptime_s", "distance_cm", "memory_pct"]
    for col in num_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    df["elapsed_s"] = (df["time"] - df["time"].iloc[0]).dt.total_seconds()
    return df


# ============================================================ 统计
def summarize(df: pd.DataFrame) -> dict:
    """算统计摘要，返回 dict 便于后续复用。"""
    v = df["voltage_v"].dropna()
    lat = df["latency_ms"].dropna()

    v_max, v_min = (float(v.max()), float(v.min())) if not v.empty else (float("nan"),) * 2
    drop = v_max - v_min
    drop_at = ""
    if not v.empty:
        idx = v.idxmin()
        drop_at = df.loc[idx, "time"].strftime("%H:%M:%S")

    status_counts = df["status"].fillna("Unknown").value_counts()
    top_status = status_counts.index[0]
    top_ratio = status_counts.iloc[0] / len(df) * 100

    wall = float((df["time"].iloc[-1] - df["time"].iloc[0]).total_seconds())
    try:
        uptime_span = float(df["uptime_s"].dropna().max() - df["uptime_s"].dropna().min())
    except Exception:
        uptime_span = wall

    running = df[df["pwm_left"].fillna(0) > 0]
    return {
        "rows": len(df),
        "avg_latency": float(lat.mean()) if not lat.empty else float("nan"),
        "p95_latency": float(lat.quantile(0.95)) if not lat.empty else float("nan"),
        "max_latency": float(lat.max()) if not lat.empty else float("nan"),
        "v_max": v_max,
        "v_min": v_min,
        "v_drop": drop,
        "v_drop_at": drop_at,
        "top_status": top_status,
        "top_ratio": float(top_ratio),
        "status_counts": status_counts,
        "wall_seconds": wall,
        "uptime_span": uptime_span,
        "motor_on_ratio": len(running) / len(df) * 100 if len(df) else 0.0,
        "rssi_mean": float(df["wifi_rssi_dbm"].dropna().mean()) if df["wifi_rssi_dbm"].notna().any() else float("nan"),
    }


def fmt_duration(seconds: float) -> str:
    """秒 → 1小时02分03秒"""
    s = int(max(0, seconds))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if h:
        return f"{h}小时{m:02d}分{sec:02d}秒"
    if m:
        return f"{m}分{sec:02d}秒"
    return f"{sec}秒"


def print_summary(stats: dict, csv_path: Path) -> None:
    line = "=" * 62
    print(line)
    print(f"  大肥鱼 · 遥测数据统计摘要")
    print(f"  文件：{csv_path.name}    样本：{stats['rows']} 帧")
    print(line)
    print(f"  平均延迟      : {stats['avg_latency']:8.1f} ms"
          f"   （P95 {stats['p95_latency']:.1f} ms / 最大 {stats['max_latency']:.1f} ms）")
    print(f"  最大电压跌落  : {stats['v_drop']:8.3f} V"
          f"   （{stats['v_max']:.2f} V → {stats['v_min']:.2f} V，最低点 {stats['v_drop_at']}）")
    print(f"  最常触发状态  : {stats['top_status']:>8s}"
          f"   （占 {stats['top_ratio']:.1f}%）")
    print(f"  总运行时间    : {fmt_duration(stats['uptime_span']):>12s}"
          f"   （数据跨度 {fmt_duration(stats['wall_seconds'])}）")
    print(f"  平均信号强度  : {stats['rssi_mean']:8.1f} dBm")
    print(f"  电机输出占比  : {stats['motor_on_ratio']:8.1f} %"
          f"   （PWM > 0 的帧占全部样本）")
    print(line)
    print("  状态分布：")
    for name, cnt in stats["status_counts"].items():
        pct = cnt / stats["rows"] * 100
        bar = "█" * max(1, int(pct / 3))
        print(f"    {name:<12s} {cnt:5d} 帧  {pct:5.1f}%  {bar}")
    print(line)


# ============================================================ 绘图
def plot_all(df: pd.DataFrame, stats: dict, out_path: Path) -> None:
    """三联图：PWM 控制习惯 / 网络-延迟相关 / 电压波动。"""
    t = df["time"]
    fig, axes = plt.subplots(3, 1, figsize=(13, 10), sharex=True,
                             gridspec_kw={"hspace": 0.32})
    fig.suptitle("大肥鱼 V1.0 · 遥测数据分析报告", fontsize=17, fontweight="bold",
                 color=FG, y=0.965)

    # ---------- 图 1：PWM ----------
    ax1 = axes[0]
    ax1.plot(t, df["pwm_left"], color=CYAN, linewidth=1.4, label="左轮 PWM")
    ax1.plot(t, df["pwm_right"], color=PURPLE, linewidth=1.4, label="右轮 PWM", alpha=0.9)
    ax1.fill_between(t, 0, df["pwm_left"].fillna(0), color=CYAN, alpha=0.12)
    ax1.fill_between(t, 0, df["pwm_right"].fillna(0), color=PURPLE, alpha=0.10)
    ax1.set_ylim(-5, 105)
    ax1.set_ylabel("PWM 输出 (%)")
    ax1.set_title("① 控制习惯 · 左右轮 PWM 输出", loc="left", fontsize=12, pad=8)
    ax1.legend(loc="upper right", fontsize=9, framealpha=0.3)
    ax1.grid(True, axis="y")

    # ---------- 图 2：延迟 + 信号强度（双轴） ----------
    ax2 = axes[1]
    ax2.plot(t, df["latency_ms"], color=YELLOW, linewidth=1.2, label="延迟 latency")
    ax2.set_ylabel("延迟 (ms)", color=YELLOW)
    ax2.tick_params(axis="y", labelcolor=YELLOW)
    ax2.axhline(stats["avg_latency"], color=YELLOW, linestyle=":", linewidth=1, alpha=0.7)

    ax2b = ax2.twinx()
    ax2b.plot(t, df["wifi_rssi_dbm"], color=GREEN, linewidth=1.0, alpha=0.85, label="信号 RSSI")
    ax2b.set_ylabel("信号强度 (dBm)", color=GREEN)
    ax2b.tick_params(axis="y", labelcolor=GREEN)
    ax2b.set_ylim(-95, -25)

    ax2.set_title("② 网络状况 · 延迟与 WiFi 信号强度", loc="left", fontsize=12, pad=20)
    lines = ax2.get_lines() + ax2b.get_lines()
    labels = [ln.get_label() for ln in lines]
    # 图例贴在标题右侧同一行，避免压住数据
    ax2.legend(lines, labels, loc="lower right", bbox_to_anchor=(1, 1.0, 0, 0.1),
               ncol=2, fontsize=9, framealpha=0.25, borderaxespad=0)
    ax2.grid(True, axis="y")

    # ---------- 图 3：电压 ----------
    ax3 = axes[2]
    ax3.plot(t, df["voltage_v"], color="#4da3ff", linewidth=1.0, alpha=0.45, label="电压原始值")
    roll = df["voltage_v"].rolling(window=10, min_periods=1).mean()
    ax3.plot(t, roll, color=CYAN, linewidth=2.0, label="10 帧滑动平均")
    ax3.axhline(4.8, color=RED, linestyle="--", linewidth=1.0, alpha=0.8, label="4.80 V 警戒线")

    if stats["v_min"] == stats["v_min"]:  # 不是 NaN
        idx = df["voltage_v"].idxmin()
        ax3.scatter([t.iloc[idx]], [stats["v_min"]], s=70, color=RED, zorder=5,
                    label=f"最低 {stats['v_min']:.2f} V")
        ax3.annotate(f"{stats['v_min']:.2f} V",
                     xy=(t.iloc[idx], stats["v_min"]),
                     xytext=(14, 12), textcoords="offset points",
                     color=RED, fontsize=10, fontweight="bold")

    ax3.set_ylabel("电压 (V)")
    ax3.set_title("③ 供电质量 · 电压波动", loc="left", fontsize=12, pad=8)
    ax3.legend(loc="lower left", fontsize=9, framealpha=0.3, ncol=3)
    ax3.grid(True, axis="y")

    # X 轴：时间格式
    ax3.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M:%S"))
    ax3.set_xlabel("时间")
    for lbl in ax3.get_xticklabels():
        lbl.set_rotation(0)

    fig.text(0.01, 0.005,
             f"数据：{Path(df.attrs.get('source', '')).name or 'telemetry.csv'}"
             f"   ·   {stats['rows']} 帧   ·   平均延迟 {stats['avg_latency']:.0f} ms"
             f"   ·   电压范围 {stats['v_min']:.2f}~{stats['v_max']:.2f} V",
             fontsize=9, color="#6f8296")

    fig.savefig(out_path, dpi=150, bbox_inches="tight", facecolor=BG)
    plt.close(fig)


# ============================================================ 入口
def latest_export(base: Path | None = None) -> Path:
    """找 data_analysis/raw 下最新的一份导出（点「导出 CSV」时后端会自动存一份）。"""
    raw = (base or Path(__file__).parent) / "raw"
    files = sorted(raw.glob("dfy_telemetry_*.csv"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        raise FileNotFoundError(f"{raw} 里还没有导出的 CSV —— 先在大屏点一次「导出 CSV 数据」")
    return files[0]


def main() -> int:
    parser = argparse.ArgumentParser(description="大肥鱼遥测数据分析")
    parser.add_argument("--csv", default=str(CSV_PATH), help=f"CSV 文件路径（默认 {CSV_PATH.name}）")
    parser.add_argument("--latest", action="store_true", help="自动使用 data_analysis/raw 下最新的一份导出")
    parser.add_argument("--out", default=OUTPUT_IMAGE, help=f"输出图片（默认 {OUTPUT_IMAGE}）")
    args = parser.parse_args()

    try:
        csv_path = latest_export() if args.latest else Path(args.csv).expanduser().resolve()
    except FileNotFoundError as e:
        print(f"[错误] {e}", file=sys.stderr)
        return 1
    try:
        df = load_data(csv_path)
    except (FileNotFoundError, ValueError) as e:
        print(f"[错误] {e}", file=sys.stderr)
        return 1

    df.attrs["source"] = csv_path.name
    stats = summarize(df)
    print_summary(stats, csv_path)

    out_path = Path(args.out).resolve()
    plot_all(df, stats, out_path)
    print(f"图表已保存：{out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
