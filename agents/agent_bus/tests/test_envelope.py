"""
消息信封测试。
"""

import json

from agent_bus.envelope import MessageEnvelope, Priority


def test_create_envelope():
    env = MessageEnvelope.create(
        source="monitor",
        channel="monitor_alert",
        payload={"strategy_id": "rb_test", "level": "CRITICAL"},
        priority=Priority.P0,
    )

    assert env.source == "monitor"
    assert env.channel == "monitor_alert"
    assert env.payload["strategy_id"] == "rb_test"
    assert env.priority == Priority.P0
    assert env.correlation_id is None
    assert env.msg_id
    assert env.timestamp


def test_serialize_roundtrip():
    env = MessageEnvelope.create(
        source="supervisor",
        channel="supervisor_task",
        payload={"type": "research", "description": "test"},
        correlation_id="corr-123",
        priority=Priority.P1,
    )

    raw = env.to_json()
    data = json.loads(raw)
    assert data["source"] == "supervisor"
    assert data["correlation_id"] == "corr-123"

    restored = MessageEnvelope.from_json(raw)
    assert restored.msg_id == env.msg_id
    assert restored.channel == env.channel
    assert restored.payload == env.payload
    assert restored.priority == env.priority


def test_to_dict():
    env = MessageEnvelope.create(
        source="research",
        channel="research_result",
        payload={"ok": True},
    )
    data = env.to_dict()
    assert data["source"] == "research"
    assert data["payload"]["ok"] is True
    assert "msg_id" in data
