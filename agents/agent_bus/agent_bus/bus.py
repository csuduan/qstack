"""
Agent Bus ZeroMQ 传输层实现。

支持三种 ZeroMQ 模式：
- PUB/SUB：广播通知（告警、状态变更、实时数据）
- PUSH/PULL：任务派发（supervisor → worker）
- REQ/REP：同步请求（状态查询、仲裁、配置确认）

传输方式：
- ipc:///tmp/qstack.{pub|pull|rep}.<agent_name> — 本机低延迟
- tcp://<host>:<port> — 跨主机

注意：ZeroMQ 是无代理（brokerless）的，每个 Agent 绑定自己的套接字，
对端通过地址直接连接。
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Any

import zmq

from .channels import PERSISTED_CHANNELS
from .envelope import MessageEnvelope
from .persistence import MessageStore
from .retry import RetryableSender, RetryPolicy

logger = logging.getLogger(__name__)

# 消息接收线程轮询间隔（毫秒）
_POLL_TIMEOUT_MS = 100

# 默认 Agent TCP 基础端口映射（PUB/PULL/REP 分别使用 base_port+1/2/3）
DEFAULT_AGENT_PORTS: dict[str, int] = {
    "supervisor": 30000,
    "monitor": 30100,
    "research": 30200,
    "deploy": 30300,
    "backtest_engine": 30400,
}


class ZeroMQBus:
    """
    ZeroMQ 实现的 Agent Bus。

    每个 Agent 实例化一个 ZeroMQBus，绑定本 Agent 的 PUB/PULL/REP 套接字，
    并连接到需要订阅/派发/请求的对端 Agent。
    """

    def __init__(
        self,
        agent_name: str,
        transport: str = "ipc",
        host: str = "127.0.0.1",
        base_port: int = 30000,
        agent_port_map: dict[str, int] | None = None,
        store: MessageStore | None = None,
    ):
        """
        Args:
            agent_name: 本 Agent 名称，如 "supervisor" / "monitor" / "research" / "deploy"。
            transport: "ipc" 或 "tcp"。
            host: TCP 模式下的绑定地址。
            base_port: 本 Agent 在 TCP 模式下的基础端口；PUB/PULL/REP 分别使用 base_port+1/2/3。
            agent_port_map: TCP 模式下其他 Agent 的 base_port 映射；None 时使用 DEFAULT_AGENT_PORTS。
            store: 可选的消息持久化存储；为 None 时则不持久化。
        """
        self.agent_name = agent_name
        self.transport = transport.lower()
        self.host = host
        self.base_port = base_port
        self.agent_port_map = agent_port_map if agent_port_map is not None else DEFAULT_AGENT_PORTS.copy()
        self.agent_port_map[self.agent_name] = base_port  # 注册自身端口
        self.store = store
        self._retry_sender = RetryableSender(policy=RetryPolicy(), store=store)

        self._ctx = zmq.Context()

        # 本 Agent 绑定的套接字
        self._pub: zmq.Socket | None = None
        self._pull: zmq.Socket | None = None
        self._rep: zmq.Socket | None = None

        # 连接到对端的套接字
        self._sub_sockets: dict[str, zmq.Socket] = {}  # publisher_name -> SUB socket
        self._push_sockets: dict[str, zmq.Socket] = {}  # target_agent -> PUSH socket
        self._req_sockets: dict[str, zmq.Socket] = {}  # target_agent -> REQ socket

        # 回调注册：{channel: [handler]}
        self._sub_handlers: dict[str, list[Callable[[MessageEnvelope], None]]] = {}

        self._running = False
        self._poll_thread: threading.Thread | None = None
        self._poller: zmq.Poller | None = None

        # 绑定地址（绑定后填充）
        self._bound_addresses: dict[str, str] = {}

    # ── 地址构造 ──────────────────────────────────────────────

    def _peer_base_port(self, agent_name: str) -> int:
        """获取对端 Agent 的 TCP 基础端口。"""
        return self.agent_port_map.get(agent_name, self.base_port)

    def _pub_addr(self, agent_name: str) -> str:
        if self.transport == "ipc":
            return f"ipc:///tmp/qstack.pub.{agent_name}"
        return f"tcp://{self.host}:{self._peer_base_port(agent_name) + 1}"

    def _pull_addr(self, agent_name: str) -> str:
        if self.transport == "ipc":
            return f"ipc:///tmp/qstack.pull.{agent_name}"
        return f"tcp://{self.host}:{self._peer_base_port(agent_name) + 2}"

    def _rep_addr(self, agent_name: str) -> str:
        if self.transport == "ipc":
            return f"ipc:///tmp/qstack.rep.{agent_name}"
        return f"tcp://{self.host}:{self._peer_base_port(agent_name) + 3}"

    # ── 绑定本 Agent 套接字 ─────────────────────────────────────

    def bind(self) -> dict[str, str]:
        """
        绑定本 Agent 的 PUB、PULL、REP 套接字。

        Returns:
            绑定地址字典，如 {"pub": "...", "pull": "...", "rep": "..."}
        """
        if self._pub is not None:
            return self._bound_addresses.copy()

        # PUB：广播本 Agent 发布的消息
        self._pub = self._ctx.socket(zmq.PUB)
        self._pub.setsockopt(zmq.LINGER, 100)
        pub_addr = self._pub_addr(self.agent_name)
        self._pub.bind(pub_addr)
        self._bound_addresses["pub"] = pub_addr

        # PULL：接收 supervisor 或其他 Agent 派发的任务
        self._pull = self._ctx.socket(zmq.PULL)
        self._pull.setsockopt(zmq.LINGER, 100)
        pull_addr = self._pull_addr(self.agent_name)
        self._pull.bind(pull_addr)
        self._bound_addresses["pull"] = pull_addr

        # REP：响应同步请求
        self._rep = self._ctx.socket(zmq.REP)
        self._rep.setsockopt(zmq.LINGER, 100)
        rep_addr = self._rep_addr(self.agent_name)
        self._rep.bind(rep_addr)
        self._bound_addresses["rep"] = rep_addr

        logger.info("[%s] Bound bus sockets: %s", self.agent_name, self._bound_addresses)
        return self._bound_addresses.copy()

    # ── 连接对端套接字 ─────────────────────────────────────────

    def subscribe(
        self,
        channel: str,
        publisher: str,
        handler: Callable[[MessageEnvelope], None],
    ) -> None:
        """
        订阅指定 publisher 的某个频道。

        Args:
            channel: 要订阅的频道名。
            publisher: 发布方 Agent 名称。
            handler: 收到消息时的回调函数。
        """
        if publisher not in self._sub_sockets:
            sub = self._ctx.socket(zmq.SUB)
            sub.setsockopt(zmq.LINGER, 100)
            # 每个 SUB 先订阅所有消息，再在应用层按 channel 过滤
            sub.setsockopt_string(zmq.SUBSCRIBE, "")
            sub.connect(self._pub_addr(publisher))
            self._sub_sockets[publisher] = sub
            logger.info("[%s] SUB connected to %s", self.agent_name, publisher)

        self._sub_handlers.setdefault(channel, []).append(handler)

    def connect_task_sink(self, target_agent: str) -> None:
        """
        连接 PUSH 套接字到 target_agent 的 PULL 套接字，用于派发任务。
        """
        if target_agent in self._push_sockets:
            return
        push = self._ctx.socket(zmq.PUSH)
        push.setsockopt(zmq.LINGER, 100)
        push.connect(self._pull_addr(target_agent))
        self._push_sockets[target_agent] = push
        logger.info("[%s] PUSH connected to %s", self.agent_name, target_agent)

    def connect_requester(self, target_agent: str) -> None:
        """
        连接 REQ 套接字到 target_agent 的 REP 套接字，用于同步请求。
        """
        if target_agent in self._req_sockets:
            return
        req = self._ctx.socket(zmq.REQ)
        req.setsockopt(zmq.LINGER, 100)
        req.connect(self._rep_addr(target_agent))
        self._req_sockets[target_agent] = req
        logger.info("[%s] REQ connected to %s", self.agent_name, target_agent)

    # ── 发送 / 发布 ────────────────────────────────────────────

    def publish(self, channel: str, envelope: MessageEnvelope) -> bool:
        """
        通过 PUB 套接字发布广播消息。

        发布前会：
        1. 若频道在 PERSISTED_CHANNELS 中，先持久化到数据库；
        2. 通过重试发送器保证幂等。
        """
        if self._pub is None:
            raise RuntimeError("Bus sockets not bound. Call bind() first.")

        if channel != envelope.channel:
            raise ValueError(f"Publish channel '{channel}' does not match envelope channel '{envelope.channel}'")

        if self.store and channel in PERSISTED_CHANNELS:
            try:
                self.store.persist(envelope)
            except Exception:  # noqa: BLE001
                logger.exception("Failed to persist message %s", envelope.msg_id)

        def _send() -> None:
            # 通过 channel 前缀 + JSON 负载发送，便于过滤
            self._pub.send_string(f"{channel}::{envelope.to_json()}")

        return self._retry_sender.send(_send, envelope)

    def dispatch_task(self, target_agent: str, envelope: MessageEnvelope) -> bool:
        """向 target_agent 派发任务（PUSH/PULL）。"""
        if target_agent not in self._push_sockets:
            self.connect_task_sink(target_agent)

        push = self._push_sockets[target_agent]

        if self.store and envelope.channel in PERSISTED_CHANNELS:
            try:
                self.store.persist(envelope)
            except Exception:  # noqa: BLE001
                logger.exception("Failed to persist task %s", envelope.msg_id)

        def _send() -> None:
            push.send_string(envelope.to_json())

        return self._retry_sender.send(_send, envelope)

    def request_sync(
        self,
        target_agent: str,
        envelope: MessageEnvelope,
        timeout_ms: int = 5000,
    ) -> MessageEnvelope | None:
        """
        向 target_agent 发送同步请求并等待响应（REQ/REP）。

        Returns:
            响应消息信封；超时或失败返回 None。
        """
        if target_agent not in self._req_sockets:
            self.connect_requester(target_agent)

        req = self._req_sockets[target_agent]
        req.setsockopt(zmq.RCVTIMEO, timeout_ms)
        req.setsockopt(zmq.SNDTIMEO, timeout_ms)

        try:
            req.send_string(envelope.to_json())
            raw = req.recv_string()
            return MessageEnvelope.from_json(raw)
        except zmq.Again:
            logger.warning("Request to %s timed out", target_agent)
            return None
        except Exception:  # noqa: BLE001
            logger.exception("Request to %s failed", target_agent)
            return None

    # ── 接收循环 ───────────────────────────────────────────────

    def start(self) -> None:
        """启动后台接收线程，处理 SUB/PULL/REP 消息。"""
        if self._running:
            return
        if self._pub is None:
            self.bind()

        self._poller = zmq.Poller()
        for sub in self._sub_sockets.values():
            self._poller.register(sub, zmq.POLLIN)
        if self._pull:
            self._poller.register(self._pull, zmq.POLLIN)
        if self._rep:
            self._poller.register(self._rep, zmq.POLLIN)

        self._running = True
        self._poll_thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._poll_thread.start()
        logger.info("[%s] Bus receive loop started", self.agent_name)

    def stop(self) -> None:
        """停止接收线程并关闭所有套接字。"""
        self._running = False
        if self._poll_thread and self._poll_thread.is_alive():
            self._poll_thread.join(timeout=2.0)

        for sock in (
            list(self._sub_sockets.values()) + list(self._push_sockets.values()) + list(self._req_sockets.values())
        ):
            sock.close()
        self._sub_sockets.clear()
        self._push_sockets.clear()
        self._req_sockets.clear()

        if self._pub:
            self._pub.close()
            self._pub = None
        if self._pull:
            self._pull.close()
            self._pull = None
        if self._rep:
            self._rep.close()
            self._rep = None

        if self._ctx:
            self._ctx.term()

        logger.info("[%s] Bus stopped", self.agent_name)

    def _poll_loop(self) -> None:
        """后台轮询线程。"""
        while self._running:
            if not self._poller:
                time.sleep(0.01)
                continue

            try:
                events = dict(self._poller.poll(_POLL_TIMEOUT_MS))
            except zmq.ZMQError:
                break

            for sock, flag in events.items():
                if flag != zmq.POLLIN:
                    continue
                try:
                    raw = sock.recv_string()
                except zmq.Again:
                    continue
                except Exception:  # noqa: BLE001
                    logger.exception("[%s] Error receiving message", self.agent_name)
                    continue

                if sock is self._rep:
                    self._handle_rep(raw)
                elif sock is self._pull:
                    self._handle_pull(raw)
                else:
                    self._handle_sub(raw)

    def _handle_sub(self, raw: str) -> None:
        """处理 SUB 收到的广播消息。"""
        if "::" not in raw:
            logger.warning("[%s] Invalid SUB message format", self.agent_name)
            return
        channel, json_body = raw.split("::", 1)
        try:
            envelope = MessageEnvelope.from_json(json_body)
        except Exception:  # noqa: BLE001
            logger.warning("[%s] Failed to parse SUB message", self.agent_name)
            return

        handlers = self._sub_handlers.get(channel, [])
        if not handlers:
            return

        for handler in handlers:
            try:
                handler(envelope)
            except Exception:  # noqa: BLE001
                logger.exception("[%s] SUB handler failed for channel %s", self.agent_name, channel)

    def _handle_pull(self, raw: str) -> None:
        """处理 PULL 收到的任务消息。"""
        try:
            envelope = MessageEnvelope.from_json(raw)
        except Exception:  # noqa: BLE001
            logger.warning("[%s] Failed to parse PULL message", self.agent_name)
            return

        handlers = self._sub_handlers.get(envelope.channel, [])
        for handler in handlers:
            try:
                handler(envelope)
            except Exception:  # noqa: BLE001
                logger.exception(
                    "[%s] PULL handler failed for channel %s",
                    self.agent_name,
                    envelope.channel,
                )

    def _handle_rep(self, raw: str) -> None:
        """处理 REP 收到的同步请求。"""
        try:
            envelope = MessageEnvelope.from_json(raw)
        except Exception:  # noqa: BLE001
            self._rep.send_string(
                MessageEnvelope.create(
                    source=self.agent_name,
                    channel="error",
                    payload={"error": "invalid envelope"},
                ).to_json()
            )
            return

        handlers = self._sub_handlers.get(envelope.channel, [])
        if not handlers:
            self._rep.send_string(
                MessageEnvelope.create(
                    source=self.agent_name,
                    channel=envelope.channel,
                    correlation_id=envelope.msg_id,
                    payload={"error": "no handler registered"},
                ).to_json()
            )
            return

        # 只使用第一个 handler 的返回值作为响应
        try:
            response = handlers[0](envelope)
        except Exception as exc:  # noqa: BLE001
            logger.exception("[%s] REP handler failed", self.agent_name)
            response = MessageEnvelope.create(
                source=self.agent_name,
                channel=envelope.channel,
                correlation_id=envelope.msg_id,
                payload={"error": str(exc)},
            )

        if not isinstance(response, MessageEnvelope):
            response = MessageEnvelope.create(
                source=self.agent_name,
                channel=envelope.channel,
                correlation_id=envelope.msg_id,
                payload={"result": response} if response is not None else {},
            )

        self._rep.send_string(response.to_json())

    # ── 健康检查 ───────────────────────────────────────────────

    def health(self) -> dict[str, Any]:
        """返回当前套接字与连接状态。"""
        return {
            "agent_name": self.agent_name,
            "transport": self.transport,
            "running": self._running,
            "bound": self._bound_addresses,
            "subscriptions": list(self._sub_sockets.keys()),
            "task_sinks": list(self._push_sockets.keys()),
            "requesters": list(self._req_sockets.keys()),
        }
