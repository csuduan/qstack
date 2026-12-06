"""
Tests for agent_deploy.code_review
"""

import tempfile
from pathlib import Path

from agents.agent_deploy.code_review import CodeReviewer


def test_review_valid_strategy():
    with tempfile.TemporaryDirectory() as tmpdir:
        strategy_dir = Path(tmpdir)
        strategy_file = strategy_dir / "strategy.py"
        strategy_file.write_text(
            """
from backtest_engine.core.strategy_interface import StrategyInterface, Context, Bar

class TestStrategy(StrategyInterface):
    def on_init(self, ctx: Context):
        pass

    def on_bar(self, ctx: Context, bar: Bar):
        pass
""",
            encoding="utf-8",
        )

        reviewer = CodeReviewer()
        result = reviewer.review(strategy_dir)

        assert result.passed is True


def test_review_missing_strategy_file():
    with tempfile.TemporaryDirectory() as tmpdir:
        result = CodeReviewer().review(Path(tmpdir))
        assert result.passed is False


def test_review_missing_interface():
    with tempfile.TemporaryDirectory() as tmpdir:
        strategy_file = Path(tmpdir) / "strategy.py"
        strategy_file.write_text(
            """
class TestStrategy:
    def on_bar(self):
        pass
""",
            encoding="utf-8",
        )

        result = CodeReviewer().review(Path(tmpdir))
        assert result.passed is False
        assert any("StrategyInterface" in i.message for i in result.issues)


def test_review_forbidden_import():
    with tempfile.TemporaryDirectory() as tmpdir:
        strategy_file = Path(tmpdir) / "strategy.py"
        strategy_file.write_text(
            """
import subprocess
from backtest_engine.core.strategy_interface import StrategyInterface, Context, Bar

class TestStrategy(StrategyInterface):
    def on_init(self, ctx: Context):
        pass
    def on_bar(self, ctx: Context, bar: Bar):
        pass
""",
            encoding="utf-8",
        )

        result = CodeReviewer().review(Path(tmpdir))
        assert any("subprocess" in i.message for i in result.issues)
