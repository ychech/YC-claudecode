#!/usr/bin/env python3
from openai import OpenAI

# import是整个模块
import json
# from是模块中的特定变量/函数/类
from config import SYSTEM_PROMPT, DEEPSEEK_API_KEY, BASE_URL, MODEL_NAME
from tools.base import run_bash, run_read_file, run_write_file, run_edit_file
from tools.todo import TODO
from tools.skill import load_skill
from tools.subagent import run_subagent
from tools.compact import micro_compact, estimate_tokens, auto_compact, run_compact
from tools.tool_defs import PARENT_TOOLS
from config import COMPACT_THRESHOLD

# 主工具映射
# 所有的工具写在这边
TOOL_HANDLERS = {
    "bash": run_bash,
    "read_file": run_read_file,
    "write_file": run_write_file,
    "edit_file": run_edit_file,
    "todo": TODO.update,
    "task": run_subagent,
    "load_skill": load_skill,
    "compact": run_compact
}

#主工具循环
def agent_loop(messages):
    client = OpenAI(api_key=DEEPSEEK_API_KEY, base_url=BASE_URL)
    while True:
        # 第一层：micro_compact，静默压缩旧 tool result
        micro_compact(messages)

        # 第二层：auto_compact，token 超阈值时自动摘要
        if estimate_tokens(messages) > COMPACT_THRESHOLD:
            print(f"⚡ 上下文超过 {COMPACT_THRESHOLD} tokens，自动触发压缩...")
            messages[:] = auto_compact(messages)

        response = client.chat.completions.create(
            model=MODEL_NAME,
            messages=messages,
            tools=PARENT_TOOLS,
            temperature=0.1
        )
        msg = response.choices[0].message
        messages.append(msg.model_dump(exclude_unset=True))

        if not msg.tool_calls:
            return

        tool_results = []
        for call in msg.tool_calls:
            try:
                args = json.loads(call.function.arguments)
                handler = TOOL_HANDLERS[call.function.name]

                # 第三层：手动 compact 工具
                if call.function.name == "compact":
                    out = "已手动压缩上下文"
                    messages[:] = auto_compact(messages)
                else:
                    # 普通函数执行（马上跑）
                    out = handler(**args)
            except Exception as e:
                out = f"错误：{str(e)}"

            print(f"🛠 工具执行：{call.function.name} → {out}")
            tool_results.append({
                "role": "tool",
                "tool_call_id": call.id,
                "content": out
            })
        messages.extend(tool_results)

if __name__ == "__main__":
    print("=== s06 上下文压缩系统 ===")
    history = [{"role": "system", "content": SYSTEM_PROMPT}]
    while True:
        user_input = input(">> ")
        if user_input.lower() in ["q", "exit"]:
            break
        history.append({"role": "user", "content": user_input})
        agent_loop(history)
