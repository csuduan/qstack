"""
qstack Agent Bus — 基于 ZeroMQ 的无中间件 Agent 间消息总线。

提供统一的消息信封、频道常量、ZeroMQ 传输封装与持久化能力。
"""

from .bus import ZeroMQBus
from .channels import (
    ALL_CHANNELS,
    DEPLOY_STATUS,
    MONITOR_ALERT,
    MONITOR_FEEDBACK,
    PERSISTED_CHANNELS,
    QTRADER_CONFIG_ACK,
    QTRADER_CONFIG_UPDATE,
    QTRADER_EXCEPTIONS,
    QTRADER_HEARTBEAT,
    QTRADER_ORDERS,
    QTRADER_POSITIONS,
    QTRADER_RISK,
    QTRADER_TRADES,
    RESEARCH_RESULT,
    SUPERVISOR_TASK,
)
from .envelope import MessageEnvelope, Priority
from .persistence import MessageStore
from .retry import RetryableSender, RetryPolicy

__all__ = [
    "ZeroMQBus",
    "MessageEnvelope",
    "Priority",
    "MessageStore",
    "RetryPolicy",
    "RetryableSender",
    "QTRADER_POSITIONS",
    "QTRADER_ORDERS",
    "QTRADER_TRADES",
    "QTRADER_RISK",
    "QTRADER_HEARTBEAT",
    "QTRADER_EXCEPTIONS",
    "QTRADER_CONFIG_UPDATE",
    "QTRADER_CONFIG_ACK",
    "MONITOR_FEEDBACK",
    "MONITOR_ALERT",
    "SUPERVISOR_TASK",
    "RESEARCH_RESULT",
    "DEPLOY_STATUS",
    "ALL_CHANNELS",
    "PERSISTED_CHANNELS",
]
