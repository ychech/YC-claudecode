import json
from pathlib import Path

# 任务管理
"""
个基于文件系统的任务管理器初始化逻辑，核心目的是确保新创建的任务 ID 不会与已有任务冲突
"""
class TaskManager:
    def __init__(self, tasks_dir: Path):
        self.dir = tasks_dir
        #parents=True: 如果父目录不存在（比如 data/tasks 中的 data），会自动创建。
        #exist_ok=True: 如果目录已经存在，不会报错，直接跳过。
        self.dir.mkdir(parents=True, exist_ok=True)
        #调用 _max_id() 找到当前已存在的最大任务编号。
        #在 Python 中，方法的定义顺序通常不重要，只要在使用时该方法已经存在于类中即可。
        #私有/辅助方法（Private/Helper Methods）：以 _ 开头的方法，如 _max_id。
        self._next_id = self._max_id() + 1

    # _max_id() 函数用于获取当前已存在的任务编号中的最大值。
    def _max_id(self) -> int:
        max_id = 0
        #匹配所有以 task_ 开头、.json 结尾的文件
        for f in self.dir.glob("task_*.json"):
            try:
                task = json.loads(f.read_text(encoding="utf-8"))
                max_id = max(max_id, task.get("id", 0))
            except (json.JSONDecodeError, ValueError):
                continue
        return max_id

    # _path() 函数用于获取指定任务编号的任务文件路径
    def _path(self, task_id: int) -> Path:
        return self.dir / f"task_{task_id}.json"
    # _save() 函数用于保存任务数据
    def _save(self, task: dict):
        path = self._path(task["id"])
        #把 task（字典 / 列表）变成漂亮的 JSON 字符串，indent=2：缩进 2 格，人类能看懂
        #ensure_ascii=False：允许中文，否则中文会变成乱码
        path.write_text(json.dumps(task, indent=2, ensure_ascii=False), encoding="utf-8")

    # _load() 函数用于加载任务数据
    # 根据 ID 找到对应的 JSON 文件并读取内容。
    def _load(self, task_id: int) -> dict:
        path = self._path(task_id)
        if not path.exists():
            raise ValueError(f"任务 {task_id} 不存在")
        return json.loads(path.read_text(encoding="utf-8"))

    # create() 函数用于创建任务
    #生成一个包含 id, subject, status (默认 pending) 等字段的字典。
    #ID 自增：使用 self._next_id 确保 ID 唯一，创建完后自动 +1。
    #持久化：调用 _save 把任务存成 JSON 文件。
    def create(self, subject: str, description: str = "") -> str:
        task = {
            "id": self._next_id,
            "subject": subject,
            "description": description,
            "status": "pending",
            "blockedBy": [],
            "owner": "",
        }
        self._save(task)
        self._next_id += 1
        return f" 创建任务 #{task['id']}: {subject}"

    #读取任务并以格式化的 JSON 字符串返回，方便人类阅读。
    def get(self, task_id: int) -> str:
        task = self._load(task_id)
        return json.dumps(task, indent=2, ensure_ascii=False)
    #灵活更新：支持修改状态 (status)、负责人 (owner)、描述 (description)
    #依赖处理：
    #add_blocked_by: 添加前置任务（例如：任务 2 依赖任务 1）
    #remove_blocked_by: 移除依赖
    def update(self, task_id: int, status: str = None,
               add_blocked_by: list = None, remove_blocked_by: list = None,
               owner: str = None, description: str = None) -> str:
        task = self._load(task_id)

        #状态更新
        if status is not None:
            task["status"] = status
            if status == "completed":
                self._clear_dependency(task_id)

        #安全检查：只有当用户确实传入了要增加的依赖列表时，才执行这个逻辑。如果没传（即为 None），就跳过，保持原样。
        if add_blocked_by is not None:
            task["blockedBy"] = list(set(task["blockedBy"] + add_blocked_by))

        #移除依赖
        if remove_blocked_by is not None:
            task["blockedBy"] = [x for x in task["blockedBy"] if x not in remove_blocked_by]

        if owner is not None:
            task["owner"] = owner

        if description is not None:
            task["description"] = description

        self._save(task)
        return f" 更新任务 #{task_id}"

    #清理依赖
    def _clear_dependency(self, completed_id: int):
        for f in self.dir.glob("task_*.json"):
            try:
                task = json.loads(f.read_text(encoding="utf-8"))
                blocked = task.get("blockedBy", [])
                if completed_id in blocked:
                    blocked.remove(completed_id)
                    task["blockedBy"] = blocked
                    self._save(task)
            except (json.JSONDecodeError, ValueError):
                continue
    #列出所有任务
    #读取文件夹里所有 task_*.json 任务文件，生成一段漂亮、人类能看懂的「任务清单文本」
    def list_all(self) -> str:
        tasks = []
        for f in sorted(self.dir.glob("task_*.json"), key=lambda p: p.stat().st_mtime):
            try:
                task = json.loads(f.read_text(encoding="utf-8"))
                tasks.append(task)
            except (json.JSONDecodeError, ValueError):
                continue

        if not tasks:
            return "暂无任务"

        lines = ["\n 任务列表:", "-" * 50]
        for t in tasks:
            icon = {"done": "[x]", "completed": "[x]", "in_progress": "[>]", "pending": "[ ]"}.get(t.get("status", "pending"), "[?]")
            deps = f" (依赖: {t.get('blockedBy', [])})" if t.get("blockedBy") else ""
            owner = f" [{t.get('owner', '')}]" if t.get("owner") else ""
            lines.append(f"{icon} #{t['id']} {t.get('subject', '')}{deps}{owner}")

        ready = [t for t in tasks if t.get("status") == "pending" and not t.get("blockedBy")]
        blocked = [t for t in tasks if t.get("status") == "pending" and t.get("blockedBy")]
        done = [t for t in tasks if t.get("status") in ("completed", "done")]

        lines.extend([
            "-" * 50,
            f" 可执行 ({len(ready)}): " + ", ".join(f"#{t['id']}" for t in ready) if ready else "可执行: 无",
            f" 被阻塞 ({len(blocked)}): " + ", ".join(f"#{t['id']}" for t in blocked) if blocked else "被阻塞: 无",
            f" 已完成 ({len(done)}): " + ", ".join(f"#{t['id']}" for t in done) if done else "已完成: 无",
        ])
        return "\n".join(lines)

    # delete() 函数用于删除任务，直接从磁盘上移除对应的 .json 文件 (path.unlink())。
    def delete(self, task_id: int) -> str:
        path = self._path(task_id)
        if not path.exists():
            return f"任务 {task_id} 不存在"
        path.unlink()
        return f" 删除任务 #{task_id}"

    # ==================== 自治任务认领（s11 新增）====================

    def claim_task(self, task_id: int, owner_name: str) -> str:
        """
        队友认领任务。

        条件：
        - 任务必须存在
        - 状态必须是 pending
        - 没有 owner（未被认领）
        - 没有被阻塞（blockedBy 为空）

        认领后设置 owner 和状态为 in_progress。
        """
        try:
            task = self._load(task_id)
        except ValueError:
            return f"任务 {task_id} 不存在"

        if task.get("status") != "pending":
            return f"任务 #{task_id} 不是待认领状态（当前: {task.get('status')}）"
        if task.get("owner"):
            return f"任务 #{task_id} 已被 {task['owner']} 认领"
        if task.get("blockedBy"):
            return f"任务 #{task_id} 被阻塞，无法认领（依赖: {task['blockedBy']}）"

        task["owner"] = owner_name
        task["status"] = "in_progress"
        self._save(task)
        return f"🎯 {owner_name} 认领任务 #{task_id}: {task.get('subject', '')}"

    def scan_unclaimed(self) -> list:
        """
        扫描所有未被认领且可执行的任务。

        返回按创建时间排序的任务列表，每个任务是完整的 dict。
        """
        unclaimed = []
        for f in sorted(self.dir.glob("task_*.json"), key=lambda p: p.stat().st_mtime):
            try:
                task = json.loads(f.read_text(encoding="utf-8"))
                if (task.get("status") == "pending"
                        and not task.get("owner")
                        and not task.get("blockedBy")):
                    unclaimed.append(task)
            except (json.JSONDecodeError, ValueError):
                continue
        return unclaimed


from config import WORKDIR
TASKS = TaskManager(WORKDIR / ".tasks")
