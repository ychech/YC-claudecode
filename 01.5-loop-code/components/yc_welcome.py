#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
YC Welcome - 模块化欢迎页面组件
可被其他脚本导入复用，提供构建块函数和完整欢迎页
"""

import os
import sys
from wcwidth import wcwidth

# ==================== ANSI 颜色 ====================
RED = "\033[38;2;224;100;100m"
ORANGE = "\033[38;2;220;160;100m"
GRAY = "\033[38;2;190;180;170m"
DIM = "\033[38;2;140;130;125m"
WHITE = "\033[38;2;255;255;255m"
CYAN = "\033[38;2;100;185;200m"
GREEN = "\033[38;2;120;200;120m"
YELLOW = "\033[33m"
RESET = "\033[0m"

# ==================== 边框字符 ====================
GEOMETRY = dict(
    TL="╭", TR="╮", BL="╰", BR="╯",
    HZ="─", VT="│",
)
_B = GEOMETRY

# ==================== 默认内容 ====================
QUICK_START = [
    ("/init", "创建 CLAUDE.md，为 YC 提供项目说明"),
    ("/help", "查看所有可用命令"),
    ("/config", "自定义模型、主题等配置"),
    ("/review", "检查当前分支的待定更改"),
]


def _ensure_ansi():
    if sys.platform == "win32":
        os.system("")


def _display_width(text: str) -> int:
    return sum(max(wcwidth(c), 0) for c in text)


def _strip_ansi(text: str) -> str:
    for code in (RED, GRAY, WHITE, DIM, CYAN, GREEN, YELLOW, ORANGE, RESET):
        text = text.replace(code, "")
    return text


# ==================== 边框实际显示宽度 ====================
# 在英文终端中边框符占 1 列，在 CJK 终端中可能占 2 列。
# wcwidth 会根据当前 locale 自动判断，此处动态取值。
_BW = {k: _display_width(v) for k, v in _B.items()}


def _line(content="", left=0, width=96):
    """生成单行: │{left_pad}{content}{right_pad}│"""
    plain = _strip_ansi(content)
    cw = _display_width(plain)
    inner = width - 2 * _BW["VT"]
    right = inner - left - cw
    if right < 0:
        right = 0
    return f"{RED}{_B['VT']}{RESET}{' ' * left}{content}{' ' * right}{RED}{_B['VT']}{RESET}"


def _empty(width=96):
    return _line("", 0, width)


# ==================== 构建块 ====================

def greeting_block(title="YC 代码助手 v0.15", width=96):
    """
    顶部边框嵌标题 + 居中「欢迎回来！」
    ╭─── YC 代码助手 v0.15 ─────────...──────────╮
    │                   欢迎回来！                │
    """
    inner = width - _BW["TL"] - _BW["TR"]

    tag = f"─── {title} "
    tag_dw = _display_width(tag)                 # 21

    # 剩余区域用 ─ 填充（需要考虑 ─ 的实际宽度）
    fill_dw = inner - tag_dw
    if fill_dw < 0:
        fill_dw = 0
    n_hz = fill_dw // _BW["HZ"]                  # 完整 ─ 的数量
    leftover = fill_dw - n_hz * _BW["HZ"]         # 无法被 ─ 整除的余数 → 空格

    top = (
        f"{RED}{_B['TL']}{RESET}"
        f"{DIM}{tag}{RESET}"
        f"{DIM}{_B['HZ'] * n_hz}{RESET}"
        f"{' ' * leftover}"
        f"{RED}{_B['TR']}{RESET}"
    )

    greet = f"{WHITE}欢迎回来！{RESET}"
    gw = _display_width(_strip_ansi(greet))       # 10
    lp = (inner - gw) // 2
    rp = inner - gw - lp
    return [top, _line(greet, lp, width)]


def cat_ascii_block(width=96):
    """YC 猫猫 ASCII 艺术块（居中），自带前后空行"""
    art = [
        "▗▄▄▄▄▄▄▄▄▖",        # dw 18
        " ▐█▛◉ ◉▜█▌ ",       # dw 19
        "▝▀▀▀YC▀▀▀▘",        # dw 18
    ]
    lines = [_empty(width)]
    inner = width - 2 * _BW["VT"]
    for line in art:
        cw = _display_width(line)
        total = inner - cw
        lp = total // 2
        rp = total - lp
        lines.append(
            f"{RED}{_B['VT']}{RESET}{' ' * lp}{RED}{line}{RESET}{' ' * rp}{RED}{_B['VT']}{RESET}"
        )
    lines.append(_empty(width))
    return lines


def section_header(title, width=96):
    """── 标题 ──"""
    return _line(f"{ORANGE}── {title} ──{RESET}", 2, width)


def command_item(cmd, desc, width=96):
    """命令条目: cmd  →  desc"""
    text = f"  {DIM}{cmd}{RESET}  {GRAY}→{RESET}  {DIM}{desc}{RESET}"
    return _line(text, 2, width)


def section_separator(width=96):
    """分隔线（两端留白）"""
    inner = width - 2 * _BW["VT"]
    left_pad = 3
    n_dw = inner - left_pad - left_pad          # 留给 ─ 的总显示宽度
    if n_dw < 0:
        n_dw = 0
    n_hz = n_dw // _BW["HZ"]
    leftover = n_dw - n_hz * _BW["HZ"]
    right_pad = inner - left_pad - n_hz * _BW["HZ"] - leftover
    return (
        f"{RED}{_B['VT']}{RESET}"
        f"{' ' * left_pad}{DIM}{_B['HZ'] * n_hz}{RESET}"
        f"{' ' * (leftover + right_pad)}"
        f"{RED}{_B['VT']}{RESET}"
    )


def quick_start_block(items=None, width=96):
    """快速入门区"""
    if items is None:
        items = QUICK_START
    lines = [section_header("快速入门", width)]
    for cmd, desc in items:
        lines.append(command_item(cmd, desc, width))
    lines.append(_empty(width))
    return lines


def status_block(items, bottom_info, width=96):
    """状态区"""
    lines = [section_header("状态", width)]
    for icon, label in items:
        text = f"      {icon} {label}"
        lines.append(_line(text, 0, width))
    lines.append(_empty(width))
    for info in bottom_info:
        lines.append(_line(f"       {DIM}{info}{RESET}", 0, width))
    return lines


def footer_block(width=96):
    """底部闭合框"""
    inner = width - _BW["BL"] - _BW["BR"]
    n = inner // _BW["HZ"]
    leftover = inner - n * _BW["HZ"]
    return [
        f"{RED}{_B['BL']}{RESET}"
        f"{DIM}{_B['HZ'] * n}{RESET}"
        f"{' ' * leftover}"
        f"{RED}{_B['BR']}{RESET}"
    ]


# ==================== 完整欢迎页 ====================

def build_welcome(
    title="YC 代码助手 v0.15",
    subtitle="v1.5 · DeepSeek Agent",
    width=96,
    status_items=None,
):
    """组装完整欢迎页"""
    cwd = os.getcwd()
    home = os.path.expanduser("~")
    cwd_tilde = cwd.replace(home, "~", 1) if cwd.startswith(home) else cwd

    parts = cwd_tilde.split("/")
    short_path = f"~/.../{parts[-1]}" if cwd_tilde.startswith("~/") and len(parts) > 3 else cwd_tilde

    if status_items is None:
        status_items = [
            (f"{GREEN}●{RESET}", f"{WHITE}已连接{RESET}"),
            (f"{CYAN}▸{RESET}", f"{GRAY}DeepSeek V3{RESET}"),
            (f"{CYAN}▸{RESET}", f"{GRAY}{short_path}{RESET}"),
        ]
    bottom_info = [
        "deepseek-chat · API 用量计费",
        cwd_tilde,
    ]

    lines = []
    lines.extend(greeting_block(title, width))
    lines.extend(cat_ascii_block(width))
    lines.extend(quick_start_block(width=width))
    lines.append(section_separator(width))
    lines.append(_empty(width))
    lines.extend(status_block(status_items, bottom_info, width))
    lines.extend(footer_block(width))
    return lines


def show_welcome(**kwargs):
    _ensure_ansi()
    for line in build_welcome(**kwargs):
        print(line)


def show_yc_welcome():
    cwd = os.getcwd()
    home = os.path.expanduser("~")
    cwd_tilde = cwd.replace(home, "~", 1) if cwd.startswith(home) else cwd
    parts = cwd_tilde.split("/")
    short_path = f"~/.../{parts[-1]}" if cwd_tilde.startswith("~/") and len(parts) > 3 else cwd_tilde
    show_welcome(
        title="YC 代码助手 v0.15",
        subtitle="v1.5 · DeepSeek Agent",
        width=96,
        status_items=[
            (f"{GREEN}●{RESET}", f"{WHITE}已连接{RESET}"),
            (f"{CYAN}▸{RESET}", f"{GRAY}DeepSeek V3{RESET}"),
            (f"{CYAN}▸{RESET}", f"{GRAY}{short_path}{RESET}"),
        ],
    )


if __name__ == "__main__":
    show_yc_welcome()
