"""
agent_research — 策略研究 Agent

职责：
- 解析研究任务（自然语言 / 自动触发 / Cron / 资讯）
- 获取行情/历史数据并执行分析
- 生成符合 SPEC 产物规范的策略代码
- 提交 Git PR 并通知 supervisor

使用方式：
    uv run python -m agents.agent_research.workflow "研究螺纹钢季节性规律，开发一条策略"
"""

from .artifact_builder import ArtifactBuilder
from .workflow import ResearchTask, ResearchWorkflow

__all__ = ["ResearchWorkflow", "ResearchTask", "ArtifactBuilder"]
