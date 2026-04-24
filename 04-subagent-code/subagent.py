#!/usr/bin/env python3
"""
s04: Subagents (子代理)
基于 s03 代码，新增子代理功能，上下文完全隔离
不污染主对话，父代理只接收最终摘要
核心：大任务拆小，每个小任务独立干净上下文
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
bash, read_file, write_file, edit_file, todo, task。
# 能力提示
请先使用 todo 工具制定计划，再一步步执行。
复杂任务请使用 task 工具委派子代理执行，保持主上下文干净。
同一时间只能有一个任务 in_progress
"""


# ==============================================
# 【s04 新增 2】工具拆分：父工具 / 子工具
# 父工具 = 基础工具 + task
# 子工具 = 仅基础工具（禁止递归创建子代理）
# ==============================================

# 基础工具列表（s03 原有，子代理可使用）
BASE_TOOLS = [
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

# --------------------
# 子代理工具集：只有基础工具，无 task（禁止递归）
# --------------------
CHILD_TOOLS = BASE_TOOLS

# --------------------
# 父代理工具集：基础工具 + task 委派工具
# --------------------
PARENT_TOOLS = BASE_TOOLS + [
    {
        "type": "function",
        "function": {
            "name": "task",
            "description": "委派任务给子代理，上下文完全隔离",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_prompt": {
                        "type": "string",
                        "description": "交给子代理的完整任务指令"
                    }
                },
                "required": ["task_prompt"]
            }
        }
    }
]

# ==================== 安全路径（完全不变） ====================
def safe_path(p: str) -> Path:
    path = (WORKDIR / p).resolve()
    if not path.is_relative_to(WORKDIR):
        raise ValueError(f"禁止访问工作区外路径: {p}")
    return path


# ==============================================
# 【s03 原有】Todo 任务管理器
# ==============================================
class TodoManager:
    def __init__(self):
        self.items = []  # 存储所有任务

    def update(self, items: list) -> str:
        """
        AI 调用 todo 时会传入任务列表
        校验：只能有一个进行中任务
        """
        in_progress_count = 0
        validated = []

        for item in items:
            status = item.get("status", "pending")
            if status == "in_progress":
                in_progress_count += 1
            validated.append({
                "id": item["id"],
                "text": item["text"],
                "status": status
            })

        if in_progress_count > 1:
            raise ValueError("只能有一个任务 in_progress")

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





# ==================== 工具函数（s03 原有，无修改） ====================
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

# ==================== 工具分发（新增 task 处理） ====================
TOOL_HANDLERS = {
    "bash": run_bash,
    "read_file": run_read_file,
    "write_file": run_write_file,
    "edit_file": run_edit_file,
    "todo": TODO.update,
    "task": run_subagent,  # 【s04 新增】task 工具绑定子代理函数
}

# ==================== Agent 主循环（s03 基础上无修改，兼容 task） ====================
def agent_loop(messages: list):
    client = OpenAI(api_key=DEEPSEEK_API_KEY, base_url=BASE_URL)
    count = 0
    rounds_since_todo = 0  # 多久没更新 todo

    while True:
        count += 1
        print(f"\n======= 第 {count} 回合 =======")

        # 自动提醒：3 轮不更新 todo 就提醒
        rounds_since_todo += 1
        if rounds_since_todo >= 3:
            print("\n  提醒：请更新 TODO 计划")
            if messages and messages[-1]["role"] == "assistant":
                prev = messages[-1]["content"]
                messages[-1]["content"] = f"<reminder>请更新你的todo计划！</reminder>\n{prev}"
            rounds_since_todo = 0

        # 父代理调用模型（使用父工具集，支持 task）
        response = client.chat.completions.create(
            model=MODEL_NAME,
            messages=messages,
            tools=PARENT_TOOLS,
            temperature=0.1
        )

        # 处理回复
        assistant_msg = response.choices[0].message
        messages.append(assistant_msg.model_dump(exclude_unset=True))

        # 无工具调用 = 结束
        if not assistant_msg.tool_calls:
            return

        # 执行所有工具调用
        tool_results = []
        for call in assistant_msg.tool_calls:
            try:
                args = json.loads(call.function.arguments)
                tool_name = call.function.name
                handler = TOOL_HANDLERS.get(tool_name)

                # 调用 todo 时重置计数器
                if tool_name == "todo":
                    rounds_since_todo = 0

                if handler:
                    output = handler(**args)
                else:
                    output = f"未知工具: {tool_name}"

            except Exception as e:
                output = f"错误: {str(e)}"

            print(f"\033[33m🛠  执行工具: {tool_name}\033[0m")
            print(f"→ 结果:\n{output}\n")

            tool_results.append({
                "role": "tool",
                "tool_call_id": call.id,
                "content": output
            })

        messages.extend(tool_results)


