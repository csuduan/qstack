"""
Tests for agent_deploy.config_center
"""

import tempfile
from pathlib import Path

import pytest

from agents.agent_deploy.config_center import ConfigCenter


@pytest.fixture
def config_center():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        db_url = f"sqlite:///{tmp.name}"
        center = ConfigCenter(db_url=db_url)
        try:
            yield center
        finally:
            center.close()
            Path(tmp.name).unlink(missing_ok=True)


def test_set_and_get_config(config_center):
    config_center.set_config(
        strategy_id="rb_test",
        params={"position_pct": 0.15, "enabled": True},
        change_reason="init",
    )

    entry = config_center.get_config("rb_test")
    assert entry is not None
    assert entry.params["position_pct"] == 0.15
    assert entry.params["enabled"] is True
    assert entry.change_reason == "init"


def test_config_versioning(config_center):
    config_center.set_config("rb_test", {"position_pct": 0.15}, change_reason="v1")
    config_center.set_config("rb_test", {"position_pct": 0.18}, change_reason="v2")

    versions = config_center.list_versions("rb_test")
    assert len(versions) == 2
    assert versions[0].params["position_pct"] == 0.18
    assert versions[1].params["position_pct"] == 0.15


def test_rollback(config_center):
    config_center.set_config("rb_test", {"position_pct": 0.15}, change_reason="v1")
    config_center.set_config("rb_test", {"position_pct": 0.18}, change_reason="v2")

    rolled = config_center.rollback("rb_test")
    assert rolled is not None
    assert rolled.params["position_pct"] == 0.15

    current = config_center.get_config("rb_test")
    assert current.params["position_pct"] == 0.15


def test_change_log(config_center):
    config_center.set_config("rb_test", {"position_pct": 0.15}, change_reason="v1")
    config_center.set_config("rb_test", {"position_pct": 0.18}, change_reason="v2")

    logs = config_center.list_changes("rb_test")
    assert len(logs) == 2
    assert logs[0]["change_reason"] == "v2"
    assert logs[0]["old_params"] is not None


def test_watch(config_center):
    config_center.set_config("rb_test", {"position_pct": 0.15}, change_reason="v1")
    entry = config_center.get_config("rb_test")

    # 模拟异步更新
    config_center.set_config("rb_test", {"position_pct": 0.20}, change_reason="v2")
    new_entry = config_center.watch("rb_test", entry.version_id, timeout=2.0)

    assert new_entry is not None
    assert new_entry.params["position_pct"] == 0.20
