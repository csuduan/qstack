"""
rb_seasonal_20260613
自动生成于 2026-06-13T11:36:38.679907
策略类型：季节性
标的：SHFE.rb
"""

from backtest_engine.core.strategy_interface import StrategyInterface, Context, Bar


class RbSeasonal20260613(StrategyInterface):
    """
    季节性策略
    - 做多月份：[11, 5, 9]
    - 做空月份：[6, 3, 7]
    """

    def on_init(self, ctx: Context):
        self.long_months = [11, 5, 9]
        self.short_months = [6, 3, 7]
        self.position_pct = 0.15
        self.stop_loss_pct = 0.03
        self.take_profit_pct = 0.05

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
