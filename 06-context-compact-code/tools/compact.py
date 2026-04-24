import json
import time
from pathlib import Path
from openai import OpenAI
from config import (
    DEEPSEEK_API_KEY,
    BASE_URL,
    MODEL_NAME,
    COMPACT_THRESHOLD,
    KEEP_RECENT,
    TRANSCRIPT_DIR,
)

client = OpenAI(api_key=DEEPSEEK_API_KEY, base_url=BASE_URL)


"""
1、estimate_tokens
作用：快速估算当前对话用了多少 token
公式：字符数 // 4（行业通用经验值，足够用于压缩判断）
"""
# 快速估算当前对话用了多少 token
def estimate_tokens(messages: list) -> int:
    """简单估算 token 数（字符数 / 4）"""
    text = json.dumps(messages, default=str, ensure_ascii=False)
    return len(text) // 4

"""
2、micro_compact 轻量压缩（第一层）
无 AI、无延迟、极快
只压缩 role=tool 的消息
保留最近 KEEP_RECENT （自定义）条完整内容
更早的工具返回 → 替换成简短文字
完全不影响对话连贯性
适用场景：对话有点长，但还没到必须摘要的程度
"""
def micro_compact(messages: list) -> list:
    """
    第一层压缩：将超过 KEEP_RECENT 轮的 tool result 替换为占位符。
    只保留最近 KEEP_RECENT 条 role='tool' 的消息完整。
    """
    # 获取所有 tool result
    tool_indices = []
    #遍历整个对话列表，把所有 “工具返回消息” 的下标记下来
    #enumerate 遍历比普通遍历（能多拿到 索引/ 索引+内容）
    for i, msg in enumerate(messages):
        if isinstance(msg, dict) and msg.get("role") == "tool":
            tool_indices.append(i)
    #如果工具数量不多，直接返回，不压缩
    if len(tool_indices) <= KEEP_RECENT:
        return messages

    # 保留最近的 KEEP_RECENT 条，更早的压缩
    # 列表 [:-n] = 取前面所有，去掉最后 n 个,
    # 最常用场景：
    # 保留最近 n 个，前面的全部处理
    # 我们是把前面的压缩，把更早的压缩成占位符
    for idx in tool_indices[:-KEEP_RECENT]:
        #拿到这条旧的工具消息
        msg = messages[idx]
        #如果不是字典格式，跳过，不处理
        if not isinstance(msg, dict):
            continue
            #拿到工具返回的内容
        content = msg.get("content", "")
        #只有内容很长（>100 字）才压缩
        if isinstance(content, str) and len(content) > 100:
            tool_name = msg.get("tool_call_id", "tool")
            #替换成一句简短的话：
            #[Previous: used 工具ID]
            msg["content"] = f"[Previous: used {tool_name}]"
    return messages


"""
3、auto_compact 深度压缩（第二层）
调用 LLM 做智能摘要
自动保存完整原始对话到文件（可回溯、可审计）
保留 system 指令不动
把几十轮对话 → 压缩成一段 200～1000 字摘要
压缩后上下文体积减少 80%～95%
适用场景：对话极长、token 快超限、必须瘦身
"""
def auto_compact(messages: list) -> list:
    """
    第二层/第三层压缩：保存完整对话到磁盘，让 LLM 做摘要，替换消息。
    保留 system 消息不被覆盖。
    """
    # 分离 system 消息（必须保留）
    # 列表推导式
    """
    system_msgs = []
    for m in messages:
    # 1. 检查 m 是否是字典
    # 2. 检查 m 的 role 字段是否是 "system"
    if isinstance(m, dict) and m.get("role") == "system":
        system_msgs.append(m)
    """
    system_msgs = [m for m in messages if isinstance(m, dict) and m.get("role") == "system"]
    other_msgs = [m for m in messages if not (isinstance(m, dict) and m.get("role") == "system")]

    # 确保目录存在
    TRANSCRIPT_DIR.mkdir(parents=True, exist_ok=True)

    # 保存完整 transcript 供恢复
    # 1. time.time()
    # 返回当前时间的 Unix 时间戳，单位是秒，但带有小数部分（表示毫秒/微秒）
    # 输出: 1713254400.123456  (浮点数)
    #把浮点数转换成整数，直接去掉小数部分（不是四舍五入，是向下取整）。
    transcript_path = TRANSCRIPT_DIR / f"transcript_{int(time.time())}.jsonl"

    #打开一个文件，遍历所有的对话消息，把每一条消息转换成 JSON 字符串并写入文件，每条消息占一行。
    #with ... as f: 上下文管理器，确保文件操作完成后自动关闭，即使发生错误也不会泄露资源
    with open(transcript_path, "w", encoding="utf-8") as f:
        for msg in messages:
            f.write(json.dumps(msg, default=str, ensure_ascii=False) + "\n")

    # 截取前 80000 字符避免超限
    #把之前提取出来的“非系统消息”列表（other_msgs）转换成一个巨大的 JSON 字符串。
    #default=str: 确保遇到特殊对象（如日期、路径）时不会报错，直接转成字符串。
    #ensure_ascii=False: 保持中文字符原样显示，不转义成 \uXXXX。
    #[:80000]这是 Python 的字符串切片操作。它只取转换后字符串的前 80,000 个字符。如果字符串长度不足 80,000，则保留全部。
    dump = json.dumps(other_msgs, default=str, ensure_ascii=False)[:80000]

    # 生成摘要提示词
    summary_prompt = (
        "请用中文总结以下对话，保留关键决策、文件修改、命令执行结果和当前任务状态，"
        "确保后续能基于该摘要继续工作。\n\n"
        + dump
    )

    # 调用 LLM 生成摘要
    response = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[
            {"role": "system", "content": "你是一个对话摘要助手。"},
            {"role": "user", "content": summary_prompt},
        ],
        temperature=0.3,
        max_tokens=2000,
    )
    # 获取 LLM 生成的摘要
    summary = response.choices[0].message.content

    # 生成替换
    compacted = system_msgs + [
        {
            "role": "user",
            "content": f"[Context Compacted]\n\n{summary}\n\n[Transcript saved to {transcript_path}]",
        }
    ]
    return compacted


"""
4、run_compact
给主程序（main.py）提供的手动压缩按钮
外部可以直接调用触发上下文压缩。
"""
def run_compact(messages: list) -> str:
    """
    手动 compact 工具的入口：就地替换 messages。
    由于需要修改列表本身，这个函数由 main.py 在调用处特殊处理。
    这里返回的字符串仅作为 tool result 显示。
    """
    return "compact tool triggered"
