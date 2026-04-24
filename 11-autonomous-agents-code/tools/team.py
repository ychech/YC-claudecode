import json
import threading
import time
from pathlib import Path
from openai import OpenAI
from config import DEEPSEEK_API_KEY, BASE_URL, MODEL_NAME, WORKDIR
from tools.base import run_bash, run_read_file, run_write_file, run_edit_file
from tools.todo import TODO
from tools.skill import load_skill

# ==================== 消息总线 ====================
#
# 基于 JSONL 文件的 append-only 消息系统。
# 每个队友有一个独立的收件箱文件（{name}.jsonl）。
# 发送消息 = 向目标文件追加一行 JSON。
# 读取收件箱 = 读取所有行后清空文件（drain-on-read）。
#
# 这种设计的优点：
#   1. 持久化：消息存磁盘，进程重启不丢失
#   2. 线程安全：文件追加是原子操作（OS 级别）
#   3. 简单：不需要数据库、不需要网络


# ============= 队友消息总线 =============
# 消息总线
class MessageBus:
    def __init__(self, inbox_dir: Path):
        # 收件箱文件夹
        self.dir = inbox_dir
        # 创建文件夹
        self.dir.mkdir(parents=True, exist_ok=True)

    # 发送消息
    def send(self, sender: str, to: str, content: str, msg_type: str = "message", extra: dict = None) -> str:
        """
        向指定队友发送消息。
        Args:
            sender: 发送者名称
            to: 接收者名称
            content: 消息内容
            msg_type: 消息类型（message/broadcast/system）
            extra: 额外字段
        Returns:
            发送成功的提示字符串
        """
        msg = {
            "type": msg_type,
            "from": sender,
            "content": content,
            "timestamp": time.time(),
        }
        # 添加额外字段
        if extra:
            msg.update(extra)

        # 写入文件
        path = self.dir / f"{to}.jsonl"
        #"a" = append 追加模式→ 不会覆盖原有内容，只会在后面加一行
        #as f = 给打开的文件起一个小名，叫 f
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(msg, ensure_ascii=False) + "\n")
        return f"{sender} → {to}: {content[:60]}"


    # 广播
    """
    sender：谁发的（比如 lead）
    content：发什么内容
    msg_type：消息类型（默认广播）
    """
    def broadcast(self, sender: str, content: str, msg_type: str = "broadcast") -> str:
        """
        向团队内除发送者外的所有成员广播消息。
        先读取 team config 获取成员列表，然后逐个发送。
        """
        # 延迟导入避免循环依赖,读取team config
        from tools.team import TEAM

        members = TEAM.list_members()
        count = 0
        for m in members:
            if m["name"] != sender:
                self.send(sender, m["name"], content, msg_type)
                count += 1
        return f" {sender} 广播给 {count} 人: {content[:60]}"



    # 读取收件箱
    def read_inbox(self, name: str) -> str:
        """
        读取并清空指定队友的收件箱。
        Args:
            name: 队友名称
        Returns:
            收件箱内容的 JSON 字符串。空收件箱返回 "[]"。
        """
        path = self.dir / f"{name}.jsonl"
        if not path.exists():
            return "[]"

        text = path.read_text(encoding="utf-8").strip()
        if not text:
            return "[]"

        msgs = []
        for line in text.splitlines():
            line = line.strip()
            if line:
                try:
                    msgs.append(json.loads(line))
                except json.JSONDecodeError:
                    continue

        # drain-on-read: 读取后清空，防止重复消费
        path.write_text("", encoding="utf-8")
        return json.dumps(msgs, indent=2, ensure_ascii=False)


# 队友也需要使用协议工具（响应 shutdown、提交 plan）
from tools.protocols import PROTOCOLS

# ==================== 队友管理器 ====================
# AI 团队的人事处 + 花名册管理员
# 维护团队名册（config.json）和队友生命周期。
# 每个队友在独立的守护线程中运行自己的 agent loop。
# 管理一群 AI 队友：谁在团队里、状态是什么、线程是否活着、配置存在哪里。
# config.json 格式：
# {
#   "members": [
#     {"name": "alice", "role": "coder", "status": "working", "created_at": 1234567890},
#     ...
#   ]
# }


