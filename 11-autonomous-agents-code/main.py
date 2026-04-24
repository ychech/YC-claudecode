#!/usr/bin/env python3
"""
s11 自治 Agent 系统 - 主入口
基于 OpenAI API 兼容接口（DeepSeek）实现 Agent 循环
核心能力：工具调用 + 上下文压缩 + 任务图 + 后台线程 + 多 Agent 团队 + 结构化协议 + 自治任务认领
"""

from openai import OpenAI
import json
from config import SYSTEM_PROMPT, DEEPSEEK_API_KEY, BASE_URL, MODEL_NAME
from tools.base import run_bash, run_read_file, run_write_file, run_edit_file
from tools.todo import TODO
from tools.skill import load_skill
from tools.subagent import run_subagent
from tools.compact import micro_compact, estimate_tokens, auto_compact, run_compact
from tools.tool_defs import PARENT_TOOLS
from config import COMPACT_THRESHOLD
from tools.task_system import TASKS
from tools.background import BG
from tools.team import TEAM, BUS
from tools.protocols import PROTOCOLS

# ==================== 主工具映射 ====================
# 所有可调用工具的注册表
# key: LLM 返回的 function.name
# value: 实际执行的 Python 函数/方法
TOOL_HANDLERS = {
    # --- 基础文件/命令工具 ---
    "bash": run_bash,
    "read_file": run_read_file,
    "write_file": run_write_file,
    "edit_file": run_edit_file,

    # --- 单次会话清单（内存，不持久化）---
    "todo": TODO.update,

    # --- 持久化任务图（磁盘，带依赖关系）---
    # lambda 做参数转发：LLM 传的是 dict，需要解包给 TaskManager
    #工具函数分发器
    "task_create": lambda **kw: TASKS.create(kw.get("subject", ""), kw.get("description", "")),
    "task_update": lambda **kw: TASKS.update(
        kw["task_id"],
        status=kw.get("status"),
        add_blocked_by=kw.get("add_blocked_by"),
        remove_blocked_by=kw.get("remove_blocked_by"),
        owner=kw.get("owner"),
        description=kw.get("description")
    ),
    "task_list": lambda **kw: TASKS.list_all(),
    "task_get": lambda **kw: TASKS.get(kw["task_id"]),
    "task_delete": lambda **kw: TASKS.delete(kw["task_id"]),

    # --- 子代理 ---
    "task": run_subagent,

    # --- 技能加载 ---
    "load_skill": load_skill,

    # --- 手动压缩上下文 ---
    "compact": run_compact,

    # --- 后台任务（s08 新增）---
    # background_run: 丢到守护线程执行，立即返回 task_id
    "background_run": lambda **kw: BG.run(kw["command"]),
    # background_check: 查看后台任务状态
    "background_check": lambda **kw: BG.check(kw.get("task_id")),

    # --- Agent 团队（s09 新增）---
    # team_spawn: 创建队友并启动其独立 agent loop
    "team_spawn": lambda **kw: TEAM.spawn(kw["name"], kw["role"], kw["prompt"]),
    # team_send: 向指定队友发送消息
    "team_send": lambda **kw: BUS.send("lead", kw["to"], kw["content"]),
    # team_broadcast: 向所有队友广播
    "team_broadcast": lambda **kw: BUS.broadcast("lead", kw["content"]),
    # team_inbox: 读取领导（主代理）的收件箱
    "team_inbox": lambda **kw: BUS.read_inbox(kw.get("name", "lead")),
    # team_list: 查看团队名册
    "team_list": lambda **kw: TEAM.list_team(),
    # team_shutdown: 关闭队友（旧方式，仍保留）
    "team_shutdown": lambda **kw: TEAM.shutdown(kw["name"]),

    # --- 团队协议（s10 新增）---
    # shutdown_request: 向队友发起优雅关机请求（带握手确认）
    "shutdown_request": lambda **kw: PROTOCOLS.request_shutdown(kw["teammate_name"]),
    # plan_response: 审批队友提交的计划
    "plan_response": lambda **kw: PROTOCOLS.review_plan(kw["request_id"], kw["approve"], kw.get("feedback", "")),
    # protocol_list: 列出所有协议状态
    "protocol_list": lambda **kw: PROTOCOLS.list_shutdown_requests() + "\n" + PROTOCOLS.list_plan_requests(),

    # --- 自治任务认领（s11 新增）---
    # claim_task: 从任务看板认领无人做的任务
    "claim_task": lambda **kw: TASKS.claim_task(kw["task_id"], "lead"),
}


