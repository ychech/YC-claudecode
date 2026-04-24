#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
YC Welcome - 模块化欢迎页面组件
可被其他脚本导入复用，提供构建块函数和完整欢迎页
"""

import os
import sys

# ==================== ANSI 颜色（优化版） ====================
RED = "\033[38;2;224;100;100m"       # Claude 红 — 主色调，暖而不刺眼
ORANGE = "\033[38;2;220;160;100m"    # 暖橙 — 提示 / 高亮
GRAY = "\033[38;2;190;180;170m"      # 暖灰 — 次要文本
DIM = "\033[38;2;140;130;125m"       # 暗灰 — 状态栏 / 装饰
WHITE = "\033[38;2;255;255;255m"     # 白 — 标题
CYAN = "\033[38;2;100;185;200m"      # 柔和青 — 图标
GREEN = "\033[38;2;120;200;120m"     # 柔和绿 — ok 状态
YELLOW = "\033[33m"                  # 黄 — 命令输出（兼容 ANSI）
RESET = "\033[0m"

# ==================== 边框字符 ====================
GEOMETRY = dict(
    TL="╭", TR="╮", BL="╰", BR="╯",
    HZ="─", VT="│",
)
_B = GEOMETRY  # shorthand


def _ensure_ansi():
    if sys.platform == "win32":
        os.system("")


# ==================== 构建块 ====================

def header_block(title="YC Code Assistant", subtitle="v1.5 · DeepSeek Agent", width=50):
    """顶部标题栏块"""
    inner = width - 2
    return [
        f"{RED}{_B['TL']}{_B['HZ'] * inner}{_B['TR']}{RESET}",
        f"{RED}{_B['VT']}{RESET} {WHITE}{title}{RESET}{' ' * (inner - 1 - len(title))}{RED}{_B['VT']}{RESET}",
        f"{RED}{_B['VT']}{RESET} {DIM}{subtitle}{RESET}{' ' * (inner - 1 - len(subtitle))}{RED}{_B['VT']}{RESET}",
        f"{RED}{_B['VT']}{RESET}{DIM}{_B['HZ'] * inner}{RESET}{RED}{_B['VT']}{RESET}",
    ]


def ascii_block(width=50):
    """YC ASCII 艺术块（红字，紧贴左右壁）"""
    art = [
        "██╗   ██╗ ██████╗",
        "╚██╗ ██╔╝██╔════╝",
        " ╚████╔╝ ██║     ",
        "  ╚██╔╝  ██║     ",
        "   ██║   ╚██████╗",
        "   ╚═╝    ╚═════╝",
    ]
    inner = width - 2
    lines = []
    for line in art:
        pad = inner - 2 - len(line)  # 左右各留 1 格空格
        if pad < 0:
            pad = 0
        lines.append(f"{RED}{_B['VT']}{RESET} {RED}{line}{RESET}{' ' * pad} {RED}{_B['VT']}{RESET}")
    return lines


def _display_width(text: str) -> int:
    """计算字符串在终端中的显示宽度（CJK/emoji 算 2）"""
    w = 0
    i = 0
    while i < len(text):
        cp = ord(text[i])
        if cp > 0xFFFF:
            w += 2
            i += 2
        elif cp > 0x7F:
            w += 2
            i += 1
        else:
            w += 1
            i += 1
    return w


def status_block(items, width=50):
    """
    状态信息块 — 带独立灰色内框
    items: [(icon_colored_str, label_colored_str), ...]
    """
    inner = width - 2
    box_w = inner - 4  # 内框宽度（左右各空 2 格）
    if box_w < 10:
        box_w = 10

    lines = []
    lines.append(f"{RED}{_B['VT']}{RESET}{' ' * inner}{RED}{_B['VT']}{RESET}")
    lines.append(
        f"{RED}{_B['VT']}{RESET}  {DIM}{_B['TL']}{_B['HZ'] * (box_w - 2)}{_B['TR']}{RESET}  "
        f"{RED}{_B['VT']}{RESET}"
    )

    for icon, label in items:
        text = f"{icon} {label}"
        plain = text
        for code in (RED, GRAY, WHITE, DIM, CYAN, GREEN, YELLOW, ORANGE, RESET):
            plain = plain.replace(code, "")
        free = box_w - 2 - _display_width(plain)
        if free < 0:
            free = 0
        lines.append(
            f"{RED}{_B['VT']}{RESET}  {DIM}{_B['VT']}{RESET} {text}{' ' * free} {DIM}{_B['VT']}{RESET}  "
            f"{RED}{_B['VT']}{RESET}"
        )

    lines.append(
        f"{RED}{_B['VT']}{RESET}  {DIM}{_B['BL']}{_B['HZ'] * (box_w - 2)}{_B['BR']}{RESET}  "
        f"{RED}{_B['VT']}{RESET}"
    )
    lines.append(f"{RED}{_B['VT']}{RESET}{' ' * inner}{RED}{_B['VT']}{RESET}")
    return lines


def footer_block(width=50):
    """底部闭合框"""
    return [f"{RED}{_B['BL']}{_B['HZ'] * (width - 2)}{_B['BR']}{RESET}"]


def bottom_bar(width=50):
    """Claude 风格底部状态栏"""
    line = f"{DIM}{_B['HZ'] * width}{RESET}"
    return [
        line,
        f"{DIM}Hashing... (0m 12s · ↑ 0 tokens · thought for 0s){RESET}",
        f"{DIM}💡 使用 /btw 快速提问，不打断AI工作{RESET}",
        "",
    ]


# ==================== 完整欢迎页 ====================

def build_welcome(
    title="YC Code Assistant",
    subtitle="v1.5 · DeepSeek Agent",
    width=50,
    status_items=None,
):
    if status_items is None:
        cwd = os.getcwd()
        if len(cwd) > 26:
            cwd = ".." + cwd[-24:]
        status_items = [
            (f"{GREEN}●{RESET}", f"{WHITE}状态: Connected{RESET}"),
            (f"{CYAN}▸{RESET}", f"{GRAY}模型: DeepSeek V3{RESET}"),
            (f"{CYAN}▸{RESET}", f"{GRAY}地址:{cwd}{RESET}"),
        ]

    lines = []
    lines.extend(header_block(title, subtitle, width))
    lines.extend(ascii_block(width))
    lines.extend(status_block(status_items, width))
    lines.extend(footer_block(width))
    lines.extend(bottom_bar(width))
    return lines


def show_welcome(**kwargs):
    _ensure_ansi()
    for line in build_welcome(**kwargs):
        print(line)


def show_yc_welcome():
    cwd = os.getcwd()
    if len(cwd) > 26:
        cwd = ".." + cwd[-24:]
    show_welcome(
        title="YC Code Assistant",
        subtitle="v1.5 · DeepSeek Agent",
        width=50,
        status_items=[
            (f"{GREEN}●{RESET}", f"{WHITE}状态: Connected{RESET}"),
            (f"{CYAN}▸{RESET}", f"{GRAY}模型: DeepSeek V3{RESET}"),
            (f"{CYAN}▸{RESET}", f"{GRAY}{cwd}{RESET}"),
        ],
    )


if __name__ == "__main__":
    show_yc_welcome()
