"""
策略代码生成器

根据分析结果生成兼容 qtrader / backtest_engine 的 strategy.py。
"""

from datetime import datetime
from typing import Any, Dict, List, Optional

from .analysis import SeasonalProfile


class StrategyGenerator:
    """策略代码生成器"""

    def generate(
        self,
        strategy_name: str,
        strategy_type: str,
        symbol: str,
        seasonal_profile: Optional[SeasonalProfile] = None,
        optimized_params: Optional[Dict[str, Any]] = None,
    ) -> str:
        """生成 strategy.py 源代码"""
        if strategy_type == "seasonal" and seasonal_profile:
            return self._generate_seasonal_strategy(
                strategy_name, symbol, seasonal_profile, optimized_params
            )
        if strategy_type == "momentum":
            return self._generate_momentum_strategy(strategy_name, symbol, optimized_params)

        # 默认季节性策略
        return self._generate_seasonal_strategy(
            strategy_name, symbol, seasonal_profile or SeasonalProfile(), optimized_params
        )

    def _generate_seasonal_strategy(
        self,
        strategy_name: str,
        symbol: str,
        profile: SeasonalProfile,
        optimized_params: Optional[Dict[str, Any]],
    ) -> str:
        long_months = profile.best_months or [4, 5, 6]
        short_months = profile.worst_months or [1, 2, 12]
        params = optimized_params or {}
        position_pct = params.get("position_pct", 0.15)
        stop_loss_pct = params.get("stop_loss_pct", 0.03)
        take_profit_pct = params.get("take_profit_pct", 0.05)

        code = f'''"""
{strategy_name}
自动生成于 {datetime.now().isoformat()}
策略类型：季节性
标的：{symbol}
"""

from backtest_engine.core.strategy_interface import StrategyInterface, Context, Bar


class {self._to_class_name(strategy_name)}(StrategyInterface):
    """
    季节性策略
    - 做多月份：{long_months}
    - 做空月份：{short_months}
    """

    def on_init(self, ctx: Context):
        self.long_months = {long_months}
        self.short_months = {short_months}
        self.position_pct = {position_pct}
        self.stop_loss_pct = {stop_loss_pct}
        self.take_profit_pct = {take_profit_pct}

    def on_bar(self, ctx: Context, bar: Bar):
        pos = ctx.get_position(bar.symbol)
        month = bar.timestamp.month
        has_long = pos is not None and pos.long_size > 0
        has_short = pos is not None and pos.short_size > 0
        equity = ctx.get_account().get("equity", 1_000_000)
        size = equity * self.position_pct / bar.close

        if month in self.long_months and not has_long:
            if has_short:
                ctx.buy(bar.symbol, pos.short_size)  # 平空
            ctx.buy(bar.symbol, size)
        elif month in self.short_months and not has_short:
            if has_long:
                ctx.sell(bar.symbol, pos.long_size)  # 平多
            # 做空：卖出开仓
            ctx.sell(bar.symbol, size)
        elif month not in self.long_months and month not in self.short_months:
            # 非目标月份清仓
            if has_long:
                ctx.sell(bar.symbol, pos.long_size)
            if has_short:
                ctx.buy(bar.symbol, pos.short_size)
'''
        return code

    def _generate_momentum_strategy(
        self,
        strategy_name: str,
        symbol: str,
        optimized_params: Optional[Dict[str, Any]],
    ) -> str:
        params = optimized_params or {}
        lookback = params.get("lookback", 20)
        position_pct = params.get("position_pct", 0.15)

        code = f'''"""
{strategy_name}
自动生成于 {datetime.now().isoformat()}
策略类型：动量
标的：{symbol}
"""

from backtest_engine.core.strategy_interface import StrategyInterface, Context, Bar


class {self._to_class_name(strategy_name)}(StrategyInterface):
    """简单动量策略"""

    def on_init(self, ctx: Context):
        self.lookback = {lookback}
        self.position_pct = {position_pct}

    def on_bar(self, ctx: Context, bar: Bar):
        pos = ctx.get_position(bar.symbol)
        history = ctx.get_history_bars(bar.symbol, self.lookback + 5)
        if len(history) < self.lookback + 1:
            return

        ma = sum(b.close for b in history[-self.lookback:]) / self.lookback
        has_long = pos is not None and pos.long_size > 0
        has_short = pos is not None and pos.short_size > 0
        equity = ctx.get_account().get("equity", 1_000_000)
        size = equity * self.position_pct / bar.close

        if bar.close > ma and not has_long:
            if has_short:
                ctx.buy(bar.symbol, pos.short_size)
            ctx.buy(bar.symbol, size)
        elif bar.close < ma and not has_short:
            if has_long:
                ctx.sell(bar.symbol, pos.long_size)
            # 做空：卖出开仓
            ctx.sell(bar.symbol, size)
'''
        return code

    @staticmethod
    def _to_class_name(strategy_name: str) -> str:
        """将策略名称转换为合法 Python 类名"""
        name = strategy_name.replace(".", "_").replace("-", "_")
        parts = name.split("_")
        return "".join(p.capitalize() for p in parts if p)