# ==============================================
# 【s04 新增 1】子代理核心函数
# 上下文完全隔离，执行完成后只返回摘要，历史全部丢弃
# ==============================================
def run_subagent(task_prompt: str) -> str:
    """
    创建独立上下文的子代理执行任务
    子代理拥有基础工具，但不能创建子代理（防止递归）
    只返回最终文本结果，中间上下文全部丢弃
    """
    # ==================== 子代理独立配置 ====================
    client = OpenAI(api_key=DEEPSEEK_API_KEY, base_url=BASE_URL)
    sub_messages = []  # 子代理全新空上下文，完全隔离

    # 子代理系统提示：专注执行任务，输出简洁结果，不啰嗦
    SUBAGENT_SYSTEM = """
    你是专注执行任务的子代理。
    你只做一件事：完成用户交给你的任务。
    只返回最终结果摘要，不要多余解释。
    禁止创建子任务，禁止递归调用。
    """

    # 给子代理传入任务指令
    sub_messages.append({
        "role": "system",
        "content": SUBAGENT_SYSTEM
    })
    sub_messages.append({
        "role": "user",
        "content": task_prompt
    })

    # 子代理最大执行轮次（安全限制，防止死循环）
    max_rounds = 15
    sub_count = 0

    # ==================== 子代理独立循环 ====================
    while sub_count < max_rounds:
        sub_count += 1
        print(f"  ↳ 子代理第 {sub_count} 轮执行")

        # 子代理调用模型（只使用基础工具，无 task 工具，禁止递归）
        response = client.chat.completions.create(
            model=MODEL_NAME,
            messages=sub_messages,
            tools=CHILD_TOOLS,  # 子代理只能用基础工具
            temperature=0.1
        )

        # 获取子代理回复
        assistant_msg = response.choices[0].message
        sub_messages.append(assistant_msg.model_dump(exclude_unset=True))

        # 如果没有工具调用，子代理任务结束
        if not assistant_msg.tool_calls:
            break

        # 执行子代理的工具调用
        tool_results = []
        for call in assistant_msg.tool_calls:
            try:
                args = json.loads(call.function.arguments)
                tool_name = call.function.name
                # 代理
                handler = TOOL_HANDLERS.get(tool_name)

                if handler:
                    output = handler(**args)
                else:
                    output = f"子代理未知工具: {tool_name}"

            except Exception as e:
                output = f"子代理执行错误: {str(e)}"

            print(f"    → 子代理工具: {tool_name}")
            tool_results.append({
                "role": "tool",
                "tool_call_id": call.id,
                "content": output
            })

        sub_messages.extend(tool_results)

    # ==================== 子代理返回最终摘要 ====================
    # 只提取最后一段文本，丢弃所有工具历史、上下文
    final_content = ""
    if assistant_msg.content:
        final_content = assistant_msg.content

    # 子代理生命周期结束，所有消息历史自动销毁
    print(f"  ↳ 子代理任务完成，返回摘要")
    return f"【子代理任务结果】\n{final_content}" if final_content else "【子代理无结果返回】"






# ==================== CLI 入口 ====================
if __name__ == "__main__":
    print("=== s04 Subagent | 子代理上下文隔离版 ===")
    chat_history = [{"role": "system", "content": SYSTEM_PROMPT}]

    while True:
        user_input = input("\033[36ms04 >> \033[0m").strip()
        if user_input.lower() in ["q", "exit"]:
            print("退出程序")
            break

        chat_history.append({"role": "user", "content": user_input})
        agent_loop(chat_history)

        last = chat_history[-1]
        if last.get("content") and isinstance(last["content"], str):
            print("\n" + last["content"] + "\n")