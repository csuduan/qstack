"""
Tests for agent_monitor.feedback_engine
"""

from datetime import datetime

from agents.agent_monitor.feedback_engine import FeedbackTriggerEngine, FeedbackContext
from agents.agent_monitor.collector import QTraderCollector


def test_drawdown_rule():
    engine = FeedbackTriggerEngine()
    collector = QTraderCollector(use_mock=True)
    snapshot = collector.collect()
    snapshot.risk.max_drawdown = 0.20  # 超过 15%

    ctx = FeedbackContext(snapshot=snapshot, history=[])
    events = engine.evaluate(ctx)

    assert any(e.rule_id == "FR-039" for e in events)


def test_fill_rate_rule():
    engine = FeedbackTriggerEngine()
    collector = QTraderCollector(use_mock=True)

    history = []
    for _ in range(3):
        snap = collector.collect()
        snap.execution.fill_rate = 0.5
        history.append(snap)

    ctx = FeedbackContext(snapshot=history[-1], history=history)
    events = engine.evaluate(ctx)

    assert any(e.rule_id == "FR-042" for e in events)


def test_cooldown():
    engine = FeedbackTriggerEngine()
    collector = QTraderCollector(use_mock=True)

    history = []
    for _ in range(3):
        snap = collector.collect()
        snap.execution.fill_rate = 0.5
        history.append(snap)

    ctx = FeedbackContext(snapshot=history[-1], history=history)
    events1 = engine.evaluate(ctx)
    assert any(e.rule_id == "FR-042" for e in events1)

    events2 = engine.evaluate(ctx)
    assert not any(e.rule_id == "FR-042" for e in events2)  # 冷却期内不再触发


def test_no_trigger_in_healthy_state():
    engine = FeedbackTriggerEngine()
    collector = QTraderCollector(use_mock=True)
    snapshot = collector.collect()

    ctx = FeedbackContext(snapshot=snapshot, history=[])
    events = engine.evaluate(ctx)

    assert len(events) == 0


def test_market_regime_detection():
    engine = FeedbackTriggerEngine()
    prices_trend = [100 + i for i in range(30)]
    regime = engine.detect_market_regime(prices_trend)
    assert regime in ("trend", "mean_reversion")
