"""
Tests for agent_monitor.collector
"""

from agents.agent_monitor.collector import QTraderCollector


def test_mock_collector():
    collector = QTraderCollector(use_mock=True)
    snapshot = collector.collect()

    assert snapshot.account is not None
    assert snapshot.account.account_id == "default"
    assert snapshot.account.total_assets > 0
    assert len(snapshot.positions) >= 1
    assert snapshot.execution.total_orders >= 0
    assert len(snapshot.strategies) >= 1


def test_risk_metrics_in_mock_snapshot():
    collector = QTraderCollector(use_mock=True)
    snapshot = collector.collect()

    assert snapshot.risk.margin_usage_rate >= 0
    assert snapshot.risk.max_drawdown >= 0
    assert snapshot.system.qtrader_healthy is True
    assert snapshot.system.gateway_connected is True
