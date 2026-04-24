#!/usr/bin/env python3
"""
DeepSeek V3 分词器 — 轻量封装
使用 tokenizers 库加载本地 tokenizer.json，提供 count_tokens / encode 接口
"""

import os
from pathlib import Path

_TOKENIZER = None


def _load():
    global _TOKENIZER
    if _TOKENIZER is not None:
        return _TOKENIZER
    from tokenizers import Tokenizer

    model_dir = Path(__file__).parent.parent / "tokenizer"
    json_path = model_dir / "tokenizer.json"
    if not json_path.exists():
        raise FileNotFoundError(f"tokenizer.json 未找到，请确认路径: {json_path}")
    _TOKENIZER = Tokenizer.from_file(str(json_path))
    return _TOKENIZER


def encode(text: str) -> list:
    """返回 token id 列表"""
    tok = _load()
    return tok.encode(text).ids


def count_tokens(text: str) -> int:
    """返回文本的 token 数量"""
    return len(encode(text))


def count_messages(messages: list) -> int:
    """估算 messages 列表的总 token 数（含角色、工具调用等开销）"""
    total = 0
    for msg in messages:
        content = msg.get("content", "")
        if isinstance(content, list):
            for part in content:
                if isinstance(part, dict):
                    total += count_tokens(str(part.get("content", "")))
                else:
                    total += count_tokens(str(part))
        elif content:
            total += count_tokens(str(content))

        # 每条消息的角色字段 + overhead
        total += 4

        # tool_calls 开销
        if msg.get("tool_calls"):
            total += 8

    return total


if __name__ == "__main__":
    import sys
    text = sys.argv[1] if len(sys.argv) > 1 else "Hello, how are you?"
    print(f"文本: {text}")
    print(f"Token IDs: {encode(text)}")
    print(f"Token 数: {count_tokens(text)}")
