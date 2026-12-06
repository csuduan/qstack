"""
团队管理器
基于 learn-claude-code s09/s10/s11 设计

管理队友生命周期、状态、自动任务认领
"""

import json
import threading
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

from .message_bus import Message, MessageBus


@dataclass
class Teammate:
    """队友信息"""

    name: str
    role: str
    status: str = "idle"  # idle | working | shutdown
    current_task: str | None = None
    last_heartbeat: float = 0
    stats: dict = None

    def __post_init__(self):
        if self.stats is None:
            self.stats = {}
        if self.last_heartbeat == 0:
            self.last_heartbeat = time.time()


class TeamManager:
    """
    团队管理器
    维护队友注册表、状态、计划审批、关闭协议
    """

    HEARTBEAT_TIMEOUT = 30  # 心跳超时秒数

    def __init__(self, team_dir: Path, bus: MessageBus):
        self.team_dir = team_dir
        self.team_dir.mkdir(parents=True, exist_ok=True)
        self.bus = bus
        self.config_path = team_dir / "team_config.json"
        self.members: dict[str, Teammate] = {}
        self._shutdown_requests: dict[str, dict] = {}
        self._plan_requests: dict[str, dict] = {}
        self._lock = threading.Lock()
        self._load_config()

    def _load_config(self):
        """加载团队配置"""
        if self.config_path.exists():
            data = json.loads(self.config_path.read_text())
            for m in data.get("members", []):
                self.members[m["name"]] = Teammate(**m)

    def _save_config(self):
        """保存团队配置"""
        data = {
            "team_name": self.get_team_name(),
            "members": [asdict(m) for m in self.members.values()],
            "updated_at": time.time(),
        }
        self.config_path.write_text(json.dumps(data, indent=2))

    def get_team_name(self) -> str:
        return "quant_team"

    def register(self, name: str, role: str) -> Teammate:
        """注册新队友"""
        with self._lock:
            if name in self.members:
                self.members[name].role = role
                self.members[name].status = "idle"
            else:
                self.members[name] = Teammate(name=name, role=role)
            self._save_config()
            return self.members[name]

    def update_status(self, name: str, status: str, task: str = None):
        """更新队友状态"""
        with self._lock:
            if name in self.members:
                self.members[name].status = status
                self.members[name].current_task = task
                self.members[name].last_heartbeat = time.time()
                self._save_config()

    def heartbeat(self, name: str):
        """心跳更新"""
        self.update_status(name, self.members.get(name, Teammate(name, "")).status)

    def get_members(self, status: str = None) -> list[Teammate]:
        """获取队友列表"""
        members = list(self.members.values())
        if status:
            members = [m for m in members if m.status == status]
        return members

    def get_idle_members(self) -> list[Teammate]:
        """获取空闲队友"""
        return self.get_members("idle")

    def check_health(self) -> list[dict]:
        """健康检查：返回超时的队友"""
        now = time.time()
        unhealthy = []
        for m in self.members.values():
            if now - m.last_heartbeat > self.HEARTBEAT_TIMEOUT and m.status != "shutdown":
                unhealthy.append(
                    {
                        "name": m.name,
                        "status": m.status,
                        "last_heartbeat": m.last_heartbeat,
                        "seconds_since": now - m.last_heartbeat,
                    }
                )
        return unhealthy

    def request_shutdown(self, target: str, requester: str = "supervisor") -> str:
        """请求关闭队友"""
        req_id = str(uuid.uuid4())[:8]
        self._shutdown_requests[req_id] = {
            "target": target,
            "requester": requester,
            "status": "pending",
        }
        msg = Message.create(
            sender=requester,
            recipient=target,
            content="Shutdown requested.",
            msg_type="shutdown_request",
            metadata={"request_id": req_id},
        )
        self.bus.send(msg)
        return req_id

    def confirm_shutdown(self, req_id: str):
        """确认关闭"""
        if req_id in self._shutdown_requests:
            target = self._shutdown_requests[req_id]["target"]
            self.update_status(target, "shutdown")
            self._shutdown_requests[req_id]["status"] = "confirmed"

    def propose_plan(self, from_agent: str, plan_content: str) -> str:
        """
        提交计划审批请求
        返回 request_id，等待审批
        """
        req_id = str(uuid.uuid4())[:8]
        self._plan_requests[req_id] = {
            "from": from_agent,
            "content": plan_content,
            "status": "pending",
        }
        return req_id

    def review_plan(self, req_id: str, approve: bool, feedback: str = "") -> bool:
        """审批计划"""
        if req_id not in self._plan_requests:
            return False
        self._plan_requests[req_id]["status"] = "approved" if approve else "rejected"
        self._plan_requests[req_id]["feedback"] = feedback

        # 发送审批结果
        req = self._plan_requests[req_id]
        msg = Message.create(
            sender="supervisor",
            recipient=req["from"],
            content=feedback,
            msg_type="plan_approval",
            metadata={
                "request_id": req_id,
                "approve": approve,
            },
        )
        self.bus.send(msg)
        return True

    def render_team(self) -> str:
        """渲染团队状态"""
        if not self.members:
            return "No teammates registered."

        lines = [f"Team: {self.get_team_name()}"]
        for m in self.members.values():
            task = f" [{m.current_task}]" if m.current_task else ""
            lines.append(f"  {m.name} ({m.role}): {m.status}{task}")
        return "\n".join(lines)

    def render_stats(self) -> str:
        """渲染团队统计"""
        total = len(self.members)
        idle = len(self.get_members("idle"))
        working = len(self.get_members("working"))
        return f"Team: {total} members | idle: {idle} | working: {working}"
