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
    """按 DeepSeek chat format 精确计算 token 数

    格式: <|im_start|>role\\n{content}<|im_end|>\\n ...
    tool_calls 格式: <|im_start|>assistant\\n{content}<|tool_calls|>...<|im_end|>\\n
    """
    parts = []
    for msg in messages:
        role = msg.get("role", "user")
        content = msg.get("content", "")
        tool_calls = msg.get("tool_calls")

        if isinstance(content, list):
            # 多模态 / 多 part 消息
            text_parts = []
            for part in content:
                if isinstance(part, dict):
                    text_parts.append(str(part.get("content", "")))
                else:
                    text_parts.append(str(part))
            content = "\n".join(text_parts)
        elif content:
            content = str(content)
        else:
            content = ""

        if tool_calls:
            # assistant 消息带 tool_calls
            tc_parts = []
            for tc in tool_calls:
                fn = tc.get("function", {})
                tc_parts.append(
                    f"<|tool_call|>{fn.get('name', '')}\n{fn.get('arguments', '')}"
                )
            tc_block = "<|tool_calls|>" + "".join(tc_parts)
            parts.append(f"<|im_start|>{role}\n{content}{tc_block}<|im_end|>\n")
        else:
            parts.append(f"<|im_start|>{role}\n{content}<|im_end|>\n")

    return count_tokens("".join(parts))


if __name__ == "__main__":
    import sys
    text = sys.argv[1] if len(sys.argv) > 1 else "Hello, how are you?"
    print(f"文本: {text}")
    print(f"Token IDs: {encode(text)}")
    print(f"Token 数: {count_tokens(text)}")
