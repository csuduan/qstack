"""
冲突仲裁器

检测并仲裁 Agent 间的冲突：
- 多个 Agent 同时操作同一策略
- 研究与部署对同一策略的并发修改
- 监控触发的回滚与研究触发的更新冲突
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional


class ConflictType(str, Enum):
    CONCURRENT_MODIFY = "concurrent_modify"
    DEPLOY_VS_RESEARCH = "deploy_vs_research"
    ROLLBACK_VS_UPDATE = "rollback_vs_update"
    RESOURCE_CONTENTION = "resource_contention"


class Resolution(str, Enum):
    ALLOW = "allow"
    DENY = "deny"
    QUEUE = "queue"
    PRIORITY = "priority"


@dataclass
class AgentAction:
    """Agent 动作"""
    agent: str
    action: str
    strategy_id: str
    timestamp: datetime = field(default_factory=datetime.now)
    priority: str = "P2"


@dataclass
class Conflict:
    """冲突"""
    conflict_type: ConflictType
    actions: List[AgentAction]
    resolution: Resolution
    reason: str


class ConflictArbitrator:
    """冲突仲裁器"""

    PRIORITY_ORDER = {"agent_supervisor": 0, "agent_monitor": 1, "agent_deploy": 2, "agent_research": 3}

    def __init__(self):
        self._recent_actions: List[AgentAction] = []
        self._max_history = 100

    def record_action(self, action: AgentAction):
        """记录 Agent 动作"""
        self._recent_actions.append(action)
        if len(self._recent_actions) > self._max_history:
            self._recent_actions = self._recent_actions[-self._max_history:]

    def check_conflict(self, new_action: AgentAction) -> Optional[Conflict]:
        """检查新动作是否引发冲突"""
        # 同一策略的并发修改
        concurrent = [
            a for a in self._recent_actions
            if a.strategy_id == new_action.strategy_id
            and a.agent != new_action.agent
            and (new_action.timestamp - a.timestamp).total_seconds() < 300  # 5 分钟内
        ]

        if not concurrent:
            return None

        # 监控触发回滚 vs 部署/研究更新参数
        if new_action.action in ("rollback", "emergency_stop"):
            updates = [a for a in concurrent if a.action in ("update_params", "deploy", "promote")]
            if updates:
                return Conflict(
                    conflict_type=ConflictType.ROLLBACK_VS_UPDATE,
                    actions=[new_action] + updates,
                    resolution=Resolution.PRIORITY,
                    reason="监控触发的回滚优先于参数更新",
                )

        # 研究新策略 vs 部署旧策略
        if new_action.action == "research" and any(a.agent == "agent_deploy" for a in concurrent):
            return Conflict(
                conflict_type=ConflictType.DEPLOY_VS_RESEARCH,
                actions=[new_action] + concurrent,
                resolution=Resolution.QUEUE,
                reason="研究与部署不能并发操作同一策略，需排队",
            )

        # 通用并发修改
        return Conflict(
            conflict_type=ConflictType.CONCURRENT_MODIFY,
            actions=[new_action] + concurrent,
            resolution=Resolution.QUEUE,
            reason="检测到同一策略的并发操作",
        )

    def resolve(self, conflict: Conflict, proposed_action: AgentAction) -> AgentAction:
        """根据仲裁规则决定执行哪个动作"""
        if conflict.resolution == Resolution.PRIORITY:
            # 按优先级选择
            best = min(
                conflict.actions,
                key=lambda a: self.PRIORITY_ORDER.get(a.agent, 99),
            )
            return best

        if conflict.resolution == Resolution.QUEUE:
            # 选择时间最早的动作先执行
            return min(conflict.actions, key=lambda a: a.timestamp)

        # 默认允许新动作
        return proposed_action

    def get_active_strategies(self) -> Dict[str, List[AgentAction]]:
        """按策略分组获取最近动作"""
        grouped: Dict[str, List[AgentAction]] = {}
        for action in self._recent_actions:
            grouped.setdefault(action.strategy_id, []).append(action)
        return grouped
