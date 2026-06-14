"""
Tests for agent_deploy.approval_engine
"""

from agents.agent_deploy.approval_engine import ParameterUpdatePolicy


def test_auto_approve_position_pct():
    policy = ParameterUpdatePolicy()
    result = policy.evaluate(
        {"position_pct": 0.15},
        {"position_pct": 0.16},
    )
    assert result.decision == "auto_approve"


def test_manual_approve_large_change():
    policy = ParameterUpdatePolicy()
    result = policy.evaluate(
        {"position_pct": 0.15},
        {"position_pct": 0.30},
    )
    assert result.decision == "manual_approve"


def test_forbidden_key():
    policy = ParameterUpdatePolicy()
    result = policy.evaluate(
        {"api_key": "old"},
        {"api_key": "new"},
    )
    assert result.decision == "forbidden"


def test_only_enabled_toggle():
    policy = ParameterUpdatePolicy()
    result = policy.evaluate(
        {"position_pct": 0.15, "enabled": True},
        {"position_pct": 0.15, "enabled": False},
    )
    assert result.decision == "auto_approve"


def test_keys_changed():
    policy = ParameterUpdatePolicy()
    result = policy.evaluate(
        {"position_pct": 0.15},
        {"position_pct": 0.15, "new_param": 1},
    )
    assert result.decision == "manual_approve"
