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
class MessageBus:
    def __init__(self, inbox_dir: Path):
        self.dir = inbox_dir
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

    # ---------- 队友 Agent Loop ----------
    #
    # 每个队友在独立线程中运行，拥有：
    #   1. 自己的 OpenAI 客户端
    #   2. 自己的消息历史
    #   3. 基础工具（bash/read_file/write_file/edit_file/todo/load_skill）
    #   4. team_send 工具（向其他队友发消息）
    #
    # 每轮 LLM 调用前自动检查收件箱，将新消息注入上下文。

    # 队友的 LLM 模型
    def _teammate_loop(self, name: str, role: str, prompt: str):
        """队友的独立 agent loop（在守护线程中运行）。"""
        client = OpenAI(api_key=DEEPSEEK_API_KEY, base_url=BASE_URL)

        # 队友可用的工具映射（基础工具 + 发消息 + 协议响应/提交）
        teammate_handlers = {
            "bash": run_bash,
            "read_file": run_read_file,
            "write_file": run_write_file,
            "edit_file": run_edit_file,
            "todo": TODO.update,
            "load_skill": load_skill,
            "team_send": lambda **kw: BUS.send(name, kw["to"], kw.get("content", ""), kw.get("msg_type", "message")),
            # --- 协议工具（s10）---
            # 收到领导的 shutdown_request 后，用此工具回复批准/拒绝
            "shutdown_response": lambda **kw: PROTOCOLS.respond_shutdown(kw["request_id"], kw["approve"], kw.get("reason", "")),
            # 向领导提交计划审批请求
            "plan_request": lambda **kw: PROTOCOLS.submit_plan(name, kw["plan"]),
        }

        # 队友的 system prompt
        system_msg = (
            f"你是团队中的 {role}，名字是 {name}。\n"
            f"你有权限使用工具完成任务，并可以通过 team_send 工具与其他队友通信。\n"
            f"你的工作目录是: {WORKDIR}"
        )

        messages = [
            {"role": "system", "content": system_msg},
            {"role": "user", "content": prompt},
        ]

        # 发送欢迎消息到自己的收件箱（确保第一次就能读到）
        BUS.send("system", name, f"欢迎加入团队！你的角色是 {role}。请按指令开始工作。")

        for round_num in range(50):
            # 检查停止标志
            if self._stop_flags.get(name, False):
                break

            # ---------- 检查收件箱 ----------
            inbox = BUS.read_inbox(name)
            if inbox != "[]":
                messages.append({
                    "role": "user",
                    "content": f"<inbox>\n{inbox}\n</inbox>",
                })

            # ---------- 调用 LLM ----------
            from tools.tool_defs import TEAMMATE_TOOLS
            try:
                response = client.chat.completions.create(
                    model=MODEL_NAME,
                    messages=messages,
                    tools=TEAMMATE_TOOLS,
                    temperature=0.1,
                )
            except Exception as e:
                BUS.send("system", name, f"LLM 调用错误: {e}")
                break

            msg = response.choices[0].message
            messages.append(msg.model_dump(exclude_unset=True))

            # 没有 tool_calls 说明队友给出了最终回答，本轮结束
            if not msg.tool_calls:
                break

            # ---------- 执行工具 ----------
            tool_results = []
            for call in msg.tool_calls:
                try:
                    args = json.loads(call.function.arguments)
                    handler = teammate_handlers[call.function.name]
                    out = handler(**args)
                except Exception as e:
                    out = f"错误: {str(e)}"

                tool_results.append({
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": out,
                })
            messages.extend(tool_results)

        # 循环结束，标记为空闲
        with self._lock:
            # 标记为空闲
            member = self._find_member(name)
            if member and member["status"] != "shutdown":
                member["status"] = "idle"
                self._save_config()


# ==================== 全局实例 ====================
# MessageBus 和 TeammateManager 都是进程级单例
# 确保所有组件共享同一个消息总线和团队名册

BUS = MessageBus(WORKDIR / ".team" / "inbox")
TEAM = TeammateManager(WORKDIR / ".team")
