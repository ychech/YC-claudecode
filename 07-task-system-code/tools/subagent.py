from openai import OpenAI
import json
from config import DEEPSEEK_API_KEY, BASE_URL, MODEL_NAME
from tools.base import run_bash, run_read_file, run_write_file, run_edit_file
from tools.todo import TODO
from tools.skill import load_skill
from tools.tool_defs import CHILD_TOOLS

# 子代理自己的工具映射（独立，不依赖外面）
SUB_TOOL_HANDLERS = {
    "bash": run_bash,
    "read_file": run_read_file,
    "write_file": run_write_file,
    "edit_file": run_edit_file,
    "todo": TODO.update,
    "load_skill": load_skill
}

def run_subagent(task_prompt: str):
    client = OpenAI(api_key=DEEPSEEK_API_KEY, base_url=BASE_URL)
    messages = [
        {"role": "system", "content": "你是独立子代理，只做任务，只返回精简结果。"},
        {"role": "user", "content": task_prompt}
    ]

    for _ in range(10):
        response = client.chat.completions.create(
            model=MODEL_NAME,
            messages=messages,
            tools=CHILD_TOOLS,
            temperature=0.1
        )
        msg = response.choices[0].message
        messages.append(msg.model_dump(exclude_unset=True))

        if not msg.tool_calls:
            return msg.content or "子代理无结果返回"

        tool_returns = []
        for call in msg.tool_calls:
            try:
                args = json.loads(call.function.arguments)
                handler = SUB_TOOL_HANDLERS[call.function.name]
                output = handler(**args)
            except Exception as e:
                output = f"子代理工具错误：{str(e)}"

            tool_returns.append({
                "role": "tool",
                "tool_call_id": call.id,
                "content": output
            })
        messages.extend(tool_returns)

    return "超出轮次限制"