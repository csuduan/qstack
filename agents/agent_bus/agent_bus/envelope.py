"""
Agent Bus 消息信封。

统一消息格式，支持 JSON 序列化与幂等去重。
"""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any


@dataclass(frozen=True)
class Priority:
    """消息优先级常量。"""

    P0 = 0  # 紧急（最大回撤、人工 halt）
    P1 = 1  # 高（监控反馈、部署异常）
    P2 = 2  # 中（常规研究任务）
    P3 = 3  # 低（日志、心跳）
    DEFAULT = 5


@dataclass(frozen=True)
class MessageEnvelope:
    """
    Agent Bus 标准消息信封。

    Attributes:
        msg_id: 全局唯一消息 ID，用于幂等去重。
        timestamp: ISO 8601 格式 UTC 时间戳。
        source: 消息来源 Agent 名称。
        channel: 消息频道。
        payload: 业务负载（JSON 可序列化字典）。
        correlation_id: 可选的关联 ID，用于请求-响应追踪。
        priority: 优先级，数值越小优先级越高。
    """

    msg_id: str
    timestamp: str
    source: str
    channel: str
    payload: dict[str, Any]
    correlation_id: str | None = None
    priority: int = Priority.DEFAULT

    def to_json(self) -> str:
        """序列化为 JSON 字符串。"""
        return json.dumps(asdict(self), ensure_ascii=False, sort_keys=True)

    @classmethod
    def from_json(cls, raw: str) -> MessageEnvelope:
        """从 JSON 字符串反序列化。"""
        data = json.loads(raw)
        return cls(**data)

    @classmethod
    def create(
        cls,
        source: str,
        channel: str,
        payload: dict[str, Any],
        correlation_id: str | None = None,
        priority: int = Priority.DEFAULT,
    ) -> MessageEnvelope:
        """工厂方法：创建一条新消息。"""
        return cls(
            msg_id=str(uuid.uuid4()),
            timestamp=datetime.now(UTC).isoformat(),
            source=source,
            channel=channel,
            payload=payload,
            correlation_id=correlation_id,
            priority=priority,
        )

    def to_dict(self) -> dict[str, Any]:
        """转为普通字典。"""
        return asdict(self)
