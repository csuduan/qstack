"""
回测引擎主类
事件驱动的回测执行核心
"""

import os
import uuid
import importlib.util
import sys
from pathlib import Path
from typing import Dict, List, Optional, Any
from datetime import datetime
from dataclasses import dataclass, field

import numpy as np

from .strategy_interface import (
    StrategyInterface, Context, Bar, Tick, Order, Trade, Position
)
from .matching_engine import MatchingEngine
from .performance_analyzer import PerformanceAnalyzer
from ..models.schemas import (
    BacktestRequest, BacktestResult, BacktestMetrics,
    TradeRecord, DailyPnl, DataConfig, ExecutionConfig
)


@dataclass
class AccountState:
    """账户状态"""
    cash: float = 1_000_000
    equity: float = 1_000_000
    margin_used: float = 0
    positions: Dict[str, Position] = field(default_factory=dict)


class BacktestEngine:
    """
    回测引擎
    事件驱动，逐 bar/tick 执行策略
    """

    def __init__(self, request: BacktestRequest):
        self.request = request
        self.job_id = f"bt_{uuid.uuid4().hex[:8]}"
        self.strategy: Optional[StrategyInterface] = None
        self.context: Optional[Context] = None
        self.matcher = MatchingEngine(
            commission=request.execution_config.commission,
            slippage=request.execution_config.slippage,
        )
        self.analyzer = PerformanceAnalyzer()
        self.account = AccountState(cash=request.execution_config.initial_capital)

        # 状态跟踪
        self.equity_curve: List[float] = []
        self.daily_pnls: List[DailyPnl] = []
        self.pending_orders: List[Order] = []
        self.all_trades: List[Trade] = []
        self.current_bar: Optional[Bar] = None
        self.current_date: Optional[str] = None

        # 模拟数据（实际应从数据服务加载）
        self.data_cache: Dict[str, List[Bar]] = {}

    def run(self) -> BacktestResult:
        """
        执行回测
        """
        try:
            # 1. 加载策略
            self._load_strategy()

            # 2. 加载数据
            self._load_data()

            # 3. 初始化策略
            self.context = Context(self, self.job_id)
            self.strategy.on_init(self.context)

            # 4. 逐 bar 执行
            self._run_bars()

            # 5. 计算绩效
            metrics = self.analyzer.analyze(
                self.equity_curve,
                self._convert_trades(),
                self.daily_pnls,
            )

            result = BacktestResult(
                job_id=self.job_id,
                status="completed",
                metrics=metrics,
                equity_curve=self.equity_curve,
                trades=self._convert_trades(),
                daily_pnl=self.daily_pnls,
                completed_at=datetime.now(),
            )

            # 6. 生成报告
            from .report_generator import ReportGenerator
            report_dir = Path(os.environ.get("QSTACK_ARTIFACTS_DIR", "/opt/dev/qstack/artifacts/backtest"))
            report_gen = ReportGenerator(report_dir)
            report_path = report_gen.generate(
                result,
                strategy_name=self.request.params.get("name", "strategy"),
            )
            result.report_url = str(report_path)

            return result

        except Exception as e:
            return BacktestResult(
                job_id=self.job_id,
                status="failed",
                metrics=BacktestMetrics(),
                error=str(e),
                completed_at=datetime.now(),
            )

    def _load_strategy(self):
        """从代码字符串或文件加载策略"""
        code = self.request.strategy_code

        # 如果 code 是文件路径，读取文件
        if code.endswith('.py') and not '\n' in code:
            path = Path(code)
            if path.exists():
                code = path.read_text()

        # 动态加载策略模块
        spec = importlib.util.spec_from_loader("strategy_module", loader=None)
        module = importlib.util.module_from_spec(spec)
        exec(code, module.__dict__)
        sys.modules["strategy_module"] = module

        # 查找 StrategyInterface 的实现类
        for name, obj in module.__dict__.items():
            if (isinstance(obj, type) and
                issubclass(obj, StrategyInterface) and
                obj is not StrategyInterface):
                self.strategy = obj(params=self.request.params)
                return

        raise ValueError("No StrategyInterface implementation found in code")

    def _load_data(self):
        """加载历史数据（模拟数据，实际应连接数据服务）"""
        for symbol in self.request.data_config.symbols:
            # 生成模拟 K 线数据
            bars = self._generate_mock_bars(symbol)
            self.data_cache[symbol] = bars

    def _generate_mock_bars(self, symbol: str, n: int = 500) -> List[Bar]:
        """生成模拟 K 线（用于演示）"""
        np.random.seed(42)
        base_price = 3500 if "RB" in symbol else 50000

        bars = []
        price = base_price
        for i in range(n):
            ret = np.random.normal(0.0002, 0.01)
            open_p = price
            close = price * (1 + ret)
            high = max(open_p, close) * (1 + abs(np.random.normal(0, 0.005)))
            low = min(open_p, close) * (1 - abs(np.random.normal(0, 0.005)))
            vol = np.random.randint(1000, 10000)

            bars.append(Bar(
                symbol=symbol,
                timestamp=datetime(2020, 1, 1) if i == 0 else datetime.now(),
                open=round(open_p, 2),
                high=round(high, 2),
                low=round(low, 2),
                close=round(close, 2),
                volume=vol,
            ))
            price = close

        return bars

    def _run_bars(self):
        """逐 bar 执行策略"""
        symbols = self.request.data_config.symbols
        if not symbols:
            return

        # 简单起见，只处理第一个品种
        bars = self.data_cache.get(symbols[0], [])

        for bar in bars:
            self.current_bar = bar
            date_str = bar.timestamp.strftime("%Y-%m-%d")

            # 检查日期变化，结算日收益
            if self.current_date and self.current_date != date_str:
                self._settle_daily()
            self.current_date = date_str

            # 撮合待处理订单
            self._match_pending_orders(bar)

            # 调用策略回调
            if self.strategy:
                self.strategy.on_bar(self.context, bar)

            # 更新权益
            self._update_equity()
            self.equity_curve.append(self.account.equity)

        # 最后一天结算
        if self.current_date:
            self._settle_daily()

    def _match_pending_orders(self, bar: Bar):
        """撮合待处理订单"""
        for order in self.pending_orders:
            if order.status == "PENDING":
                trade = self.matcher.match_bar(order, bar)
                if trade:
                    self._process_trade(trade)
                    self.all_trades.append(trade)

        # 清理已成交/撤单的订单
        self.pending_orders = [
            o for o in self.pending_orders if o.status == "PENDING"
        ]

    def _process_trade(self, trade: Trade):
        """处理成交，更新持仓"""
        pos = self.account.positions.get(trade.symbol)
        if not pos:
            pos = Position(symbol=trade.symbol)
            self.account.positions[trade.symbol] = pos

        if trade.direction == "BUY":
            # 买入：增加多头或减少空头
            if pos.short_size > 0:
                # 平空
                close_size = min(trade.size, pos.short_size)
                pnl = (pos.avg_short_price - trade.price) * close_size
                pos.short_size -= close_size
                trade.pnl = pnl
            else:
                # 开多
                total_size = pos.long_size + trade.size
                pos.avg_long_price = (
                    (pos.avg_long_price * pos.long_size + trade.price * trade.size)
                    / total_size
                )
                pos.long_size = total_size
        else:
            # 卖出：增加空头或减少多头
            if pos.long_size > 0:
                # 平多
                close_size = min(trade.size, pos.long_size)
                pnl = (trade.price - pos.avg_long_price) * close_size
                pos.long_size -= close_size
                trade.pnl = pnl
            else:
                # 开空
                total_size = pos.short_size + trade.size
                pos.avg_short_price = (
                    (pos.avg_short_price * pos.short_size + trade.price * trade.size)
                    / total_size
                )
                pos.short_size = total_size

        # 扣除手续费
        self.account.cash -= trade.commission

        # 触发策略回调
        if self.strategy:
            self.strategy.on_trade(self.context, trade)

    def _update_equity(self):
        """更新账户权益"""
        position_value = 0
        for pos in self.account.positions.values():
            position_value += pos.long_size * pos.avg_long_price
            position_value += pos.short_size * pos.avg_short_price

        self.account.equity = self.account.cash + position_value

    def _settle_daily(self):
        """日终结算"""
        if len(self.equity_curve) >= 2:
            pnl = self.equity_curve[-1] - self.equity_curve[-2]
        else:
            pnl = 0

        self.daily_pnls.append(DailyPnl(
            date=self.current_date,
            pnl=round(pnl, 2),
            equity=round(self.account.equity, 2),
        ))

    def _convert_trades(self) -> List[TradeRecord]:
        """转换 Trade 为 TradeRecord"""
        return [
            TradeRecord(
                trade_id=t.trade_id,
                timestamp=t.timestamp,
                symbol=t.symbol,
                direction=t.direction,
                size=t.size,
                price=t.price,
                pnl=getattr(t, 'pnl', 0),
                commission=t.commission,
            )
            for t in self.all_trades
        ]

    # ── Context API 实现 ──────────────────────

    def submit_order(self, strategy_id: str, symbol: str, direction: str,
                     size: float, price: float, order_type: str) -> str:
        """提交订单"""
        order = Order(
            order_id=f"O{uuid.uuid4().hex[:8]}",
            symbol=symbol,
            direction=direction,
            size=size,
            price=price,
            order_type=order_type,
            create_time=datetime.now(),
        )
        self.pending_orders.append(order)
        return order.order_id

    def cancel_order(self, strategy_id: str, order_id: str) -> bool:
        """撤单"""
        for order in self.pending_orders:
            if order.order_id == order_id and order.status == "PENDING":
                order.status = "CANCELLED"
                return True
        return False

    def get_position(self, strategy_id: str, symbol: str) -> Optional[Position]:
        """获取持仓"""
        return self.account.positions.get(symbol)

    def get_account(self, strategy_id: str) -> Dict[str, float]:
        """获取账户信息"""
        return {
            "cash": self.account.cash,
            "equity": self.account.equity,
            "margin_used": self.account.margin_used,
        }

    def get_history_bars(self, symbol: str, n: int = 20, freq: str = "1d") -> List[Bar]:
        """获取历史 K 线"""
        bars = self.data_cache.get(symbol, [])
        return bars[-n:] if len(bars) >= n else bars

    def get_current_bar(self, symbol: str) -> Optional[Bar]:
        """获取当前 K 线"""
        return self.current_bar
