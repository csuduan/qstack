"""
撮合引擎
支持 bar 级和 tick 级撮合
"""

from typing import List, Optional
from datetime import datetime
from dataclasses import dataclass, field
import uuid

from .strategy_interface import Order, Trade, Bar, Tick


@dataclass
class OrderBook:
    """订单簿快照"""
    symbol: str
    bid: float
    ask: float
    bid_volume: float = 0
    ask_volume: float = 0
    timestamp: datetime = field(default_factory=datetime.now)

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2

    @property
    def spread(self) -> float:
        return self.ask - self.bid


class MatchingEngine:
    """
    撮合引擎
    模拟真实成交过程
    """

    def __init__(self, commission: float = 0.0001, slippage: float = 0.0002):
        self.commission = commission
        self.slippage = slippage
        self.trades: List[Trade] = []
        self._order_counter = 0

    def match_bar(self, order: Order, bar: Bar) -> Optional[Trade]:
        """
        Bar 级撮合：按 K 线 OHLC 假设成交

        逻辑：
        - 市价单：按 open 价成交
        - 限价买单：价格 >= low 时，按 min(price, open) 成交
        - 限价卖单：价格 <= high 时，按 max(price, open) 成交
        """
        if order.status in ("CANCELLED", "FILLED"):
            return None

        fill_price = 0

        if order.order_type == "MARKET":
            # 市价单：按 open 价 + 滑点
            if order.direction == "BUY":
                fill_price = bar.open * (1 + self.slippage)
            else:
                fill_price = bar.open * (1 - self.slippage)

        elif order.order_type == "LIMIT":
            if order.direction == "BUY":
                # 买单：限价 >= low 才能成交
                if order.price >= bar.low:
                    fill_price = min(order.price, bar.open)
                else:
                    return None
            else:
                # 卖单：限价 <= high 才能成交
                if order.price <= bar.high:
                    fill_price = max(order.price, bar.open)
                else:
                    return None

        if fill_price <= 0:
            return None

        # 计算手续费
        trade_value = order.size * fill_price
        commission = trade_value * self.commission

        trade = Trade(
            trade_id=f"T{uuid.uuid4().hex[:8]}",
            order_id=order.order_id,
            symbol=order.symbol,
            direction=order.direction,
            size=order.size,
            price=fill_price,
            commission=commission,
            timestamp=bar.timestamp,
        )

        order.status = "FILLED"
        order.filled_size = order.size
        order.filled_price = fill_price
        self.trades.append(trade)

        return trade

    def match_tick(self, order: Order, tick: Tick) -> Optional[Trade]:
        """
        Tick 级撮合：每个 tick 检查成交条件
        """
        if order.status in ("CANCELLED", "FILLED"):
            return None

        fill_price = 0

        if order.order_type == "MARKET":
            if order.direction == "BUY":
                fill_price = tick.ask * (1 + self.slippage)
            else:
                fill_price = tick.bid * (1 - self.slippage)

        elif order.order_type == "LIMIT":
            if order.direction == "BUY":
                if order.price >= tick.ask:
                    fill_price = tick.ask
                else:
                    return None
            else:
                if order.price <= tick.bid:
                    fill_price = tick.bid
                else:
                    return None

        trade_value = order.size * fill_price
        commission = trade_value * self.commission

        trade = Trade(
            trade_id=f"T{uuid.uuid4().hex[:8]}",
            order_id=order.order_id,
            symbol=order.symbol,
            direction=order.direction,
            size=order.size,
            price=fill_price,
            commission=commission,
            timestamp=tick.timestamp,
        )

        order.status = "FILLED"
        order.filled_size = order.size
        order.filled_price = fill_price
        self.trades.append(trade)

        return trade

    def get_trades(self) -> List[Trade]:
        """获取所有成交记录"""
        return self.trades.copy()

    def clear(self):
        """清空成交记录"""
        self.trades = []
