"""
Tests for agent_supervisor.arbitrator
"""

from datetime import datetime

from agents.agent_supervisor.arbitrator import AgentAction, ConflictArbitrator, ConflictType, Resolution


def test_no_conflict():
    arb = ConflictArbitrator()
    action = AgentAction(agent="agent_research", action="research", strategy_id="rb_test")
    assert arb.check_conflict(action) is None


def test_concurrent_modify():
    arb = ConflictArbitrator()
    a1 = AgentAction(agent="agent_research", action="update", strategy_id="rb_test", timestamp=datetime.now())
    arb.record_action(a1)

    a2 = AgentAction(agent="agent_deploy", action="deploy", strategy_id="rb_test", timestamp=datetime.now())
    conflict = arb.check_conflict(a2)

    assert conflict is not None
    assert conflict.conflict_type == ConflictType.CONCURRENT_MODIFY
    assert conflict.resolution == Resolution.QUEUE


def test_rollback_priority():
    arb = ConflictArbitrator()
    a1 = AgentAction(agent="agent_deploy", action="update_params", strategy_id="rb_test", timestamp=datetime.now())
    arb.record_action(a1)

    a2 = AgentAction(agent="agent_monitor", action="rollback", strategy_id="rb_test", timestamp=datetime.now())
    conflict = arb.check_conflict(a2)

    assert conflict is not None
    assert conflict.conflict_type == ConflictType.ROLLBACK_VS_UPDATE
    assert conflict.resolution == Resolution.PRIORITY


def test_resolve_priority():
    arb = ConflictArbitrator()
    a1 = AgentAction(agent="agent_deploy", action="update_params", strategy_id="rb_test")
    a2 = AgentAction(agent="agent_monitor", action="rollback", strategy_id="rb_test")
    conflict = (
        arb.check_conflict(a2)
        or type(
            "obj",
            (object,),
            {
                "conflict_type": "rollback_vs_update",
                "actions": [a1, a2],
                "resolution": Resolution.PRIORITY,
                "reason": "",
            },
        )()
    )

    chosen = arb.resolve(conflict, a2)
    assert chosen.agent == "agent_monitor"
