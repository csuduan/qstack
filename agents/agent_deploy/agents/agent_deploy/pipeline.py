"""
部署流水线

实现 review → paper trading → live → rollback 状态机。
- REVIEW: 代码审查
- PAPER_TRADE: 模拟盘验证（默认 3 个交易日）
- LIVE: 实盘部署
- ROLLBACK: 回退
"""

import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any, Dict, Optional


class DeployStage(str, Enum):
    REVIEW = "review"
    PAPER_TRADE = "paper_trade"
    LIVE = "live"
    ROLLBACK = "rollback"


@dataclass
class DeploymentState:
    strategy_id: str
    stage: DeployStage
    review_passed: bool = False
    paper_start_time: Optional[datetime] = None
    paper_days_required: int = 3
    paper_days_elapsed: int = 0
    live_start_time: Optional[datetime] = None
    error: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


class DeploymentPipeline:
    """部署流水线"""

    def __init__(
        self,
        paper_trade_days: int = 3,
        qtrader_client: Optional[Any] = None,
        config_center: Optional[Any] = None,
    ):
        self.paper_trade_days = paper_trade_days
        self.qtrader_client = qtrader_client
        self.config_center = config_center
        self._states: Dict[str, DeploymentState] = {}

    def get_state(self, strategy_id: str) -> Optional[DeploymentState]:
        return self._states.get(strategy_id)

    def start_review(self, strategy_id: str) -> DeploymentState:
        state = DeploymentState(
            strategy_id=strategy_id,
            stage=DeployStage.REVIEW,
        )
        self._states[strategy_id] = state
        return state

    def complete_review(self, strategy_id: str, passed: bool, error: Optional[str] = None) -> DeploymentState:
        state = self._get_or_create(strategy_id)
        state.review_passed = passed
        if not passed:
            state.error = error or "代码审查未通过"
            return state

        state.stage = DeployStage.PAPER_TRADE
        state.paper_start_time = datetime.now()
        return state

    def check_paper_trade(self, strategy_id: str) -> DeploymentState:
        """检查模拟盘是否完成"""
        state = self._get_or_create(strategy_id)
        if state.stage != DeployStage.PAPER_TRADE:
            return state

        if state.paper_start_time is None:
            state.paper_start_time = datetime.now()
            return state

        elapsed = (datetime.now() - state.paper_start_time).days
        state.paper_days_elapsed = elapsed

        if elapsed >= self.paper_trade_days:
            # 模拟盘通过，进入 live
            state.stage = DeployStage.LIVE
            state.live_start_time = datetime.now()
            self._deploy_to_live(strategy_id)

        return state

    def promote_to_live(self, strategy_id: str) -> DeploymentState:
        """人工确认后提前晋升到 live"""
        state = self._get_or_create(strategy_id)
        if state.stage not in (DeployStage.PAPER_TRADE, DeployStage.REVIEW):
            state.error = f"当前阶段 {state.stage} 不允许直接晋升到 live"
            return state

        state.stage = DeployStage.LIVE
        state.live_start_time = datetime.now()
        self._deploy_to_live(strategy_id)
        return state

    def rollback(self, strategy_id: str) -> DeploymentState:
        """回滚到上一个配置版本"""
        state = self._get_or_create(strategy_id)
        state.stage = DeployStage.ROLLBACK

        if self.config_center:
            self.config_center.rollback(strategy_id)

        if self.qtrader_client:
            try:
                self.qtrader_client.stop_strategy(
                    account_id=os.getenv("QTRADER_ACCOUNT_ID", "default"),
                    strategy_id=strategy_id,
                )
            except Exception as e:
                state.error = f"qtrader 停止策略失败: {e}"

        return state

    def _deploy_to_live(self, strategy_id: str):
        """调用 qtrader 启动策略"""
        if not self.qtrader_client:
            return

        account_id = os.getenv("QTRADER_ACCOUNT_ID", "default")
        try:
            self.qtrader_client.start_strategy(account_id, strategy_id)
        except Exception as e:
            state = self._states.get(strategy_id)
            if state:
                state.error = f"qtrader 启动策略失败: {e}"

    def _get_or_create(self, strategy_id: str) -> DeploymentState:
        if strategy_id not in self._states:
            self._states[strategy_id] = DeploymentState(
                strategy_id=strategy_id,
                stage=DeployStage.REVIEW,
            )
        return self._states[strategy_id]

    def load_state(self, data: Dict[str, Any]) -> DeploymentState:
        """从 dict 加载状态"""
        state = DeploymentState(
            strategy_id=data["strategy_id"],
            stage=DeployStage(data.get("stage", "review")),
            review_passed=data.get("review_passed", False),
            paper_start_time=datetime.fromisoformat(data["paper_start_time"]) if data.get("paper_start_time") else None,
            paper_days_required=data.get("paper_days_required", self.paper_trade_days),
            paper_days_elapsed=data.get("paper_days_elapsed", 0),
            live_start_time=datetime.fromisoformat(data["live_start_time"]) if data.get("live_start_time") else None,
            error=data.get("error"),
            metadata=data.get("metadata", {}),
        )
        self._states[state.strategy_id] = state
        return state

    def dump_state(self, strategy_id: str) -> Dict[str, Any]:
        state = self._get_or_create(strategy_id)
        return {
            "strategy_id": state.strategy_id,
            "stage": state.stage.value,
            "review_passed": state.review_passed,
            "paper_start_time": state.paper_start_time.isoformat() if state.paper_start_time else None,
            "paper_days_required": state.paper_days_required,
            "paper_days_elapsed": state.paper_days_elapsed,
            "live_start_time": state.live_start_time.isoformat() if state.live_start_time else None,
            "error": state.error,
            "metadata": state.metadata,
        }
