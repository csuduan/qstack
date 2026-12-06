"""
Tests for agent_research.artifact_builder
"""

import tempfile
from pathlib import Path

import pytest

from agents.agent_research.analysis import SeasonalProfile
from agents.agent_research.artifact_builder import ArtifactBuilder
from agents.agent_research.strategy_generator import StrategyGenerator


@pytest.fixture
def builder():
    tmpdir = tempfile.mkdtemp()
    return ArtifactBuilder(strategies_dir=Path(tmpdir), backtest_url="http://localhost:8080")


def test_build_artifact(builder):
    gen = StrategyGenerator()
    code = gen.generate(
        strategy_name="rb_test",
        strategy_type="seasonal",
        symbol="SHFE.rb",
        seasonal_profile=SeasonalProfile(
            best_months=[4, 5, 6],
            worst_months=[1, 2, 12],
        ),
    )

    paths = builder.build(
        strategy_name="rb_test",
        strategy_code=code,
        symbol="SHFE.rb",
        start="2024-01-01",
        end="2024-03-01",
        strategy_type="seasonal",
        optimized_params={"position_pct": 0.1},
    )

    assert paths.strategy_dir.exists()
    assert paths.strategy_py.exists()
    assert paths.params_yaml.exists()
    assert paths.readme_md.exists()

    params_text = paths.params_yaml.read_text(encoding="utf-8")
    assert "name: rb_test" in params_text
    assert "status: research" in params_text

    readme_text = paths.readme_md.read_text(encoding="utf-8")
    assert "rb_test" in readme_text
    assert "SHFE.rb" in readme_text
