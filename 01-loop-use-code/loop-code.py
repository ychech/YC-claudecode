#!/usr/bin/env python3
# 告诉系统这是 Python3 脚本

"""
s01 Agent 循环（DeepSeek 版）
核心思想：循环永远不变

    while tool_calls:
        response = LLM(messages, tools)
        execute tools
        append results

+----------+      +-------+      +---------+
|   User   | ---> |  LLM  | ---> |  Tool   |
|  prompt  |      |       |      | execute |
+----------+      +---+---+      +----+----+
                      ^               |
                      |   tool_result |
                      +---------------+
                      (loop continues)

整个 AI Agent 的秘密就在这个循环里。
"""

# -------------------------- 导入依赖库 --------------------------
import os          # 读取环境变量、路径
import json        # 用于解析工具调用参数
import subprocess  # 执行系统 bash 命令
from dotenv import load_dotenv  # 加载 .env 文件
from openai import OpenAI       # 调用 DeepSeek（兼容 OpenAI 格式）

# 自动加载 .env 文件
load_dotenv()

# -------------------------- 模型配置 --------------------------
# 从环境变量读取 DeepSeek API Key
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
# DeepSeek 官方 API 地址
BASE_URL = "https://api.deepseek.com"
# 使用的模型名称
MODEL_NAME = "deepseek-chat"

# -------------------------- 系统提示词 --------------------------
# 告诉模型它的身份、环境和行为规则
SYSTEM_PROMPT = (
    f"你现在位于目录：{os.getcwd()}\n"
    "你是一个命令行执行助手。\n"
    "用户输入命令后，使用 bash 工具执行。\n"
    "执行完用户请求的命令后，停止调用工具，直接返回完成结果给用户。\n"
    "不要自动执行额外的命令。"
)

# -------------------------- 工具定义 --------------------------
# 告诉模型它可以使用的工具
# 每个工具 = 名称 + 描述 + 参数结构
TOOLS = [{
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
}]


# -------------------------- 安全执行 Bash --------------------------
def run_bash(command: str) -> str:
    """
    安全执行 bash 命令，返回输出结果
    """
    # 禁止危险命令
    dangerous = ["rm -rf /", "sudo", "shutdown", "reboot"]
    for bad in dangerous:
        if bad in command:
            return "错误：危险命令已被拦截"

    try:
        # subprocess.run: Python 调用外部命令的标准方法
        # shell=True: 通过 shell 执行（支持管道、重定向）
        # capture_output=True: 捕获 stdout 和 stderr
        # text=True: 返回字符串而非字节
        # timeout=60: 最多运行 60 秒
        result = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=60
        )
        # 返回标准输出 + 错误输出
        output = result.stdout + result.stderr
        return output.strip() or "(无输出)"

    except subprocess.TimeoutExpired:
        return "错误：命令执行超时（60秒）"
    except Exception as e:
        return f"错误：{str(e)}"


# -------------------------- 核心 Agent 循环 --------------------------
def agent_loop(messages: list):
    """
    永不改变的 Agent 核心循环：

    1. 调用 LLM → 模型返回文本或工具调用
    2. 如果有工具调用 → 执行工具 → 把结果放回消息列表 → 回到第 1 步
    3. 如果没有工具调用 → 结束循环
    """
    # 初始化 DeepSeek 客户端
    client = OpenAI(
        api_key=DEEPSEEK_API_KEY,
        base_url=BASE_URL
    )

    while True:
        # ---- 步骤 1：调用模型 ----
        # client.chat.completions.create: 发送消息给 LLM
        # model: 使用的模型
        # messages: 完整的对话历史（包括 system, user, assistant, tool）
        # tools: 可用的工具列表
        # temperature: 生成随机性（0=确定, 1=随机）
        response = client.chat.completions.create(
            model=MODEL_NAME,
            messages=messages,
            tools=TOOLS,
            temperature=0.1,
        )

        # 获取模型的回复消息
        assistant_msg = response.choices[0].message
        # 把模型回复追加到对话历史
        # exclude_unset=True: 只保留非空字段
        messages.append(assistant_msg.model_dump(exclude_unset=True))

        # ---- 步骤 2：检查模型是否调用了工具 ----
        # tool_calls: 模型决定调用的工具列表
        # 如果为空，说明模型直接回答了用户 → 结束循环
        if not assistant_msg.tool_calls:
            return

        # ---- 步骤 3：执行工具 ----
        tool_results = []
        for tool_call in assistant_msg.tool_calls:
            # 解析工具参数（JSON 字符串 → 字典）
            args = json.loads(tool_call.function.arguments)
            cmd = args["command"]

            # 黄色打印要执行的命令
            print(f"\033[33m$ {cmd}\033[0m")

            # 执行命令
            output = run_bash(cmd)
            # 如果输出太长，只打印前 300 个字符
            print(output[:300] if len(output) > 300 else output)

            # 收集工具结果
            tool_results.append({
                "role": "tool",           # 工具结果的角色
                "tool_call_id": tool_call.id,  # 关联到对应的工具调用
                "content": output         # 命令执行输出
            })

        # 把工具结果追加到对话历史
        # 这些结果会在下一次 LLM 调用时被模型看到
        messages.extend(tool_results)
        # ---- 回到循环开始，再次调用 LLM ----


# -------------------------- CLI 交互入口 --------------------------
if __name__ == "__main__":
    """
    if __name__ == "__main__" 的作用：
    - 当直接运行本文件时，__name__ 等于 "__main__"
    - 当被其他文件导入时，__name__ 等于文件名
    - 这确保下面的代码只在直接运行时执行，导入时不执行
    """
    print("=== s01 Agent 循环 | DeepSeek + Bash ===")
    print("输入 q / exit 退出\n")

    # 初始化对话历史
    # 第一条消息必须是 system 角色，设定模型的行为
    chat_history = [
        {"role": "system", "content": SYSTEM_PROMPT}
    ]

    while True:
        try:
            # input(): 暂停程序，等待用户输入并按回车
            # \033[36m: 青色提示符
            # \033[0m: 重置颜色
            user_input = input("\033[36ms01 >> \033[0m")
        except (KeyboardInterrupt, EOFError):
            # Ctrl+C 或 Ctrl+D 时优雅退出
            break

        # 去除首尾空白
        user_input = user_input.strip()

        # 退出条件
        if not user_input or user_input.lower() in ["q", "exit"]:
            break

        # 把用户问题加入对话历史
        chat_history.append({"role": "user", "content": user_input})

        # 运行 Agent 循环（核心！）
        agent_loop(chat_history)

        # 打印模型的最终回答
        # 注意：工具调用的输出已经在 agent_loop 里打印过了
        # 这里只打印模型的纯文本回复
        last_msg = chat_history[-1]
        if last_msg.get("content"):
            print("\n" + last_msg["content"] + "\n")
