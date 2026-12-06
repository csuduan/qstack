"""
ZeroMQ Bus 传输测试。

使用 TCP 传输 + 临时端口，避免 IPC 路径残留问题。
所有测试在 tearDown 中显式关闭 bus。
"""

import time
from contextlib import suppress

from agent_bus.bus import ZeroMQBus
from agent_bus.envelope import MessageEnvelope, Priority


class TestZeroMQBus:
    def setup_method(self):
        self.buses = []
        self._port_map: dict[str, int] = {}

    def teardown_method(self):
        for bus in self.buses:
            with suppress(Exception):
                bus.stop()

    def _create_bus(self, name: str, base_port: int) -> ZeroMQBus:
        self._port_map[name] = base_port
        bus = ZeroMQBus(
            agent_name=name,
            transport="tcp",
            host="127.0.0.1",
            base_port=base_port,
            agent_port_map=self._port_map,
        )
        self.buses.append(bus)
        return bus

    def test_bind_returns_addresses(self):
        bus = self._create_bus("alpha", 31000)
        addrs = bus.bind()

        assert "pub" in addrs
        assert "pull" in addrs
        assert "rep" in addrs
        assert "31001" in addrs["pub"]
        assert "31002" in addrs["pull"]
        assert "31003" in addrs["rep"]

    def test_pub_sub_between_two_buses(self):
        pub_bus = self._create_bus("publisher", 31100)
        sub_bus = self._create_bus("subscriber", 31200)

        pub_bus.bind()
        sub_bus.bind()

        received = []

        def handler(envelope):
            received.append(envelope)

        sub_bus.subscribe("test_event", "publisher", handler)
        sub_bus.start()

        # ZeroMQ PUB/SUB 存在 slow-joiner 问题，等待连接建立
        time.sleep(0.5)

        env = MessageEnvelope.create(
            source="publisher",
            channel="test_event",
            payload={"hello": "world"},
            priority=Priority.P1,
        )
        # 多发几次以提高测试稳定性
        for _ in range(5):
            pub_bus.publish("test_event", env)
            time.sleep(0.05)

        # 等待接收
        for _ in range(100):
            if received:
                break
            time.sleep(0.01)

        assert len(received) >= 1
        assert received[0].msg_id == env.msg_id
        assert received[0].payload == {"hello": "world"}

    def test_push_pull_task_dispatch(self):
        supervisor = self._create_bus("supervisor", 31300)
        worker = self._create_bus("worker", 31400)

        supervisor.bind()
        worker.bind()

        received = []

        def handler(envelope):
            received.append(envelope)

        worker.subscribe("supervisor_task", "supervisor", handler)
        worker.start()

        time.sleep(0.3)

        env = MessageEnvelope.create(
            source="supervisor",
            channel="supervisor_task",
            payload={"type": "research"},
        )
        # 连接建立需要一点时间，多发一次提高稳定性
        for _ in range(3):
            supervisor.dispatch_task("worker", env)
            time.sleep(0.05)

        for _ in range(100):
            if received:
                break
            time.sleep(0.01)

        assert len(received) >= 1
        assert received[0].channel == "supervisor_task"
        assert received[0].payload["type"] == "research"

    def test_req_rep_sync_request(self):
        server = self._create_bus("server", 31500)
        client = self._create_bus("client", 31600)

        server.bind()
        client.bind()

        def handler(envelope):
            return MessageEnvelope.create(
                source="server",
                channel=envelope.channel,
                correlation_id=envelope.msg_id,
                payload={"echo": envelope.payload},
            )

        server.subscribe("status", "client", handler)
        server.start()

        time.sleep(0.3)

        request = MessageEnvelope.create(
            source="client",
            channel="status",
            payload={"query": "health"},
        )
        response = client.request_sync("server", request, timeout_ms=3000)

        assert response is not None
        assert response.source == "server"
        assert response.correlation_id == request.msg_id
        assert response.payload["echo"]["query"] == "health"

    def test_health(self):
        bus = self._create_bus("solo", 31700)
        bus.bind()
        health = bus.health()

        assert health["agent_name"] == "solo"
        assert health["transport"] == "tcp"
        assert "pub" in health["bound"]
