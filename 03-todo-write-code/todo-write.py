#!/usr/bin/env python3
"""
s03: TodoWrite (待办写入)
基于你的 s02 代码，只新增功能，不改动原有逻辑
新增：
1. TodoManager 任务管理器
2. Todo 工具
3. NOTE 回合计数器
4. 自动提醒机制
"""

import os
import json
import subprocess
from pathlib import Path
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

# ==================== 配置 ====================
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
BASE_URL = "https://api.deepseek.com"
MODEL_NAME = "deepseek-chat"

WORKDIR = Path.cwd()

SYSTEM_PROMPT = f"""
# 环境 
你在目录: {WORKDIR}下运行。
# 角色
代码专家
# 可用工具
bash, read_file, write_file, edit_file, todo。
# 能力提示
请先使用 todo 工具制定计划，再一步步执行。
同一时间只能有一个任务 in_progress
"""

# ==============================================
# 注意：【s03 新增 1】Todo 任务管理器
# ==============================================

#TodoManager 类用于管理任务列表的状态，包括存储任务、验证规则、渲染显示等功能。用类而不是普通函数，是因为需要在多次调用之间保持状态。
class TodoManager:
    def __init__(self):
        self.items = []  # 存储所有任务

    #这个方法的作用是接收 AI 传来的任务列表，验证规则后保存到内存中。
    def update(self, items: list) -> str:
        """
        AI 调用 todo 时会传入任务列表
        校验：只能有一个进行中任务
        """
        in_progress_count = 0
        # 计数器：统计进行中的任务数量
        validated = []
        # 临时列表：存放验证后的任务

        # 校验：只能有一个进行中任务
        for item in items:
            status = item.get("status", "pending") # 获取状态，默认是 pending
            if status == "in_progress":
                in_progress_count += 1
            validated.append({     # 把任务加入验证列表
                "id": item["id"],
                "text": item["text"],
                "status": status
            })

        # 强制：同一时间只能一个任务进行中
        if in_progress_count > 1:
            raise ValueError(" 只能有一个任务 in_progress")

        self.items = validated
        return self.render()

    def render(self):
        """渲染成美观的任务列表"""
        lines = ["\n TODO 计划："]
        for item in self.items:
            s = item["status"]
            icon = {
                "pending": "[ ]",
                "in_progress": "[>]",
                "done": "[x]"
            }.get(s, "[ ]")
            lines.append(f"{icon} {item['text']}")
        return "\n".join(lines)

# 创建全局 todo 实例
TODO = TodoManager()

# ==================== s02 原有工具定义 + 【s03 新增 2】todo 工具 ====================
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
    },
    # ==============================================
    #  【s03 新增】todo 工具
    # ==============================================
    {
        "type": "function",
        "function": {
            "name": "todo",
            "description": "更新任务计划，必须先制定计划再执行",
            "parameters": {
                "type": "object",
                "properties": {
                    "items": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": {"type": "string"},
                                "text": {"type": "string"},
                                "status": {"type": "string"}
                            },
                            "required": ["id", "text", "status"]
                        }
                    }
                },
                "required": ["items"]
            }
        }
    }
]

# ==================== s02 安全路径（完全不变） ====================
def safe_path(p: str) -> Path:
    path = (WORKDIR / p).resolve()
    if not path.is_relative_to(WORKDIR):
        raise ValueError(f"禁止访问工作区外路径: {p}")
    return path

# ==================== s02 工具函数（完全不变） ====================
def run_bash(command: str):
    try:
        r = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=20)
        return (r.stdout + r.stderr).strip() or "(无输出)"
    except:
        return "执行失败"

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

# ==================== s02 工具分发 + 【s03 新增 3】todo 分发 ====================
TOOL_HANDLERS = {
    "bash": run_bash,
    "read_file": run_read_file,
    "write_file": run_write_file,
    "edit_file": run_edit_file,
    "todo": TODO.update,  #  新增 todo 分发
}

# ==================== Agent 循环（你的原有逻辑 + s03 新增功能） ====================
def agent_loop(messages: list):
    client = OpenAI(api_key=DEEPSEEK_API_KEY, base_url=BASE_URL)
    count = 0

    # ==============================================
    # 【s03 新增 4】回合计数器（多久没更新 todo）
    # ==============================================
    rounds_since_todo = 0

    while True:
        count += 1
        print(f"第 {count} 回合")

        # ==============================================
        # ycbz【s03 新增 5】自动提醒：3 轮不更新 todo 就提醒
        # ==============================================
        rounds_since_todo += 1

        # 提醒
        if rounds_since_todo >= 3:
            print("\n  提醒：请更新 TODO 计划")
            # 给模型注入提醒
            if messages and messages[-1]["role"] == "assistant":
                #messages[-1]: 最后一条消息（通常是 AI 刚生成的回复）
                #检查条件：确保最后一条消息是 AI 说的（role == "assistant"），而不是用户或工具
                prev = messages[-1]["content"]
                #把 AI 原来的回复内容保存下来
                messages[-1]["content"] = f"<reminder>请更新你的todo计划！</reminder>\n{prev}"
                #修改最后一条消息的内容，在开头加上提醒标签
            rounds_since_todo = 0  # 重置

        #大模型模型调用
        response = client.chat.completions.create(
            model=MODEL_NAME,
            messages=messages,
            tools=TOOLS,
            temperature=0.1
        )
        # 处理模型回复
        assistant_msg = response.choices[0].message
        messages.append(assistant_msg.model_dump(exclude_unset=True))

        # 检查模型是否使用了工具
        if not assistant_msg.tool_calls:
            return

        tool_results = []
        for call in assistant_msg.tool_calls:
            try:
                args = json.loads(call.function.arguments)
                tool_name = call.function.name
                handler = TOOL_HANDLERS.get(tool_name)

                # ==============================================
                #  【s03 新增 6】调用 todo 时重置计数器
                # ==============================================
                if tool_name == "todo":
                    rounds_since_todo = 0

                if handler:
                    output = handler(**args)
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

# ==================== CLI 入口（完全不变） ====================
if __name__ == "__main__":
    print("=== s03 TodoWrite | 任务规划版 ===")
    chat_history = [{"role": "system", "content": SYSTEM_PROMPT}]

    while True:
        user_input = input("\033[36ms03 >> \033[0m").strip()
        if user_input.lower() in ["q", "exit"]:
            break

        chat_history.append({"role": "user", "content": user_input})
        agent_loop(chat_history)

        last = chat_history[-1]
        if last.get("content") and isinstance(last["content"], str):
            print("\n" + last["content"] + "\n")