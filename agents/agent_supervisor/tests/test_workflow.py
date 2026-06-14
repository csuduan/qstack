"""
Tests for agent_supervisor.workflow
"""

import tempfile
from pathlib import Path

from agents.agent_supervisor.workflow import SupervisorWorkflow
from agents.agent_supervisor.scheduler import TaskType


def test_submit_and_run():
    with tempfile.TemporaryDirectory() as tmpdir:
        workflow = SupervisorWorkflow(state_file=Path(tmpdir) / "state.md")
        task = workflow.submit_task(TaskType.RESEARCH, {"description": "test", "strategy_id": "rb_test"})

        results = workflow.run_once()
        assert len(results) == 1
        assert results[0].task_id == task.task_id
        assert results[0].status.value == "completed"


def test_get_status():
    with tempfile.TemporaryDirectory() as tmpdir:
        workflow = SupervisorWorkflow(state_file=Path(tmpdir) / "state.md")
        workflow.submit_task(TaskType.RESEARCH, {"description": "test"})

        status = workflow.get_status()
        assert status["tasks"]["pending"] == 1
