"""
消息总线系统
基于 learn-claude-code s09_agent_teams / s10_team_protocols 设计

支持 Agent 间的消息传递、广播、计划审批、关闭协议
"""

import json
import time
import uuid
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import Dict, List, Optional, Set
from queue import Queue


VALID_MSG_TYPES = {
    "message",          # 普通消息
    "broadcast",        # 广播
    "task_request",     # 任务请求
    "task_response",    # 任务响应
    "shutdown_request", # 关闭请求
    "shutdown_response",# 关闭确认
    "plan_proposal",    # 计划提案（需要审批）
    "plan_approval",    # 计划审批结果
}


@dataclass
class Message:
    """消息对象"""
    msg_id: str
    msg_type: str
    sender: str
    recipient: str
    content: str
    timestamp: float
    metadata: dict

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def create(
        cls,
        sender: str,
        recipient: str,
        content: str,
        msg_type: str = "message",
        metadata: dict = None,
    ) -> "Message":
        return cls(
            msg_id=str(uuid.uuid4())[:8],
            msg_type=msg_type,
            sender=sender,
            recipient=recipient,
            content=content,
            timestamp=time.time(),
            metadata=metadata or {},
        )


class MessageBus:
    """
    消息总线
    基于文件系统的消息队列（每个 agent 一个 inbox 文件）
    轻量、无外部依赖，适合本地多 agent 协作
    """

    def __init__(self, inbox_dir: Path):
        self.inbox_dir = inbox_dir
        self.inbox_dir.mkdir(parents=True, exist_ok=True)
        self._local_queues: Dict[str, Queue] = {}  # 内存中的本地队列

    def _inbox_path(self, name: str) -> Path:
        return self.inbox_dir / f"{name}.jsonl"

    def send(self, msg: Message) -> None:
        """发送消息到指定收件箱"""
        path = self._inbox_path(msg.recipient)
        with open(path, "a") as f:
            f.write(json.dumps(msg.to_dict()) + "\n")

        # 如果 recipient 在本地队列中，也推入内存队列
        if msg.recipient in self._local_queues:
            self._local_queues[msg.recipient].put(msg)

    def broadcast(self, sender: str, content: str, recipients: List[str], msg_type: str = "broadcast") -> int:
        """向多个 recipient 广播消息"""
        count = 0
        for name in recipients:
            if name != sender:
                msg = Message.create(sender, name, content, msg_type)
                self.send(msg)
                count += 1
        return count

    def read_inbox(self, name: str, clear: bool = True) -> List[Message]:
        """
        读取并清空收件箱

        Args:
            name: agent 名称
            clear: 是否清空文件

        Returns:
            消息列表
        """
        path = self._inbox_path(name)
        if not path.exists():
            return []

        text = path.read_text().strip()
        if not text:
            return []

        messages = []
        for line in text.splitlines():
            if line:
                try:
                    data = json.loads(line)
                    messages.append(Message(**data))
                except:
                    pass

        if clear:
            path.write_text("")

        return messages

    def peek_inbox(self, name: str) -> List[Message]:
        """查看收件箱但不清空"""
        return self.read_inbox(name, clear=False)

    def register_local_queue(self, name: str) -> Queue:
        """注册本地内存队列（用于线程内通信）"""
        queue = Queue()
        self._local_queues[name] = queue
        return queue

    def get_local_queue(self, name: str) -> Optional[Queue]:
        """获取本地队列"""
        return self._local_queues.get(name)
