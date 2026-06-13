"""
Tests for agent_research.strategy_generator
"""

from agents.agent_research.strategy_generator import StrategyGenerator
from agents.agent_research.analysis import SeasonalProfile


def test_generate_seasonal_strategy():
    gen = StrategyGenerator()
    profile = SeasonalProfile(
        monthly_returns={1: -0.001, 4: 0.002, 5: 0.003},
        best_months=[4, 5, 6],
        worst_months=[1, 2, 12],
    )

    code = gen.generate(
        strategy_name="rb_seasonal_test",
        strategy_type="seasonal",
        symbol="SHFE.rb",
        seasonal_profile=profile,
        optimized_params={"position_pct": 0.2, "stop_loss_pct": 0.02},
    )

    assert "class RbSeasonalTest" in code
    assert "long_months = [4, 5, 6]" in code
    assert "short_months = [1, 2, 12]" in code
    assert "position_pct = 0.2" in code
    assert "from backtest_engine.core.strategy_interface import" in code


def test_generate_momentum_strategy():
    gen = StrategyGenerator()
    code = gen.generate(
        strategy_name="cu_momentum_test",
        strategy_type="momentum",
        symbol="SHFE.cu",
        optimized_params={"lookback": 15, "position_pct": 0.1},
    )

    assert "class CuMomentumTest" in code
    assert "lookback = 15" in code
    assert "position_pct = 0.1" in code


def test_class_name_sanitization():
    gen = StrategyGenerator()
    assert gen._to_class_name("rb-seasonal.v1") == "RbSeasonalV1"
