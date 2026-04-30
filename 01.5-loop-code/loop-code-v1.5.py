#!/usr/bin/env python3
"""
s01 Agent 循环（DeepSeek 版）v1.5 - 带YC彩色欢迎页 + 精确分词
"""

import os
import json
import time
import subprocess
import sys
from dotenv import load_dotenv
from openai import OpenAI

from components.yc_welcome import show_yc_welcome, RED, GRAY, YELLOW, DIM, RESET
from components.deepseek_tokenizer import count_messages as real_count_tokens

load_dotenv()

# -------------------------- 配置 --------------------------
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
BASE_URL = "https://api.deepseek.com"
MODEL_NAME = "deepseek-chat"
TOKEN_THRESHOLD = 50000
KEEP_RECENT = 3
TRANSCRIPT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".transcripts")
os.makedirs(TRANSCRIPT_DIR, exist_ok=True)

SYSTEM_PROMPT = (
    f"你现在位于目录：{os.getcwd()}\n"
    "你是一个命令行执行助手。\n"
    "用户输入命令后，使用 bash 工具执行。\n"
    "执行完用户请求的命令后，停止调用工具，直接返回完成结果给用户。\n"
    "不要自动执行额外的命令。"
)

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "bash",
            "description": "执行终端命令",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "要执行的 bash 命令"
                    }
                },
                "required": ["command"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "compact",
            "description": "手动压缩上下文。当对话过长时可以调用此工具来总结对话内容，释放上下文空间。",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    }
]

# -------------------------- micro_compact --------------------------
def micro_compact(messages: list) -> list:
    tool_results = [(i, msg) for i, msg in enumerate(messages) if msg.get("role") == "tool"]
    if len(tool_results) <= KEEP_RECENT:
        return messages
    for i, msg in tool_results[:-KEEP_RECENT]:
        if len(msg.get("content", "")) > 100:
            msg["content"] = "[Previous: used bash]"
    return messages

# -------------------------- auto_compact --------------------------
def auto_compact(messages: list, client: OpenAI) -> list:
    print(f"\n{YELLOW}[Context Compact] Token 超过 {TOKEN_THRESHOLD}，触发自动压缩...{RESET}")
    timestamp = int(time.time())
    transcript_path = os.path.join(TRANSCRIPT_DIR, f"transcript_{timestamp}.jsonl")
    with open(transcript_path, "w") as f:
        for msg in messages:
            f.write(json.dumps(msg, ensure_ascii=False, default=str) + "\n")
    print(f"{YELLOW}对话已保存到: {transcript_path}{RESET}")

    summary_prompt = (
        "请总结以下对话的主要内容，保留关键信息和结果，以便后续继续对话。\n"
        "只输出摘要内容，不要有其他解释。\n\n"
        + json.dumps(messages, ensure_ascii=False, default=str)[:80000]
    )

    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[{"role": "user", "content": summary_prompt}],
        max_tokens=2000,
    )
    summary = response.choices[0].message.content

    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"[Compressed from {len(messages)} messages]\n\n{summary}"},
    ]

# -------------------------- 安全 Bash --------------------------
def run_bash(command: str) -> str:
    dangerous = ["rm -rf /", "sudo", "shutdown", "reboot"]
    for bad in dangerous:
        if bad in command:
            return "错误：危险命令已被拦截"
    try:
        result = subprocess.run(
            command, shell=True, capture_output=True, text=True, timeout=60
        )
        output = result.stdout + result.stderr
        return output.strip() or "(无输出)"
    except subprocess.TimeoutExpired:
        return "错误：命令执行超时（60秒）"
    except Exception as e:
        return f"错误：{str(e)}"

# -------------------------- Agent 循环 --------------------------
def agent_loop(messages: list):
    client = OpenAI(api_key=DEEPSEEK_API_KEY, base_url=BASE_URL)

    while True:
        micro_compact(messages)

        token_count = real_count_tokens(messages)
        if token_count > TOKEN_THRESHOLD:
            messages[:] = auto_compact(messages, client)
        else:
            print(f"{DIM}[Token: {token_count}/{TOKEN_THRESHOLD}]{RESET}")

        response = client.chat.completions.create(
            model=MODEL_NAME,
            messages=messages,
            tools=TOOLS,
            temperature=0.1,
        )

        assistant_msg = response.choices[0].message
        messages.append(assistant_msg.model_dump(exclude_unset=True))

        if not assistant_msg.tool_calls:
            return

        tool_results = []
        manual_compact = False

        for tool_call in assistant_msg.tool_calls:
            tool_name = tool_call.function.name
            if tool_name == "compact":
                manual_compact = True
                tool_results.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": "[Compact triggered]"
                })
                continue

            args = json.loads(tool_call.function.arguments)
            cmd = args["command"]
            print(f"{YELLOW}$ {cmd}{RESET}")
            output = run_bash(cmd)
            print(output[:300] if len(output) > 300 else output)
            tool_results.append({
                "role": "tool",
                "tool_call_id": tool_call.id,
                "content": output
            })

        messages.extend(tool_results)

        if manual_compact:
            messages[:] = auto_compact(messages, client)

# -------------------------- CLI 入口 --------------------------
if __name__ == "__main__":
    if sys.platform == "win32":
        os.system("")

    show_yc_welcome()

    # 检查 API Key
    if not DEEPSEEK_API_KEY:
        print(f"{RED}⚠  未设置 DEEPSEEK_API_KEY{RESET}")
        print(f"{GRAY}   请创建 .env 文件并添加: DEEPSEEK_API_KEY=your_key{RESET}")
        print(f"{GRAY}   或直接设置环境变量: export DEEPSEEK_API_KEY=your_key{RESET}\n")
        sys.exit(1)

    chat_history = [{"role": "system", "content": SYSTEM_PROMPT}]

    while True:
        try:
            user_input = input(f"{RED}yc> {RESET}")
        except (KeyboardInterrupt, EOFError):
            break

        user_input = user_input.strip()
        if not user_input or user_input.lower() in ["q", "exit", "quit"]:
            print(f"{GRAY}再见！{RESET}")
            break

        chat_history.append({"role": "user", "content": user_input})
        agent_loop(chat_history)

        last_msg = chat_history[-1]
        if last_msg.get("content"):
            print(f"\n{GRAY}{last_msg['content']}{RESET}\n")