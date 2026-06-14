"""
监控指标数据模型
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional


@dataclass
class AccountMetrics:
    """账户指标"""
    account_id: str
    timestamp: datetime = field(default_factory=datetime.now)
    total_assets: float = 0.0
    cash: float = 0.0
    margin_used: float = 0.0
    available: float = 0.0
    daily_pnl: float = 0.0
    total_pnl: float = 0.0


@dataclass
class PositionMetrics:
    """持仓指标"""
    symbol: str
    direction: str  # LONG | SHORT
    size: float = 0.0
    avg_price: float = 0.0
    market_price: float = 0.0
    unrealized_pnl: float = 0.0
    margin_usage: float = 0.0


@dataclass
class ExecutionMetrics:
    """执行质量指标"""
    total_orders: int = 0
    filled_orders: int = 0
    partial_orders: int = 0
    cancelled_orders: int = 0
    pending_orders: int = 0
    fill_rate: float = 0.0
    avg_slippage: float = 0.0


@dataclass
class RiskMetrics:
    """风险指标"""
    max_drawdown: float = 0.0
    var_95: float = 0.0
    margin_usage_rate: float = 0.0
    daily_loss: float = 0.0


@dataclass
class SystemMetrics:
    """系统健康指标"""
    qtrader_healthy: bool = False
    gateway_connected: bool = False
    market_latency_ms: Optional[float] = None
    order_response_ms: Optional[float] = None
    memory_usage_mb: Optional[float] = None


@dataclass
class StrategyMetrics:
    """策略表现指标"""
    strategy_id: str
    status: str = "unknown"
    daily_pnl: float = 0.0
    total_pnl: float = 0.0
    trades_count: int = 0
    params: Dict = field(default_factory=dict)


@dataclass
class Snapshot:
    """某一时刻的全局监控快照"""
    timestamp: datetime = field(default_factory=datetime.now)
    account: Optional[AccountMetrics] = None
    positions: List[PositionMetrics] = field(default_factory=list)
    execution: ExecutionMetrics = field(default_factory=ExecutionMetrics)
    risk: RiskMetrics = field(default_factory=RiskMetrics)
    system: SystemMetrics = field(default_factory=SystemMetrics)
    strategies: List[StrategyMetrics] = field(default_factory=list)
    alarms: List[Dict] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return {
            "timestamp": self.timestamp.isoformat(),
            "account": self.account.__dict__ if self.account else None,
            "positions": [p.__dict__ for p in self.positions],
            "execution": self.execution.__dict__,
            "risk": self.risk.__dict__,
            "system": self.system.__dict__,
            "strategies": [s.__dict__ for s in self.strategies],
            "alarms": self.alarms,
        }
