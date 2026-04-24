#!/usr/bin/env python3
"""
s02: Tool Use（多工具版）
核心思想：
加工具 = 加 handler + 加 schema
循环永远不变
"""

import os
import json
import subprocess
from pathlib import Path
from openai import OpenAI
from dotenv import load_dotenv
from redis.commands.search.reducers import count

load_dotenv()

# ==================== 配置 ====================
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
BASE_URL = "https://api.deepseek.com"
MODEL_NAME = "deepseek-chat"

WORKDIR = Path.cwd()  # 工作目录沙箱

SYSTEM_PROMPT = f"""
你在目录: {WORKDIR}
你是代码助手。
可用工具：bash, read_file, write_file, edit_file。
不要解释，直接完成任务。
"""

# ==================== s02 新增：多工具定义 ====================
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "bash",
            "description": "执行命令",
            "parameters": {
                "type": "object",
                "properties": {"command": {"type": "string"}},
                "required": ["command"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "读取文件",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "limit": {"type": "integer"}
                },
                "required": ["path"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "写入文件",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string"}
                },
                "required": ["path", "content"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "edit_file",
            "description": "编辑文件（替换旧文本）",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "old_text": {"type": "string"},
                    "new_text": {"type": "string"}
                },
                "required": ["path", "old_text", "new_text"]
            }
        }
    }
]

# ==================== s02 新增：安全路径 ====================
"""
把用户提供的相对路径转换成绝对路径，然后检查这个路径是否在工作目录范围内。
如果试图访问工作区外的路径，就抛出异常阻止操作
"""
# 沙箱（sandbox）
def safe_path(p: str) -> Path:
    #输入 p: 用户或 AI 提供的文件路径字符串->返回: 安全的 Path 对象
    path = (WORKDIR / p).resolve()
    #WORKDIR / p: 把工作目录和用户路径拼接,resolve(): 解析成绝对路径，处理 ..、.、符号链接等，防御跨目录访问
    if not path.is_relative_to(WORKDIR):
        raise ValueError(f"禁止访问工作区外路径: {p}")
    return path

# ==================== 工具处理函数 ====================
def run_bash(command: str):
    try:
        r = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=20)
        return (r.stdout + r.stderr).strip() or "(无输出)"
    except:
        return "执行失败"

#如果指定了 limit 参数，就只返回前 N 行，避免读取超大文件导致内存溢出或 token 浪费。
def run_read_file(path: str, limit=None):
    p = safe_path(path)
    if not limit:
        return p.read_text(encoding="utf-8")

    with open(p, 'r', encoding='utf-8') as f:
        lines = []
        for i, line in enumerate(f):
            if i >= limit:
                break
            lines.append(line)
        return "".join(lines)


def run_write_file(path: str, content: str):
    p = safe_path(path)
    p.parent.mkdir(exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return f"已写入: {path}"

def run_edit_file(path: str, old_text: str, new_text: str):
    p = safe_path(path)
    text = p.read_text(encoding="utf-8")
    if old_text not in text:
        return "未找到旧文本，修改失败"
    new = text.replace(old_text, new_text)
    p.write_text(new, encoding="utf-8")
    return f"已编辑: {path}"

# ==================== s02 核心：工具分发字典 ====================
TOOL_HANDLERS = {
    "bash": run_bash,
    "read_file": run_read_file,
    "write_file": run_write_file,
    "edit_file": run_edit_file
}

# ==================== Agent 循环（和 s01 完全一样！） ====================
def agent_loop(messages: list):
    client = OpenAI(api_key=DEEPSEEK_API_KEY, base_url=BASE_URL)
    count = 0
    while True:
        count += 1
        print(f"第 {count} 回合")
        response = client.chat.completions.create(
            model=MODEL_NAME,
            messages=messages,
            tools=TOOLS,
            temperature=0.1
        )

        assistant_msg = response.choices[0].message
        messages.append(assistant_msg.model_dump(exclude_unset=True))
        #---> 处理结果看看是继续还是停止
        if not assistant_msg.tool_calls:
            return

        tool_results = []
        for call in assistant_msg.tool_calls:
            try:
                args = json.loads(call.function.arguments)
                tool_name = call.function.name

                # ==================== s02 关键：分发工具 ====================
                handler = TOOL_HANDLERS.get(tool_name)
                if handler:
                    output = handler(** args)
                    #把字典解包成关键字参数传给函数,args = {"path": "test.txt", "limit": 10}
                    #output = handler(path="test.txt", limit=10)
                else:
                    output = f"未知工具: {tool_name}"

            except Exception as e:
                output = f"错误: {str(e)}"

            print(f"\033[33m$ {tool_name} {args}\033[0m")
            print(output)

            tool_results.append({
                "role": "tool",
                "tool_call_id": call.id,
                "content": output
            })

        messages.extend(tool_results)

# ==================== CLI 入口 ====================
if __name__ == "__main__":
    print("=== s02 Tool Use | 多工具版 ===")
    chat_history = [{"role": "system", "content": SYSTEM_PROMPT}]

    while True:
        user_input = input("\033[36ms02 >> \033[0m").strip()
        if user_input.lower() in ["q", "exit"]: break
        #lower() 是 Python 字符串的方法，用于把字符串转换成小写

        chat_history.append({"role": "user", "content": user_input})
        agent_loop(chat_history)

        last = chat_history[-1]
        if last.get("content") and isinstance(last["content"], str):
            print("\n" + last["content"] + "\n")