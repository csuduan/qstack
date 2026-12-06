"""
qtrader 指标采集器

定期轮询 qtrader Manager API，计算收益/风险/执行/系统指标。
支持 mock 模式，便于本地开发与测试。
"""

import contextlib
import os
from datetime import datetime, timedelta
from typing import Any

import numpy as np

from .metrics import (
    AccountMetrics,
    ExecutionMetrics,
    PositionMetrics,
    RiskMetrics,
    Snapshot,
    StrategyMetrics,
    SystemMetrics,
)


class QTraderCollector:
    """qtrader 指标采集器"""

    def __init__(
        self,
        account_id: str | None = None,
        base_url: str | None = None,
        use_mock: bool = False,
    ):
        self.account_id = account_id or os.getenv("QTRADER_ACCOUNT_ID", "default")
        self.use_mock = use_mock
        self._client: Any | None = None
        self._base_url = base_url

        if not use_mock:
            try:
                from harness_agent.core.qtrader_client import QTraderClient

                self._client = QTraderClient(base_url=base_url) if base_url else QTraderClient()
            except Exception:
                self.use_mock = True

        # 用于计算日收益的历史权益
        self._last_equity: float | None = None
        self._last_equity_time: datetime | None = None

    def collect(self) -> Snapshot:
        """采集一次完整快照"""
        if self.use_mock or self._client is None:
            return self._mock_snapshot()

        try:
            return self._collect_from_qtrader()
        except Exception:
            return self._mock_snapshot()

    def _collect_from_qtrader(self) -> Snapshot:
        from harness_agent.core.qtrader_client import QTraderClient

        client: QTraderClient = self._client

        snapshot = Snapshot()
        snapshot.timestamp = datetime.now()

        # 系统健康
        snapshot.system.qtrader_healthy = client.health_check()

        # 账户
        with contextlib.suppress(Exception):
            account_data = client.get_account(self.account_id)
            snapshot.account = self._parse_account(account_data)

        # 持仓
        with contextlib.suppress(Exception):
            positions_data = client.get_positions(self.account_id)
            snapshot.positions = [self._parse_position(p) for p in positions_data]

        # 订单与执行
        with contextlib.suppress(Exception):
            orders_data = client.get_orders(self.account_id)
            snapshot.execution = self._parse_execution(orders_data)

        # 策略
        with contextlib.suppress(Exception):
            strategies_data = client.list_strategies(self.account_id)
            snapshot.strategies = [self._parse_strategy(s) for s in strategies_data]

        # 告警
        with contextlib.suppress(Exception):
            snapshot.alarms = client.get_today_alarms(self.account_id)

        # 风险指标
        snapshot.risk = self._calculate_risk(snapshot)

        return snapshot

    def _parse_account(self, data: dict[str, Any]) -> AccountMetrics:
        equity = float(data.get("equity", 0) or 0)
        cash = float(data.get("cash", 0) or 0)
        margin = float(data.get("margin_used", 0) or 0)

        daily_pnl = 0.0
        now = datetime.now()
        if (
            self._last_equity is not None
            and self._last_equity_time is not None
            and now - self._last_equity_time < timedelta(hours=25)
        ):
            daily_pnl = equity - self._last_equity

        self._last_equity = equity
        self._last_equity_time = now

        return AccountMetrics(
            account_id=self.account_id,
            timestamp=now,
            total_assets=equity,
            cash=cash,
            margin_used=margin,
            available=equity - margin,
            daily_pnl=daily_pnl,
            total_pnl=float(data.get("total_pnl", 0) or 0),
        )

    def _parse_position(self, data: dict[str, Any]) -> PositionMetrics:
        size = float(data.get("size", 0) or 0)
        avg_price = float(data.get("avg_price", 0) or 0)
        market_price = float(data.get("market_price", avg_price) or avg_price)
        direction = "LONG" if size > 0 else "SHORT" if size < 0 else "FLAT"

        return PositionMetrics(
            symbol=data.get("symbol", ""),
            direction=direction,
            size=abs(size),
            avg_price=avg_price,
            market_price=market_price,
            unrealized_pnl=(market_price - avg_price) * size,
            margin_usage=float(data.get("margin", 0) or 0),
        )

    def _parse_execution(self, orders: list[dict[str, Any]]) -> ExecutionMetrics:
        total = len(orders)
        filled = sum(1 for o in orders if o.get("status") == "FILLED")
        partial = sum(1 for o in orders if o.get("status") == "PARTIAL")
        cancelled = sum(1 for o in orders if o.get("status") == "CANCELLED")
        pending = sum(1 for o in orders if o.get("status") == "PENDING")

        fill_rate = filled / total if total > 0 else 1.0

        slippages = []
        for o in orders:
            expected = o.get("expected_price")
            actual = o.get("filled_price")
            if expected and actual:
                slippages.append(abs(float(actual) - float(expected)) / float(expected))

        return ExecutionMetrics(
            total_orders=total,
            filled_orders=filled,
            partial_orders=partial,
            cancelled_orders=cancelled,
            pending_orders=pending,
            fill_rate=fill_rate,
            avg_slippage=float(np.mean(slippages)) if slippages else 0.0,
        )

    def _parse_strategy(self, data: dict[str, Any]) -> StrategyMetrics:
        return StrategyMetrics(
            strategy_id=data.get("id", data.get("strategy_id", "unknown")),
            status=data.get("status", "unknown"),
            daily_pnl=float(data.get("daily_pnl", 0) or 0),
            total_pnl=float(data.get("total_pnl", 0) or 0),
            trades_count=int(data.get("trades_count", 0) or 0),
            params=data.get("params", {}),
        )

    def _calculate_risk(self, snapshot: Snapshot) -> RiskMetrics:
        equity = snapshot.account.total_assets if snapshot.account else 1_000_000
        margin_usage_rate = 0.0
        if snapshot.account and equity > 0:
            margin_usage_rate = snapshot.account.margin_used / equity

        # 使用策略日收益估算 VaR（简单历史模拟法占位）
        daily_pnls = [s.daily_pnl for s in snapshot.strategies if s.daily_pnl != 0]
        var_95 = 0.0
        if daily_pnls:
            var_95 = float(np.percentile(daily_pnls, 5))

        return RiskMetrics(
            max_drawdown=0.0,  # 需要历史权益序列计算
            var_95=var_95,
            margin_usage_rate=margin_usage_rate,
            daily_loss=-sum(daily_pnls) if daily_pnls else 0.0,
        )

    def _mock_snapshot(self) -> Snapshot:
        """生成 mock 快照，用于无 qtrader 环境"""
        now = datetime.now()
        equity = 1_100_000.0
        cash = 500_000.0
        margin = 100_000.0

        daily_pnl = (
            equity - self._last_equity
            if (
                self._last_equity is not None
                and self._last_equity_time is not None
                and now - self._last_equity_time < timedelta(hours=25)
            )
            else 0.0
        )

        self._last_equity = equity
        self._last_equity_time = now

        return Snapshot(
            timestamp=now,
            account=AccountMetrics(
                account_id=self.account_id,
                timestamp=now,
                total_assets=equity,
                cash=cash,
                margin_used=margin,
                available=equity - margin,
                daily_pnl=daily_pnl,
                total_pnl=100_000.0,
            ),
            positions=[
                PositionMetrics(symbol="SHFE.rb", direction="LONG", size=10, avg_price=3500, market_price=3550),
            ],
            execution=ExecutionMetrics(
                total_orders=10,
                filled_orders=8,
                partial_orders=1,
                cancelled_orders=1,
                pending_orders=0,
                fill_rate=0.8,
                avg_slippage=0.0001,
            ),
            risk=RiskMetrics(
                max_drawdown=0.05,
                var_95=-5000.0,
                margin_usage_rate=margin / equity,
                daily_loss=0.0,
            ),
            system=SystemMetrics(
                qtrader_healthy=True,
                gateway_connected=True,
                market_latency_ms=120.0,
                order_response_ms=45.0,
                memory_usage_mb=512.0,
            ),
            strategies=[
                StrategyMetrics(
                    strategy_id="rb_seasonal_20260613",
                    status="live",
                    daily_pnl=2000.0,
                    total_pnl=15000.0,
                    trades_count=3,
                ),
            ],
            alarms=[],
        )

    def close(self):
        if self._client is not None and hasattr(self._client, "close"):
            self._client.close()