# 类定义：队友管理器
class TeammateManager:
    """
    给团队建个文件夹
    加载花名册
    准备好存线程、停止标记、锁
    """
    def __init__(self, team_dir: Path):
        self.dir = team_dir # 团队文件夹（.team）
        self.dir.mkdir(parents=True, exist_ok=True) #没有就创建
        self.config_path = self.dir / "config.json" # 花名册路径：.team/config.json
        self.config = self._load_config()           # 加载花名册
        # 存活的线程引用 {name: Thread}
        self.threads = {}                           # 存活着的线程（谁在后台跑）
        # 停止标志 {name: bool}，用于优雅关闭
        self._stop_flags = {}
        # 线程锁：保护 config 和 threads 的并发访问
        self._lock = threading.Lock()               # 一把锁！防止多线程改数据混乱


    #加载花名册,开机时把团队成员读进来
    def _load_config(self) -> dict:
        if self.config_path.exists():
            #读取并转成json,读 config.json
            return json.loads(self.config_path.read_text(encoding="utf-8"))
        return {"members": []}

    #保存花名册（写回 config.json）
    #新增 / 删除队友时保存到磁盘
    def _save_config(self):
        self.config_path.write_text(
            json.dumps(self.config, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )
    #根据名字找队友
    def _find_member(self, name: str) -> dict:
        for m in self.config["members"]:
            if m["name"] == name:
                return m
        return None




    # ---------- 生命周期管理 ----------
    #招人、开除、关闭


    #创建队友 → 写进花名册 → 启动一个独立线程让 AI 在后台一直跑
    def spawn(self, name: str, role: str, prompt: str) -> str:
        """
        创建新队友并启动其 agent loop。
        Args:
            name: 队友名称（唯一标识）
            role: 角色描述（如 coder, tester, reviewer）
            prompt: 初始指令/任务描述
        Returns:
            创建成功的提示字符串
        """
        # 加锁！ 防止同时创建多人导致花名册错乱
        with self._lock:
            if self._find_member(name):
                return f"队友 '{name}' 已存在"
            member = {
                "name": name,
                "role": role,
                "status": "working",
                "created_at": time.time(),
            }
            #把队友信息写入 config.json 就是在花名册持久化保存！重启程序还在
            self.config["members"].append(member)
            self._save_config()
            #给这个新队友设置：“不要停止，继续运行”
            self._stop_flags[name] = False

        # 启动守护线程运行队友的 agent loop
        #thread = threading.Thread创建一个新线程（相当于给 AI 开一个独立后台房间）
        #跑循环，传参数，开守护线程，主程序关掉，这个 AI 也自动关掉
        thread = threading.Thread(
            target=self._teammate_loop,
            args=(name, role, prompt),
            daemon=True,
        )
        #启动线程
        thread.start()
        #创建一个新线程 → 在后台运行这个 AI 的独立思考循环
        self.threads[name] = thread
        return f" 队友 '{name}' 已创建（角色: {role}）"

    # 让 AI 队友安全下班
    def shutdown(self, name: str) -> str:
        """请求队友优雅关闭（设置停止标志）。"""
        with self._lock:
            member = self._find_member(name)
            if not member:
                return f"队友 '{name}' 不存在"
            #停止标记设为 True，告诉这个 AI 线程：下一轮循环请停止
            self._stop_flags[name] = True
            #状态设为 shutdown，已关闭
            member["status"] = "shutdown"
            self._save_config()
        return f" 队友 '{name}' 已请求关闭"

    # 删除开除队友
    def remove(self, name: str) -> str:
        """从名册中移除队友。"""
        with self._lock:
            member = self._find_member(name)
            if not member:
                return f"队友 '{name}' 不存在"
            self.config["members"] = [m for m in self.config["members"] if m["name"] != name]
            self._save_config()
            self._stop_flags[name] = True
        return f" 队友 '{name}' 已移除"


    # ---------- 查询 ----------
    #列出所有队友
    def list_members(self) -> list:
        """返回当前所有成员列表（副本）。"""
        return list(self.config.get("members", []))
    #生成团队名册
    def list_team(self) -> str:
        """生成人类可读的团队名册。"""
        members = self.config.get("members", [])
        if not members:
            return "暂无队友"

        lines = ["\n 团队名册:", "-" * 40]
        for m in members:
            status_icon = {
                "working": "🟢",
                "idle": "🟡",
                "shutdown": "🔴",
            }.get(m.get("status", "idle"), "⚪")
            # 状态图标
            lines.append(f"{status_icon} {m['name']} ({m['role']}) — {m.get('status', 'idle')}")
        return "\n".join(lines)

    #获取队友状态
    def get_status(self, name: str) -> str:
        """获取单个队友的状态。"""
        member = self._find_member(name)
        # 没有这个队友
        if not member:
            return f"队友 '{name}' 不存在"
        return f"[{name}] 角色: {member['role']}, 状态: {member['status']}"

    # ==================== 队友 Agent Loop (s11 自治版) ====================
    #
    # 每个队友在独立线程中运行，生命周期分为两个阶段交替执行：
    #   WORK  →  IDLE  →  WORK  →  IDLE  →  ... →  SHUTDOWN
    #
    # WORK 阶段（工作中）：
    #   - 正常执行工具调用，处理任务
    #   - 当 LLM 不再调用工具、调用了 idle 工具、或达到最大轮次时，进入 IDLE
    #
    # IDLE 阶段（空闲等待）：
    #   - 每 5 秒轮询一次收件箱和任务看板
    #   - 如果有新消息 → 注入上下文 → 回到 WORK
    #   - 如果有可认领的无人任务 → 自动认领 → 回到 WORK
    #   - 60 秒超时无任何事件 → 自动关机
    #
    # 自治特性：
    #   1. 自动扫描任务看板，认领没人做的任务
    #   2. 自动响应收件箱消息
    #   3. 上下文压缩后自动重注入身份（防止失忆）

    # 参数
    IDLE_POLL_INTERVAL = 5      # 秒：空闲轮询间隔
    IDLE_TIMEOUT = 60           # 秒：空闲超时时长
    WORK_MAX_ROUNDS = 50        # 每轮 WORK 阶段最多 LLM 调用次数

    # 工具
    def _teammate_loop(self, name: str, role: str, prompt: str):
        """队友的自治 agent loop（在守护线程中运行）。"""
        client = OpenAI(api_key=DEEPSEEK_API_KEY, base_url=BASE_URL)
        # 队友可用的工具映射
        teammate_handlers = {
            "bash": run_bash,
            "read_file": run_read_file,
            "write_file": run_write_file,
            "edit_file": run_edit_file,
            "todo": TODO.update,
            "load_skill": load_skill,
            "team_send": lambda **kw: BUS.send(name, kw["to"], kw.get("content", ""), kw.get("msg_type", "message")),
            # 协议工具（s10）
            "shutdown_response": lambda **kw: PROTOCOLS.respond_shutdown(kw["request_id"], kw["approve"], kw.get("reason", "")),
            "plan_request": lambda **kw: PROTOCOLS.submit_plan(name, kw["plan"]),
            # 自治工具（s11）
            "claim_task": lambda **kw: self._claim_task_for_teammate(name, kw["task_id"]),
        }
        # 系统提示
        system_msg = (
            f"你是团队中的 {role}，名字是 {name}。\n"
            f"你有权限使用工具完成任务，并可以通过 team_send 工具与其他队友通信。\n"
            f"你可以使用 claim_task 工具从任务看板认领无人做的任务。\n"
            f"当你当前没有紧急工作时，可以使用 idle 工具进入空闲等待状态。\n"
            f"空闲期间你会自动检查新消息和可认领的任务。\n"
            f"你的工作目录是: {WORKDIR}"
        )
        # 初始消息
        messages = [
            {"role": "system", "content": system_msg},
            {"role": "user", "content": prompt},
        ]

        # 发送欢迎消息到自己的收件箱
        BUS.send("system", name, f"欢迎加入团队！你的角色是 {role}。请按指令开始工作，空闲时可自动认领任务。")

        # ===== 外层循环：WORK ↔ IDLE =====
        while True:
            # 检查停止标志
            if self._stop_flags.get(name, False):
                break

            # ---------- 身份重注入（防止上下文压缩后失忆）----------
            # 如果消息历史被压缩到只剩 system + 1-2 条，重新注入身份提示
            if len(messages) <= 3:
                # 身份提示
                identity_msg = {
                    "role": "user",
                    "content": f"<identity>你是 '{name}'，角色: {role}。继续你的工作。</identity>",
                }
                # 插入到 system 之后
                if messages and messages[0].get("role") == "system":
                    messages.insert(1, identity_msg)
                else:
                    messages.insert(0, identity_msg)

            # ==================== WORK 阶段 ====================
            self._set_status(name, "working")
            # 执行 LLM
            idle_requested = self._work_phase(name, client, messages, teammate_handlers)

            # 检查停止标志
            if self._stop_flags.get(name, False):
                break

            # ==================== IDLE 阶段 ====================
            self._set_status(name, "idle")
            resume = self._idle_poll(name, messages)
            if not resume:
                # 超时关机
                break

            # 从 IDLE 回到 WORK，继续循环

        # 循环结束，标记为关机
        self._set_status(name, "shutdown")
        print(f"🛑 队友 '{name}' 已自动关机")

    # 空闲轮询
    def _work_phase(self, name: str, client, messages: list, handlers: dict) -> bool:
        """
        WORK 阶段：正常执行工具调用。

        Returns:
            True: 队友主动调用了 idle 工具
            False: LLM 不再调用工具 或 达到最大轮次
        """
        from tools.tool_defs import TEAMMATE_TOOLS

        # 紧急停止**“看门狗”（Watchdog）**
        # range() 是 Python 的一个内置函数，用来生成一个整数序列。它通常和 for 循环搭配使用，告诉程序“这个循环要跑多少次”。
        # 1. 核心作用
        # 你可以把它想象成一个**“计数器生成器”**。
        for _ in range(self.WORK_MAX_ROUNDS):
            # 检查停止标志
            if self._stop_flags.get(name, False):
                return False

            # 检查收件箱
            inbox = BUS.read_inbox(name)
            if inbox != "[]":
                messages.append({
                    "role": "user",
                    "content": f"<inbox>\n{inbox}\n</inbox>",
                })

            # LLM 调用
            try:
                response = client.chat.completions.create(
                    model=MODEL_NAME,
                    messages=messages,
                    tools=TEAMMATE_TOOLS,
                    temperature=0.1,
                )
            except Exception as e:
                BUS.send("system", name, f"LLM 调用错误: {e}")
                return False

            msg = response.choices[0].message
            messages.append(msg.model_dump(exclude_unset=True))

            # LLM 不再调用工具 → 进入 IDLE
            if not msg.tool_calls:
                return False

            # 执行工具
            tool_results = []
            idle_requested = False
            for call in msg.tool_calls:
                try:
                    args = json.loads(call.function.arguments)
                    # 特殊处理 idle 工具：队友主动要求进入空闲
                    if call.function.name == "idle":
                        idle_requested = True
                        out = f"{name} 进入空闲状态"
                    else:
                        handler = handlers[call.function.name]
                        out = handler(**args)
                except Exception as e:
                    out = f"错误: {str(e)}"
                # 返回结果
                tool_results.append({
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": out,
                })
            messages.extend(tool_results)

            if idle_requested:
                return True

        return False

    # IDLE 阶段
    def _idle_poll(self, name: str, messages: list) -> bool:
        """
        IDLE 阶段：轮询收件箱和任务看板。

        Returns:
            True: 有新事件（消息或可认领任务），应回到 WORK
            False: 超时，应关机
        """
        from tools.task_system import TASKS

        # 轮询次数
        #这是 Python 中的整除运算符（Floor Division）。它会做除法，然后向下取整，只保留整数部分。
        #例如：10 // 3 的结果是 3（而不是 3.333...）
        #IDLE_TIMEOUT总的耐心限度   IDLE_POLL_INTERVAL检查的频率
        max_polls = self.IDLE_TIMEOUT // self.IDLE_POLL_INTERVAL
        for i in range(max_polls):
            # 检查停止标志
            if self._stop_flags.get(name, False):
                return False
            # 睡一会儿再查
            time.sleep(self.IDLE_POLL_INTERVAL)

            # 1. 检查收件箱
            inbox = BUS.read_inbox(name)
            if inbox != "[]":
                messages.append({
                    "role": "user",
                    "content": f"<inbox>\n{inbox}\n</inbox>",
                })
                print(f" 队友 '{name}' 收到新消息，从空闲恢复工作")
                return True

            # 2. 扫描任务看板，认领无人做的任务
            unclaimed = TASKS.scan_unclaimed()
            if unclaimed:
                task = unclaimed[0]
                result = TASKS.claim_task(task["id"], name)
                messages.append({
                    "role": "user",
                    "content": f"<auto-claimed>{result}\n请开始执行这个任务。完成后标记为 completed。\u003c/auto-claimed>",
                })
                print(f"🎯 队友 '{name}' 自动认领任务 #{task['id']}，从空闲恢复工作")
                return True

        # 超时关机
        print(f"⏰ 队友 '{name}' 空闲 {self.IDLE_TIMEOUT} 秒无事件，自动关机")
        return False

    # 任务认领
    def _claim_task_for_teammate(self, name: str, task_id: int) -> str:
        """队友通过 claim_task 工具认领任务的包装。"""
        from tools.task_system import TASKS
        return TASKS.claim_task(task_id, name)

    # 状态更新
    def _set_status(self, name: str, status: str):
        """更新队友状态（线程安全）。"""
        with self._lock:
            member = self._find_member(name)
            if member:
                member["status"] = status
                self._save_config()


# ==================== 全局实例 ====================
# MessageBus 和 TeammateManager 都是进程级单例
# 确保所有组件共享同一个消息总线和团队名册

BUS = MessageBus(WORKDIR / ".team" / "inbox")
TEAM = TeammateManager(WORKDIR / ".team")