# ==================== 主工具循环 ====================
def agent_loop(messages):
    """
    Agent 核心循环：与 LLM 交互，解析工具调用，执行工具，回填结果。

    流程（每轮）：
    1. 检查后台任务完成通知 → 注入 messages（让 LLM 感知结果）
    2. 检查团队收件箱 → 队友发来的消息注入 messages
    3. 第一层 micro_compact：静默压缩旧的 tool result
    4. 第二层 auto_compact：token 超阈值时用 LLM 生成摘要
    5. 调用 LLM → 获取 tool_calls
    6. 逐个执行工具 → 回填 tool result
    7. 若 LLM 不再调用工具，本轮结束

    安全机制：最多 20 轮，防止模型陷入无限循环。
    """
    client = OpenAI(api_key=DEEPSEEK_API_KEY, base_url=BASE_URL)
    max_rounds = 20

    for round_num in range(max_rounds):
        # ---------- 0. 注入后台完成通知 ----------
        # drain_notifications: 线程安全地取出所有未读通知并清空队列
        notifs = BG.drain_notifications()
        if notifs:
            # 把通知拼接成一段文本，伪装成 user 消息注入对话
            # 这样 LLM 能在下一轮 "看到" 后台任务已完成
            notif_text = "\n".join(
                f"[bg:{n['task_id']}] {n['command']} → {n['result'][:200]}"
                for n in notifs
            )
            messages.append({
                "role": "user",
                "content": f"<background-results>\n{notif_text}\n</background-results>"
            })
            print(f"📨 注入 {len(notifs)} 条后台完成通知")

        # ---------- 0.5 检查团队收件箱 ----------
        # 读取主代理（lead）的收件箱，看看队友有没有发消息过来
        inbox = BUS.read_inbox("lead")
        if inbox != "[]":
            messages.append({
                "role": "user",
                "content": f"<team-inbox>\n{inbox}\n</team-inbox>"
            })
            print(f"📬 注入团队收件箱消息")

        # ---------- 1. 第一层：micro_compact ----------
        # 轻量压缩，无 AI 参与
        # 将超过 KEEP_RECENT 轮的旧 tool result 替换成占位符
        # 不影响对话连贯性，只是减少 token 数
        micro_compact(messages)

        # ---------- 2. 第二层：auto_compact ----------
        # 当估算 token 数超过阈值时，调用 LLM 做智能摘要
        # 把完整对话保存到 .transcripts/，然后用摘要替换 messages
        if estimate_tokens(messages) > COMPACT_THRESHOLD:
            print(f"⚡ 上下文超过 {COMPACT_THRESHOLD} tokens，自动触发压缩...")
            # messages[:] 原地替换，保持外部引用不变
            messages[:] = auto_compact(messages)

        # ---------- 3. 调用 LLM ----------
        # tools=PARENT_TOOLS: 告诉模型有哪些可用工具及其参数 Schema
        # temperature=0.1: 低温度，让模型更确定性
        response = client.chat.completions.create(
            model=MODEL_NAME,
            messages=messages,
            tools=PARENT_TOOLS,
            temperature=0.1
        )
        msg = response.choices[0].message
        # model_dump(exclude_unset=True): 排除未设置的字段，减少消息体积
        messages.append(msg.model_dump(exclude_unset=True))

        # ---------- 4. 检查是否有工具调用 ----------
        # 如果 LLM 没有发起 tool_calls，说明它直接给出了最终回答
        if not msg.tool_calls:
            return

        # ---------- 5. 执行工具并回填结果 ----------
        tool_results = []
        for call in msg.tool_calls:
            try:
                # 解析 LLM 传来的 JSON 参数
                args = json.loads(call.function.arguments)
                # 根据函数名找到对应的 handler
                handler = TOOL_HANDLERS[call.function.name]

                # 特殊处理：compact 工具需要就地修改 messages
                if call.function.name == "compact":
                    out = "已手动压缩上下文"
                    messages[:] = auto_compact(messages)
                else:
                    # 普通工具：直接执行，拿到字符串返回值
                    out = handler(**args)
            except Exception as e:
                # 任何异常都捕获，返回错误信息给 LLM
                # LLM 看到错误后可以尝试修复参数重试
                out = f"错误：{str(e)}"

            print(f"🛠 工具执行：{call.function.name} → {out}")
            # 组装 tool result，LLM 需要 tool_call_id 来关联调用和结果
            tool_results.append({
                "role": "tool",
                "tool_call_id": call.id,
                "content": out
            })
        # 把所有 tool result 追加到 messages，供下一轮 LLM 参考
        messages.extend(tool_results)

    # 达到最大轮次限制，强制退出
    print("达到最大轮次限制，结束当前对话")


# ==================== 入口 ====================
if __name__ == "__main__":
    print("=== s11 自治 Agent 系统 ===")
    # history 是对话历史列表
    # 第一条必须是 system prompt，设定角色和环境
    history = [{"role": "system", "content": SYSTEM_PROMPT}]
    while True:
        user_input = input(">>")
        if user_input.lower() in ["q", "exit"]:
            break

        # CLI 快捷命令（不经过 LLM，直接执行）
        if user_input.strip() == "/team":
            print(TEAM.list_team())
            continue
        if user_input.strip() == "/inbox":
            inbox = BUS.read_inbox("lead")
            print(f"📬 Lead 收件箱:\n{inbox}" if inbox != "[]" else "📭 收件箱为空")
            continue
        if user_input.strip() == "/protocol":
            print(PROTOCOLS.list_shutdown_requests())
            print(PROTOCOLS.list_plan_requests())
            continue
        if user_input.strip() == "/tasks":
            print(TASKS.list_all())
            continue

        history.append({"role": "user", "content": user_input})
        # 进入 Agent 循环，处理用户请求
        agent_loop(history)
