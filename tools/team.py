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


class MessageBus:
    def __init__(self, inbox_dir: Path):
        self.dir = inbox_dir
        self.dir.mkdir(parents=True, exist_ok=True)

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

        path = self.dir / f"{to}.jsonl"
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(msg, ensure_ascii=False) + "\n")
        return f"📨 {sender} → {to}: {content[:60]}"

    def broadcast(self, sender: str, content: str, msg_type: str = "broadcast") -> str:
        """
        向团队内除发送者外的所有成员广播消息。

        先读取 team config 获取成员列表，然后逐个发送。
        """
        # 延迟导入避免循环依赖
        from tools.team import TEAM

        members = TEAM.list_members()
        count = 0
        for m in members:
            if m["name"] != sender:
                self.send(sender, m["name"], content, msg_type)
                count += 1
        return f"📢 {sender} 广播给 {count} 人: {content[:60]}"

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


# ==================== 队友管理器 ====================
#
# 维护团队名册（config.json）和队友生命周期。
# 每个队友在独立的守护线程中运行自己的 agent loop。
#
# config.json 格式：
# {
#   "members": [
#     {"name": "alice", "role": "coder", "status": "working", "created_at": 1234567890},
#     ...
#   ]
# }


class TeammateManager:
    def __init__(self, team_dir: Path):
        self.dir = team_dir
        self.dir.mkdir(parents=True, exist_ok=True)
        self.config_path = self.dir / "config.json"
        self.config = self._load_config()
        # 存活的线程引用 {name: Thread}
        self.threads = {}
        # 停止标志 {name: bool}，用于优雅关闭
        self._stop_flags = {}
        # 线程锁：保护 config 和 threads 的并发访问
        self._lock = threading.Lock()

    def _load_config(self) -> dict:
        if self.config_path.exists():
            return json.loads(self.config_path.read_text(encoding="utf-8"))
        return {"members": []}

    def _save_config(self):
        self.config_path.write_text(
            json.dumps(self.config, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )

    def _find_member(self, name: str) -> dict:
        for m in self.config["members"]:
            if m["name"] == name:
                return m
        return None

    # ---------- 生命周期管理 ----------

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
        with self._lock:
            if self._find_member(name):
                return f"队友 '{name}' 已存在"

            member = {
                "name": name,
                "role": role,
                "status": "working",
                "created_at": time.time(),
            }
            self.config["members"].append(member)
            self._save_config()
            self._stop_flags[name] = False

        # 启动守护线程运行队友的 agent loop
        thread = threading.Thread(
            target=self._teammate_loop,
            args=(name, role, prompt),
            daemon=True,
        )
        thread.start()
        self.threads[name] = thread
        return f"🚀 队友 '{name}' 已创建（角色: {role}）"

    def shutdown(self, name: str) -> str:
        """请求队友优雅关闭（设置停止标志）。"""
        with self._lock:
            member = self._find_member(name)
            if not member:
                return f"队友 '{name}' 不存在"
            self._stop_flags[name] = True
            member["status"] = "shutdown"
            self._save_config()
        return f"🛑 队友 '{name}' 已请求关闭"

    def remove(self, name: str) -> str:
        """从名册中移除队友。"""
        with self._lock:
            member = self._find_member(name)
            if not member:
                return f"队友 '{name}' 不存在"
            self.config["members"] = [m for m in self.config["members"] if m["name"] != name]
            self._save_config()
            self._stop_flags[name] = True
        return f"🗑 队友 '{name}' 已移除"

    # ---------- 查询 ----------

    def list_members(self) -> list:
        """返回当前所有成员列表（副本）。"""
        return list(self.config.get("members", []))

    def list_team(self) -> str:
        """生成人类可读的团队名册。"""
        members = self.config.get("members", [])
        if not members:
            return "暂无队友"

        lines = ["\n👥 团队名册:", "-" * 40]
        for m in members:
            status_icon = {
                "working": "🟢",
                "idle": "🟡",
                "shutdown": "🔴",
            }.get(m.get("status", "idle"), "⚪")
            lines.append(f"{status_icon} {m['name']} ({m['role']}) — {m.get('status', 'idle')}")
        return "\n".join(lines)

    def get_status(self, name: str) -> str:
        """获取单个队友的状态。"""
        member = self._find_member(name)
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

    def _teammate_loop(self, name: str, role: str, prompt: str):
        """队友的独立 agent loop（在守护线程中运行）。"""
        client = OpenAI(api_key=DEEPSEEK_API_KEY, base_url=BASE_URL)

        # 队友可用的工具映射（比主代理少，主要是基础工具 + 发消息）
        teammate_handlers = {
            "bash": run_bash,
            "read_file": run_read_file,
            "write_file": run_write_file,
            "edit_file": run_edit_file,
            "todo": TODO.update,
            "load_skill": load_skill,
            "team_send": lambda **kw: BUS.send(name, kw["to"], kw.get("content", ""), kw.get("msg_type", "message")),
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
            member = self._find_member(name)
            if member and member["status"] != "shutdown":
                member["status"] = "idle"
                self._save_config()


# ==================== 全局实例 ====================
# MessageBus 和 TeammateManager 都是进程级单例
# 确保所有组件共享同一个消息总线和团队名册

BUS = MessageBus(WORKDIR / ".team" / "inbox")
TEAM = TeammateManager(WORKDIR / ".team")
