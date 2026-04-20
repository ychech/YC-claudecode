import subprocess
import threading
import uuid
from config import WORKDIR

# ==================== 后台任务管理器 ====================
#
# 核心思想：
#   Agent 循环是单线程的，但某些命令（npm install、pytest、docker build）
#   可能要跑几分钟。如果阻塞等待，模型只能干等。
#
#   BackgroundManager 把这些耗时操作丢到「守护线程」里执行，
#   主线程立刻返回 task_id，模型可以继续思考、执行其他工具。
#
#   子进程完成后，结果进入「通知队列」。
#   主循环每轮调用 drain_notifications() 取出通知，
#   伪装成 user 消息注入对话，让 LLM "感知" 到任务已完成。
#
# 线程安全：
#   _lock (threading.Lock) 保护共享状态：
#   - tasks 字典（所有后台任务的状态和结果）
#   - _notification_queue（待注入 LLM 的完成通知）


# 后台任务管理器
class BackgroundManager:
    def __init__(self):
        # tasks: {task_id -> {"status": "running"/"completed", "command": str, "result": str}}
        self.tasks = {}
        # 通知队列：后台线程完成后把结果放进来，主线程定期消费
        self._notification_queue = []
        # 线程锁：保护共享数据，防止并发读写冲突
        self._lock = threading.Lock()

    # 启动后台任务
    def run(self, command: str) -> str:
        """
        启动后台任务，立即返回 task_id。

        流程：
        1. 生成唯一 task_id（uuid 前 8 位）
        2. 记录任务状态为 "running"
        3. 启动守护线程执行命令
        4. 立即返回，不阻塞主线程

        Args:
            command: 要执行的 shell 命令

        Returns:
            包含 task_id 的提示字符串
        """
        task_id = str(uuid.uuid4())[:8]
        self.tasks[task_id] = {"status": "running", "command": command, "result": ""}

        # daemon=True: 主线程退出时，守护线程会自动结束，不会变成僵尸进程

        #创建一个新线程
        thread = threading.Thread(
            #让这个线程去执行 _execute () 这个方法，也就是真正去跑 shell 命令
            #把 任务 ID 和 要执行的命令 传给 _execute
            #最重要：设置为守护线程意思：
            #主线程（AI）一旦退出 / 关闭，这个后台线程立刻自动死掉，不会残留、不会变成僵尸进程。
            target=self._execute, args=(task_id, command), daemon=True
        )
        thread.start()
        return f" 后台任务 {task_id} 已启动: {command}"


    # 后台线程
    def _execute(self, task_id, command):
        """
        后台线程的执行体。
        在单独的线程里运行 subprocess，完成后更新状态并推入通知队列。
        注意：这个方法在守护线程中运行，不能抛异常到主线程。

        Args:
            task_id: 任务唯一标识
            command: 要执行的 shell 命令
        """
        try:
            # shell=True: 通过 shell 执行命令，支持管道、重定向等，支持复杂命令（管道、&& 等）
            # cwd=WORKDIR: 在工作目录下执行，确保路径正确
            # capture_output=True: 捕获 stdout 和 stderr
            # text=True: 以文本模式返回结果（而非 bytes）
            # timeout=300: 最多等 5 分钟，防止无限挂起，超时就杀掉
            r = subprocess.run(
                command, shell=True, cwd=WORKDIR,
                capture_output=True, text=True, timeout=300
            )
            # 合并 stdout 和 stderr，strip 去掉首尾空白，把正常输出 + 错误信息合并，去掉多余空格
            # 截断到 50000 字符，防止超大输出占内存
            output = (r.stdout + r.stderr).strip()[:50000]
        except subprocess.TimeoutExpired:
            output = "错误: 超时 (300s)"
        except Exception as e:
            output = f"错误: {str(e)}"

        # 加锁修改共享状态（线程安全）
        # 注意：这里不能抛异常，因为异常会被主线程捕获，导致模型卡住
        # 加锁!，防止主线程和后台线程同时改数据导致错乱
        # with 是 Python 中专门用于资源管理的语法，核心作用是自动创建、自动释放资源，不用手动写关闭代码，避免内存泄漏、文件未关闭等问题。
        with self._lock:
            # 更新任务状态为完成
            self.tasks[task_id]["status"] = "completed"
            # 保存完整结果（截断到 5000 字符）
            self.tasks[task_id]["result"] = output[:5000]
            # 推入通知队列（截断到 500 字符，因为 LLM 上下文有限）
            self._notification_queue.append({
                "task_id": task_id,
                "command": command,
                "result": output[:500],
            })


    # 通知队列
    def drain_notifications(self) -> list:
        """
        取出所有未读通知并清空队列。
        由主循环每轮调用。线程安全地消费通知队列，
        返回的列表包含所有新完成的通知。
        Returns:
            list[dict]: 每个 dict 包含 task_id、command、result
        """
        with self._lock:
            # 复制当前队列内容
            #为什么要复制？self._notification_queue 是一个共享的列表，可能在程序运行过程中被其他部分（比如后台任务）随时修改（添加或删除元素）
            #当你正在遍历 notifs 时，如果另一个线程往原列表里加了新东西，或者清空了原列表，你的遍历可能会出错或漏掉数据。
            #快照”机制，即使下一秒原队列被清空了，你手里的 notifs 依然保留着刚才那些通知。
            notifs = self._notification_queue[:]
            # 清空队列（防止重复通知）
            self._notification_queue.clear()
            return notifs


    # 检查任务
    def check(self, task_id: str = None) -> str:
        """
        查看后台任务状态。
        Args:
            task_id: 要查看的任务 ID。如果为 None，则查看所有任务。
        Returns:
            人类可读的状态字符串
        """
        # 查看单个任务
        if task_id:
            task = self.tasks.get(task_id)
            if not task:
                return f"任务 {task_id} 不存在"
            status = "完成" if task["status"] == "completed" else "运行中"
            # 只展示前 200 字结果，避免刷屏
            result = f"\n输出: {task['result'][:200]}" if task["result"] else ""
            return f"[{task_id}] {status}: {task['command']}{result}"

        # 查看所有任务
        if not self.tasks:
            return "暂无后台任务"

        lines = ["\n 后台任务状态:"]
        for tid, task in self.tasks.items():
            icon = "对" if task["status"] == "completed" else "重复"
            # 命令截断到 60 字符，保持输出整洁
            lines.append(f"{icon} [{tid}] {task['status']}: {task['command'][:60]}")
        return "\n".join(lines)


# 全局单例：整个进程共用同一个 BackgroundManager
# 确保所有后台任务的状态和通知队列统一管理
BG = BackgroundManager()
