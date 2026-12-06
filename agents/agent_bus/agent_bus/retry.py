"""
Agent Bus 消息发送重试与幂等处理。
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

from .envelope import MessageEnvelope
from .persistence import MessageStore

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RetryPolicy:
    """重试策略。"""

    max_retries: int = 3
    base_delay: float = 0.5
    max_delay: float = 30.0
    backoff_multiplier: float = 2.0


class RetryableSender:
    """
    带重试与幂等保证的发送器。

    同一 msg_id 在当前进程内只执行一次实际发送；
    重试耗尽后写入死信队列（若配置了 MessageStore）。
    """

    def __init__(
        self,
        policy: RetryPolicy | None = None,
        store: MessageStore | None = None,
    ):
        self.policy = policy or RetryPolicy()
        self.store = store
        self._delivered_ids: set[str] = set()

    def send(self, send_fn: Callable[[], None], envelope: MessageEnvelope) -> bool:
        """
        执行发送，失败时按策略重试。

        Args:
            send_fn: 实际发送函数，无参数无返回值。
            envelope: 要发送的消息信封。

        Returns:
            True 表示发送成功（或已幂等去重），False 表示重试耗尽。
        """
        if envelope.msg_id in self._delivered_ids:
            return True

        last_error: Exception | None = None
        for attempt in range(self.policy.max_retries + 1):
            try:
                send_fn()
                self._delivered_ids.add(envelope.msg_id)
                return True
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                if attempt >= self.policy.max_retries:
                    break
                delay = min(
                    self.policy.base_delay * (self.policy.backoff_multiplier**attempt),
                    self.policy.max_delay,
                )
                logger.warning(
                    "Send failed for msg %s (attempt %d/%d), retry in %.2fs: %s",
                    envelope.msg_id,
                    attempt + 1,
                    self.policy.max_retries + 1,
                    delay,
                    exc,
                )
                time.sleep(delay)

        reason = str(last_error) if last_error else "unknown"
        logger.error("Send exhausted for msg %s: %s", envelope.msg_id, reason)
        if self.store:
            self.store.dead_letter(envelope, reason, self.policy.max_retries)
        return False

    def reset(self) -> None:
        """清空幂等缓存（主要用于测试）。"""
        self._delivered_ids.clear()
