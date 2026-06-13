"""
Tests for agent_research.analysis
"""

import pandas as pd
import pytest

from agents.agent_research.analysis import DataLoader, SeasonalAnalyzer, FactorAnalyzer


def test_mock_data_loader():
    loader = DataLoader(use_mock=True)
    df = loader.load_ohlcv("SHFE.rb", "2024-01-01", "2024-03-01")

    assert isinstance(df, pd.DataFrame)
    assert len(df) > 0
    assert "close" in df.columns


def test_seasonal_analyzer():
    loader = DataLoader(use_mock=True)
    df = loader.load_ohlcv("SHFE.rb", "2020-01-01", "2024-01-01")

    analyzer = SeasonalAnalyzer()
    profile = analyzer.analyze(df)

    assert len(profile.monthly_returns) <= 12
    assert len(profile.best_months) == 3
    assert len(profile.worst_months) == 3
    assert "季节性分析报告" in profile.report


def test_factor_analyzer():
    df = pd.DataFrame({"close": [100, 101, 102, 103, 104]}, index=pd.date_range("2024-01-01", periods=5))
    analyzer = FactorAnalyzer()
    profile = analyzer.analyze(df)

    assert "momentum_5d" in profile.factors
    assert "预留" in profile.report
