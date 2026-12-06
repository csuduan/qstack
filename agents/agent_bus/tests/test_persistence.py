"""
消息持久化测试。
"""

import tempfile
from datetime import UTC, datetime, timedelta

from agent_bus.envelope import MessageEnvelope
from agent_bus.persistence import MessageStore


def test_persist_and_query():
    with tempfile.TemporaryDirectory() as tmpdir:
        store = MessageStore(db_url=f"sqlite:///{tmpdir}/test.db")

        env = MessageEnvelope.create(
            source="monitor",
            channel="monitor_alert",
            payload={"strategy_id": "rb_test"},
            priority=1,
        )
        store.persist(env)

        rows = store.query(channel="monitor_alert")
        assert len(rows) == 1
        assert rows[0].msg_id == env.msg_id
        assert rows[0].source == "monitor"
        assert rows[0].channel == "monitor_alert"


def test_query_by_source_and_since():
    with tempfile.TemporaryDirectory() as tmpdir:
        store = MessageStore(db_url=f"sqlite:///{tmpdir}/test.db")

        env1 = MessageEnvelope.create(
            source="monitor",
            channel="monitor_alert",
            payload={"strategy_id": "rb1"},
        )
        store.persist(env1)

        rows = store.query(source="monitor", limit=10)
        assert len(rows) == 1

        future = datetime.now(UTC) + timedelta(hours=1)
        rows = store.query(since=future)
        assert len(rows) == 0


def test_dead_letter():
    with tempfile.TemporaryDirectory() as tmpdir:
        store = MessageStore(db_url=f"sqlite:///{tmpdir}/test.db")

        env = MessageEnvelope.create(
            source="deploy",
            channel="deploy_status",
            payload={"status": "failed"},
        )
        store.dead_letter(env, reason="connection refused", retry_count=3)

        # dead_letter 表查询通过底层 session 直接验证
        with store.Session() as session:
            from agent_bus.persistence import DeadLetter

            rows = session.query(DeadLetter).all()
            assert len(rows) == 1
            assert rows[0].msg_id == env.msg_id
            assert rows[0].retry_count == 3
            assert "connection refused" in rows[0].error_reason
