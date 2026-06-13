"""
Tests for agent_research.task_parser
"""

import pytest

from agents.agent_research.task_parser import TaskParser


def test_parse_rebar_seasonal():
    parser = TaskParser()
    task = parser.parse("研究螺纹钢季节性规律，开发一条策略")

    assert task.source == "user"
    assert task.symbol == "SHFE.rb"
    assert task.product == "rb"
    assert task.strategy_type == "seasonal"
    assert "rb_seasonal_" in task.strategy_name


def test_parse_with_date_range():
    parser = TaskParser()
    task = parser.parse("研究铁矿石 2020-01-01 到 2023-01-01 的趋势策略")

    assert task.symbol == "DCE.i"
    assert task.product == "i"
    assert task.start == "2020-01-01"
    assert task.end == "2023-01-01"
    assert task.strategy_type == "momentum"


def test_parse_factor_theme():
    parser = TaskParser()
    task = parser.parse("基于因子 IC/IR 分析构建豆粕策略")

    assert task.symbol == "DCE.m"
    assert task.strategy_type == "factor"


def test_default_date_range():
    parser = TaskParser()
    task = parser.parse("研究铜的季节性")

    assert task.start is not None
    assert task.end is not None
    assert task.symbol == "SHFE.cu"


def test_extract_symbol_direct():
    parser = TaskParser()
    task = parser.parse("对 SHFE.rb 做回测")
    assert task.symbol == "SHFE.rb"
