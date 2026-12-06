"""
重试与幂等测试。
"""

from agent_bus.envelope import MessageEnvelope
from agent_bus.retry import RetryableSender, RetryPolicy


def test_success_on_first_attempt():
    sender = RetryableSender()
    env = MessageEnvelope.create(
        source="supervisor",
        channel="supervisor_task",
        payload={"task": "research"},
    )
    calls = []

    def send():
        calls.append(1)

    assert sender.send(send, env) is True
    assert len(calls) == 1


def test_retry_then_success():
    policy = RetryPolicy(max_retries=2, base_delay=0.01)
    sender = RetryableSender(policy=policy)
    env = MessageEnvelope.create(
        source="supervisor",
        channel="supervisor_task",
        payload={"task": "deploy"},
    )
    attempts = []

    def send():
        attempts.append(1)
        if len(attempts) < 2:
            raise RuntimeError("temporary failure")

    assert sender.send(send, env) is True
    assert len(attempts) == 2


def test_idempotency():
    sender = RetryableSender()
    env = MessageEnvelope.create(
        source="monitor",
        channel="monitor_alert",
        payload={"alert": "test"},
    )
    calls = []

    def send():
        calls.append(1)

    assert sender.send(send, env) is True
    assert sender.send(send, env) is True
    assert len(calls) == 1


def test_exhausted_returns_false():
    policy = RetryPolicy(max_retries=1, base_delay=0.01)
    sender = RetryableSender(policy=policy)
    env = MessageEnvelope.create(
        source="monitor",
        channel="monitor_alert",
        payload={"alert": "fail"},
    )

    def send():
        raise RuntimeError("always fails")

    assert sender.send(send, env) is False
