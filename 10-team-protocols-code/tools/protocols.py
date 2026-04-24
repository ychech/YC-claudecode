import uuid
import threading

# ==================== 团队协议系统 ====================
#
# 为团队协作提供结构化的 request-response 协议。
# 核心思想：
#   1. 一方发起带唯一 request_id 的请求
#   2. 另一方引用同一 request_id 做 approve/reject 响应
#   3. 双方通过统一的 FSM 追踪状态
#
# 当前支持两种协议：
#   - Shutdown Protocol:     领导请求队友优雅关闭
#   - Plan Approval Protocol: 队友提交计划，领导审批
#
# 统一 FSM:
#   pending --approve--> approved
#   pending --reject---> rejected
#
# 设计优势：
#   1. 同一套 FSM 模板可复用于任何协商场景
#   2. request_id 确保请求和响应一一对应，不会串线
#   3. 所有协议通过消息总线传输，天然持久化

# 协议管理器
class ProtocolManager:
    """
    统一协议管理器。
    内部维护两个请求追踪器：
      - shutdown_requests:  {req_id: {"target": str, "status": str}}
      - plan_requests:      {req_id: {"from": str, "plan": str, "status": str}}
    """
    # 构造函数
    def __init__(self):
        #请求和锁
        self.shutdown_requests = {}
        self.plan_requests = {}
        self._lock = threading.Lock()

    # ---------- 辅助方法 ----------
    def _new_req_id(self) -> str:
        """生成 8 位唯一请求 ID。"""
        return str(uuid.uuid4())[:8]
    # ---------- 状态更新 ----------
    def _update_status(self, tracker: dict, req_id: str, status: str) -> str:
        """更新指定请求的状态，返回更新结果提示。"""
        with self._lock:
            req = tracker.get(req_id)
            if not req:
                return f"请求 {req_id} 不存在"
            req["status"] = status
            return f"请求 {req_id} 状态更新为 {status}"


    # ==================== Shutdown Protocol 关机协议====================
    def request_shutdown(self, teammate_name: str) -> str:
        """
        领导向指定队友发起关机请求。
        流程：
        1. 生成 request_id
        2. 记录到追踪器（状态 pending）
        3. 通过消息总线发送 shutdown_request 消息
        Args:
            teammate_name: 目标队友名称
        Returns:
            发送成功的提示，包含 request_id
        """
        # 生成 request_id
        req_id = self._new_req_id()
        with self._lock:
            self.shutdown_requests[req_id] = {
                "target": teammate_name,
                "status": "pending",
            }
        # 通过 BUS 发送请求（延迟导入避免循环依赖）
        #从 team.py 这个工具文件里，把已经造好的「消息邮箱工具」拿过来用。
        from tools.team import BUS
        BUS.send(
            "lead",
            teammate_name,
            f"请优雅关闭。如果你当前没有关键工作，请批准关机请求。",
            msg_type="shutdown_request",
            extra={"request_id": req_id},
        )
        return f"🛑 关机请求 {req_id} 已发送给 '{teammate_name}'（状态: pending）"

    # 处理
    def respond_shutdown(self, req_id: str, approve: bool, reason: str = "") -> str:
        """
        队友响应关机请求。
        更新本地追踪器状态，并发送响应消息给领导。
        Args:
            req_id: 对应的请求 ID
            approve: True=批准，False=拒绝
            reason: 拒绝原因（可选）
        Returns:
            响应结果提示
        """
        status = "approved" if approve else "rejected"
        result = self._update_status(self.shutdown_requests, req_id, status)

        from tools.team import BUS
        BUS.send(
            "teammate",
            "lead",
            f"关机请求 {req_id} {'已批准' if approve else '已拒绝'}。{reason}",
            msg_type="shutdown_response",
            extra={"request_id": req_id, "approve": approve},
        )
        return result
    # 列出
    def list_shutdown_requests(self) -> str:
        """列出所有关机请求状态。"""
        if not self.shutdown_requests:
            return "暂无关机请求"
        lines = ["\n🛑 关机请求:"]
        for rid, req in self.shutdown_requests.items():
            icon = {"pending": "等待", "approved": "对", "rejected": "错"}.get(req["status"], "疑惑")
            lines.append(f"{icon} {rid} → {req['target']} [{req['status']}]")
        return "\n".join(lines)

    # ==================== Plan Approval Protocol ====================
    def submit_plan(self, teammate_name: str, plan: str) -> str:
        """
        队友向领导提交计划审批请求。
        流程：
        1. 生成 request_id
        2. 记录到追踪器（状态 pending）
        3. 通过消息总线发送 plan_request 消息
        Args:
            teammate_name: 提交计划的队友名称
            plan: 计划内容描述
        Returns:
            提交成功的提示，包含 request_id
        """
        req_id = self._new_req_id()
        with self._lock:
            self.plan_requests[req_id] = {
                "from": teammate_name,
                "plan": plan,
                "status": "pending",
            }
        from tools.team import BUS
        BUS.send(
            teammate_name,
            "lead",
            f"计划审批请求: {plan[:200]}",
            msg_type="plan_request",
            extra={"request_id": req_id},
        )
        return f" 计划请求 {req_id} 已提交（状态: pending）"

    # 处理
    def review_plan(self, req_id: str, approve: bool, feedback: str = "") -> str:
        """
        领导审批队友提交的计划。
        更新追踪器状态，并发送审批结果给队友。
        Args:
            req_id: 计划请求 ID
            approve: True=批准，False=拒绝
            feedback: 审批反馈（可选）
        Returns:
            审批结果提示
        """
        req = self.plan_requests.get(req_id)
        if not req:
            return f"计划请求 {req_id} 不存在"
        # 更新状态
        status = "approved" if approve else "rejected"
        result = self._update_status(self.plan_requests, req_id, status)

        from tools.team import BUS
        BUS.send(
            "lead",
            req["from"],
            f"计划 {req_id} {'已批准' if approve else '已拒绝'}。{feedback}",
            msg_type="plan_response",
            extra={"request_id": req_id, "approve": approve, "feedback": feedback},
        )
        return result

    # 列出
    def list_plan_requests(self) -> str:
        """列出所有计划审批请求状态。"""
        if not self.plan_requests:
            return "暂无计划审批请求"
        lines = ["\n📋 计划审批:"]
        for rid, req in self.plan_requests.items():
            icon = {"pending": "⏳", "approved": "✅", "rejected": "❌"}.get(req["status"], "❓")
            lines.append(f"{icon} {rid} ← {req['from']} [{req['status']}]\n   计划: {req['plan'][:80]}")
        return "\n".join(lines)


# 全局单例：进程内所有协议统一管理
PROTOCOLS = ProtocolManager()
