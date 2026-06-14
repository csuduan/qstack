"""
agent_monitor — 监控与反馈 Agent

职责：
- 7×24 实时监控 qtrader 账户、持仓、订单、成交、告警
- 计算收益、风险、执行质量、系统健康指标
- 生成日终报告
- 根据反馈规则触发研究任务并写入记忆

使用方式：
    uv run python -m agents.agent_monitor.workflow --run-once
    uv run python -m agents.agent_monitor.workflow  # 常驻运行
"""

from .workflow import MonitorWorkflow
from .feedback_engine import FeedbackTriggerEngine, TriggerRule

__all__ = ["MonitorWorkflow", "FeedbackTriggerEngine", "TriggerRule"]
