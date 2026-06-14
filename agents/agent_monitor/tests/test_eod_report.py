"""
Tests for agent_monitor.eod_report
"""

import tempfile
from pathlib import Path

from agents.agent_monitor.eod_report import EodReportGenerator
from agents.agent_monitor.collector import QTraderCollector
from agents.agent_monitor.feedback_engine import FeedbackTriggerEngine, FeedbackContext


def test_eod_report_generation():
    generator = EodReportGenerator(output_dir=Path(tempfile.mkdtemp()))
    collector = QTraderCollector(use_mock=True)
    snapshot = collector.collect()

    report = generator.generate(snapshot, history=[], events=[])

    assert report.file_path.exists()
    assert "账户概览" in report.markdown
    assert "策略表现" in report.markdown
    assert "成交分析" in report.markdown
    assert "风险指标" in report.markdown
    assert "异常事件" in report.markdown
    assert "明日关注" in report.markdown
    assert "反馈记录" in report.markdown


def test_eod_report_with_events():
    generator = EodReportGenerator(output_dir=Path(tempfile.mkdtemp()))
    collector = QTraderCollector(use_mock=True)
    snapshot = collector.collect()
    snapshot.risk.max_drawdown = 0.20

    engine = FeedbackTriggerEngine()
    events = engine.evaluate(FeedbackContext(snapshot=snapshot, history=[]))

    report = generator.generate(snapshot, history=[], events=events)
    assert "最大回撤突破" in report.markdown
    assert "FR-039" in report.markdown
