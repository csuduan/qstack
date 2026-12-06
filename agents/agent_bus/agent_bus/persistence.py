"""
Agent Bus 消息持久化层。

使用 SQLAlchemy 实现，默认 SQLite，生产环境通过 QSTACK_AGENT_DB_URL 切换为 PostgreSQL。
关键消息（任务下发、参数更新、告警等）写入 agent_messages 表；
重试耗尽的消息写入 dead_letter 表。
"""

from __future__ import annotations

import os
from datetime import UTC, datetime

from sqlalchemy import Column, DateTime, Index, Integer, String, Text, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from .envelope import MessageEnvelope

Base = declarative_base()


class AgentMessage(Base):
    """持久化的 Agent Bus 消息。"""

    __tablename__ = "agent_messages"

    msg_id = Column(String(36), primary_key=True)
    timestamp = Column(DateTime, nullable=False)
    source = Column(String(64), nullable=False)
    channel = Column(String(64), nullable=False)
    payload = Column(Text, nullable=False)
    correlation_id = Column(String(36), nullable=True)
    priority = Column(Integer, default=5)
    persisted_at = Column(DateTime, default=lambda: datetime.now(UTC))

    __table_args__ = (
        Index("idx_agent_messages_channel", "channel"),
        Index("idx_agent_messages_source", "source"),
        Index("idx_agent_messages_timestamp", "timestamp"),
    )


class DeadLetter(Base):
    """死信队列：重试耗尽或处理失败的消息。"""

    __tablename__ = "dead_letter"

    msg_id = Column(String(36), primary_key=True)
    original_channel = Column(String(64), nullable=False)
    payload = Column(Text, nullable=False)
    error_reason = Column(Text, nullable=False)
    retry_count = Column(Integer, default=0)
    failed_at = Column(DateTime, default=lambda: datetime.now(UTC))


class MessageStore:
    """消息存储，支持持久化、查询与死信写入。"""

    def __init__(self, db_url: str | None = None):
        self.db_url = db_url or os.getenv(
            "QSTACK_AGENT_DB_URL",
            "sqlite:///opt/dev/qstack/artifacts/agent_messages.db",
        )
        self.engine = create_engine(self.db_url, future=True)
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)

    def persist(self, envelope: MessageEnvelope) -> None:
        """持久化一条消息。"""
        with self.Session() as session:
            record = AgentMessage(
                msg_id=envelope.msg_id,
                timestamp=datetime.fromisoformat(envelope.timestamp),
                source=envelope.source,
                channel=envelope.channel,
                payload=envelope.to_json(),
                correlation_id=envelope.correlation_id,
                priority=envelope.priority,
            )
            session.merge(record)
            session.commit()

    def query(
        self,
        channel: str | None = None,
        source: str | None = None,
        since: datetime | None = None,
        limit: int = 100,
    ) -> list[AgentMessage]:
        """查询持久化消息。"""
        with self.Session() as session:
            query = session.query(AgentMessage)
            if channel:
                query = query.filter(AgentMessage.channel == channel)
            if source:
                query = query.filter(AgentMessage.source == source)
            if since:
                query = query.filter(AgentMessage.timestamp >= since)
            return query.order_by(AgentMessage.timestamp.desc()).limit(limit).all()

    def dead_letter(self, envelope: MessageEnvelope, reason: str, retry_count: int) -> None:
        """将失败消息写入死信队列。"""
        with self.Session() as session:
            record = DeadLetter(
                msg_id=envelope.msg_id,
                original_channel=envelope.channel,
                payload=envelope.to_json(),
                error_reason=reason,
                retry_count=retry_count,
            )
            session.merge(record)
            session.commit()

    def close(self) -> None:
        """释放数据库连接。"""
        self.engine.dispose()
