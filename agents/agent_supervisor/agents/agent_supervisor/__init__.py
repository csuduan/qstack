"""
agent_supervisor — 监管 Agent

职责：
- 任务调度与生命周期管理
- Agent 间冲突仲裁
- 全局状态维护
- 与 agent_research、agent_deploy、agent_monitor 协调

使用方式：
    uv run python -m agents.agent_supervisor.workflow status
    uv run python -m agents.agent_supervisor.workflow run
"""

from .arbitrator import ConflictArbitrator
from .scheduler import ScheduledTask, TaskScheduler
from .workflow import SupervisorWorkflow

__all__ = ["SupervisorWorkflow", "TaskScheduler", "ScheduledTask", "ConflictArbitrator"]
