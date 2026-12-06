"""
回测引擎数据模型
基于 PRD 产物规范设计
"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class DataConfig(BaseModel):
    """数据配置"""

    symbols: list[str]
    start: str = Field(description="Start date YYYY-MM-DD")
    end: str = Field(description="End date YYYY-MM-DD")
    freq: str = Field(default="1d", description="tick | 1min | 5min | 1d")
    fields: list[str] = Field(default=["open", "high", "low", "close", "volume"])
    adjustments: bool = True


class ExecutionConfig(BaseModel):
    """执行配置"""

    initial_capital: float = 1_000_000
    commission: float = 0.0001
    slippage: float = 0.0002
    matching_mode: str = Field(default="bar", description="bar | tick")
    margin_rate: float = 0.1


class BacktestRequest(BaseModel):
    """回测请求"""

    strategy_code: str = Field(description="Strategy Python code or file path")
    params: dict[str, Any] = Field(default_factory=dict)
    data_config: DataConfig
    execution_config: ExecutionConfig = Field(default_factory=ExecutionConfig)


class TradeRecord(BaseModel):
    """交易记录"""

    trade_id: str
    timestamp: datetime
    symbol: str
    direction: str  # LONG | SHORT
    size: float
    price: float
    pnl: float = 0
    commission: float = 0


class DailyPnl(BaseModel):
    """日收益"""

    date: str
    pnl: float
    equity: float


class BacktestMetrics(BaseModel):
    """回测绩效指标"""

    sharpe: float = 0
    max_drawdown: float = 0
    win_rate: float = 0
    profit_factor: float = 0
    total_return: float = 0
    annual_return: float = 0
    sortino: float = 0
    calmar: float = 0
    total_trades: int = 0
    avg_win: float = 0
    avg_loss: float = 0
    win_loss_ratio: float = 0
    expectancy: float = 0


class BacktestResult(BaseModel):
    """回测结果"""

    job_id: str
    status: str  # queued | running | completed | failed
    metrics: BacktestMetrics
    equity_curve: list[float] = []
    trades: list[TradeRecord] = []
    daily_pnl: list[DailyPnl] = []
    report_url: str | None = None
    error: str | None = None
    created_at: datetime = Field(default_factory=datetime.now)
    completed_at: datetime | None = None


class OptimizeRequest(BaseModel):
    """参数优化请求"""

    strategy_code: str
    param_space: dict[str, list[Any]]
    data_config: DataConfig
    execution_config: ExecutionConfig = Field(default_factory=ExecutionConfig)
    method: str = Field(default="grid", description="grid | genetic | bayesian")
    objective: str = Field(default="sharpe", description="sharpe | calmar | total_return")
    constraints: dict[str, Any] = Field(default_factory=dict)


class OptimizeResult(BaseModel):
    """参数优化结果"""

    job_id: str
    status: str
    best_params: dict[str, Any] | None = None
    best_metrics: BacktestMetrics | None = None
    all_results: list[dict[str, Any]] = []
    sensitivity_analysis: dict[str, Any] | None = None
    error: str | None = None
    created_at: datetime = Field(default_factory=datetime.now)
    completed_at: datetime | None = None


class JobResponse(BaseModel):
    """任务提交响应"""

    job_id: str
    status: str
    message: str = ""


class JobStatus(BaseModel):
    """任务状态"""

    job_id: str
    status: str
    progress: float = 0  # 0-100
    message: str = ""
