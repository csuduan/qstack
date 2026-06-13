"""
策略接口定义
回测和实盘共用同一套接口，确保"回测能跑通的代码，实盘直接可用"
"""

from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional
from dataclasses import dataclass
from datetime import datetime


@dataclass
class Bar:
    """K线数据"""
    symbol: str
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float


@dataclass
class Tick:
    """Tick数据"""
    symbol: str
    timestamp: datetime
    price: float
    volume: float
    bid: float
    ask: float


@dataclass
class Order:
    """订单"""
    order_id: str
    symbol: str
    direction: str  # BUY | SELL
    size: float
    price: float
    order_type: str  # MARKET | LIMIT
    status: str = "PENDING"
    filled_size: float = 0
    filled_price: float = 0
    create_time: datetime = None


@dataclass
class Trade:
    """成交"""
    trade_id: str
    order_id: str
    symbol: str
    direction: str
    size: float
    price: float
    commission: float
    timestamp: datetime


@dataclass
class Position:
    """持仓"""
    symbol: str
    long_size: float = 0
    short_size: float = 0
    avg_long_price: float = 0
    avg_short_price: float = 0


class Context:
    """
    策略运行时上下文
    提供统一的 API：下单、查询持仓、获取历史数据等
    """

    def __init__(self, engine: "BacktestEngine", strategy_id: str):
        self.engine = engine
        self.strategy_id = strategy_id
        self._orders: Dict[str, Order] = {}
        self._trades: List[Trade] = []
        self._position: Position = None
        self._equity = 0
        self._cash = 0
        self._log_buffer: List[str] = []

    # ── 下单 API ──────────────────────────────
    def buy(self, symbol: str, size: float, price: float = 0,
            order_type: str = "MARKET") -> str:
        """买入/平空"""
        return self.engine.submit_order(
            self.strategy_id, symbol, "BUY", size, price, order_type
        )

    def sell(self, symbol: str, size: float, price: float = 0,
             order_type: str = "MARKET") -> str:
        """卖出/平多"""
        return self.engine.submit_order(
            self.strategy_id, symbol, "SELL", size, price, order_type
        )

    def cancel_order(self, order_id: str) -> bool:
        """撤单"""
        return self.engine.cancel_order(self.strategy_id, order_id)

    # ── 查询 API ──────────────────────────────
    def get_position(self, symbol: str) -> Optional[Position]:
        """查询持仓"""
        return self.engine.get_position(self.strategy_id, symbol)

    def get_account(self) -> Dict[str, float]:
        """查询账户"""
        return self.engine.get_account(self.strategy_id)

    def get_history_bars(self, symbol: str, n: int = 20,
                         freq: str = "1d") -> List[Bar]:
        """获取历史K线"""
        return self.engine.get_history_bars(symbol, n, freq)

    def get_current_bar(self, symbol: str) -> Optional[Bar]:
        """获取当前K线"""
        return self.engine.get_current_bar(symbol)

    # ── 日志 ──────────────────────────────────
    def log(self, message: str):
        """记录策略日志"""
        self._log_buffer.append(f"[{self.strategy_id}] {message}")

    def get_logs(self) -> List[str]:
        """获取策略日志"""
        return self._log_buffer.copy()


class StrategyInterface(ABC):
    """
    qtrader 兼容的策略接口
    回测引擎和实盘运行时均实现此接口
    """

    def __init__(self, params: Optional[Dict[str, Any]] = None):
        """策略初始化，接收参数字典"""
        self.params = params or {}

    @abstractmethod
    def on_init(self, ctx: Context):
        """策略初始化：注册指标、设置参数"""
        pass

    @abstractmethod
    def on_bar(self, ctx: Context, bar: Bar):
        """K线更新回调"""
        pass

    def on_tick(self, ctx: Context, tick: Tick):
        """Tick更新回调（可选）"""
        pass

    def on_order(self, ctx: Context, order: Order):
        """订单状态更新回调"""
        pass

    def on_trade(self, ctx: Context, trade: Trade):
        """成交回报回调"""
        pass

    def on_timer(self, ctx: Context):
        """定时器回调（如每日收盘后）"""
        pass
