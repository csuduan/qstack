"""
反馈触发引擎

实现 SPEC FR-038 ~ FR-042 规则：
- FR-038: 实盘/回测偏差连续 5 日 > 1%
- FR-039: 最大回撤 > 15%
- FR-040: 10 日胜率低于预期 10%
- FR-041: 市场机制变化（趋势→震荡 / 震荡→趋势）
- FR-042: 成交率连续 3 日 < 80%

每条规则包含冷却期，命中后更新记忆并创建研究任务。
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Callable, Dict, List, Optional

from .metrics import Snapshot


@dataclass
class TriggerRule:
    """反馈触发规则定义"""
    id: str
    name: str
    condition: Callable[["FeedbackContext"], bool]
    action: str
    cooldown_days: int
    priority: str  # P0 | P1 | P2


@dataclass
class TriggerEvent:
    """触发事件"""
    rule_id: str
    rule_name: str
    triggered_at: datetime
    priority: str
    action: str
    details: Dict = field(default_factory=dict)


@dataclass
class FeedbackContext:
    """反馈引擎上下文"""
    snapshot: Snapshot
    history: List[Snapshot] = field(default_factory=list)
    backtest_metrics: Dict[str, float] = field(default_factory=dict)
    market_regime: str = "unknown"  # trend | mean_reversion | unknown


class FeedbackTriggerEngine:
    """反馈触发引擎"""

    def __init__(self, cooldown_state_file: Optional[str] = None):
        self.cooldown_state_file = cooldown_state_file
        self._last_triggered: Dict[str, datetime] = {}
        self._rules: List[TriggerRule] = self._build_default_rules()

    def _build_default_rules(self) -> List[TriggerRule]:
        return [
            TriggerRule(
                id="FR-039",
                name="最大回撤突破",
                condition=lambda ctx: ctx.snapshot.risk.max_drawdown > 0.15,
                action="紧急告警 + 更新记忆 + 创建P0研究任务",
                cooldown_days=0,
                priority="P0",
            ),
            TriggerRule(
                id="FR-038",
                name="实盘/回测偏差",
                condition=self._check_backtest_deviation,
                action="更新记忆 + 创建研究任务 + 建议降仓30%",
                cooldown_days=7,
                priority="P1",
            ),
            TriggerRule(
                id="FR-040",
                name="胜率持续下降",
                condition=self._check_win_rate_drop,
                action="更新记忆 + 创建P2研究任务",
                cooldown_days=7,
                priority="P2",
            ),
            TriggerRule(
                id="FR-041",
                name="市场机制变化",
                condition=lambda ctx: ctx.market_regime in ("trend_to_mean", "mean_to_trend"),
                action="更新记忆 + 创建P1研究任务",
                cooldown_days=3,
                priority="P1",
            ),
            TriggerRule(
                id="FR-042",
                name="成交率异常",
                condition=self._check_fill_rate,
                action="记录 + 提示优化报单策略",
                cooldown_days=3,
                priority="P2",
            ),
        ]

    def evaluate(self, context: FeedbackContext) -> List[TriggerEvent]:
        """评估所有规则，返回触发事件列表"""
        events: List[TriggerEvent] = []
        now = datetime.now()

        for rule in self._rules:
            # 冷却期检查
            last = self._last_triggered.get(rule.id)
            if last and rule.cooldown_days > 0:
                if now - last < timedelta(days=rule.cooldown_days):
                    continue

            if rule.condition(context):
                event = TriggerEvent(
                    rule_id=rule.id,
                    rule_name=rule.name,
                    triggered_at=now,
                    priority=rule.priority,
                    action=rule.action,
                    details={
                        "account_id": context.snapshot.account.account_id if context.snapshot.account else None,
                        "snapshot_timestamp": context.snapshot.timestamp.isoformat(),
                    },
                )
                events.append(event)
                self._last_triggered[rule.id] = now

        return events

    # ── 规则实现 ────────────────────────────────────────────

    def _check_backtest_deviation(self, ctx: FeedbackContext) -> bool:
        """实盘/回测偏差连续 5 日 > 1%"""
        if not ctx.backtest_metrics:
            return False

        expected_return = ctx.backtest_metrics.get("total_return", 0.0)
        if expected_return == 0:
            return False

        # 简化：用最近 5 个 snapshot 的日收益与回测日均收益比较
        recent = ctx.history[-5:] if len(ctx.history) >= 5 else ctx.history
        if len(recent) < 5:
            return False

        backtest_daily = expected_return / max(len(recent), 1)
        deviations = []
        for snap in recent:
            if snap.account:
                actual_daily = snap.account.daily_pnl / max(snap.account.total_assets, 1)
                deviations.append(abs(actual_daily - backtest_daily))

        return len(deviations) >= 5 and all(d > 0.01 for d in deviations)

    def _check_win_rate_drop(self, ctx: FeedbackContext) -> bool:
        """10 日胜率低于预期 10%"""
        recent = ctx.history[-10:] if len(ctx.history) >= 10 else ctx.history
        if len(recent) < 10:
            return False

        expected_win_rate = ctx.backtest_metrics.get("win_rate", 0.5)
        # 简化：用策略日收益正负代表胜率
        wins = sum(1 for s in recent for st in s.strategies if st.daily_pnl > 0)
        total = sum(len(s.strategies) for s in recent)
        if total == 0:
            return False

        actual_win_rate = wins / total
        return actual_win_rate < (expected_win_rate - 0.10)

    def _check_fill_rate(self, ctx: FeedbackContext) -> bool:
        """成交率连续 3 日 < 80%"""
        recent = ctx.history[-3:] if len(ctx.history) >= 3 else ctx.history
        if len(recent) < 3:
            return False

        return all(s.execution.fill_rate < 0.80 for s in recent)

    def detect_market_regime(self, prices: List[float]) -> str:
        """检测市场机制：简单用价格自相关判断趋势/震荡"""
        if len(prices) < 20:
            return "unknown"

        returns = [prices[i] / prices[i - 1] - 1 for i in range(1, len(prices))]
        if len(returns) < 10:
            return "unknown"

        # 趋势：收益率自相关为正；震荡：自相关为负
        autocorr = sum(returns[i] * returns[i - 1] for i in range(1, len(returns)))
        return "trend" if autocorr > 0 else "mean_reversion"

    def update_market_regime(self, ctx: FeedbackContext, new_regime: str) -> str:
        """返回是否发生机制转换"""
        old = ctx.market_regime
        if old == "trend" and new_regime == "mean_reversion":
            return "trend_to_mean"
        if old == "mean_reversion" and new_regime == "trend":
            return "mean_to_trend"
        return new_regime
