"""
绩效分析器
计算回测的各项风险收益指标
"""

import numpy as np
from typing import List
from datetime import datetime

from ..models.schemas import BacktestMetrics, TradeRecord, DailyPnl


class PerformanceAnalyzer:
    """回测绩效分析"""

    def analyze(self, equity_curve: List[float], trades: List[TradeRecord],
                daily_pnls: List[DailyPnl]) -> BacktestMetrics:
        """分析回测结果，计算各项指标"""
        metrics = BacktestMetrics()

        if not equity_curve or len(equity_curve) < 2:
            return metrics

        # ── 基础收益 ──────────────────────────
        initial = equity_curve[0]
        final = equity_curve[-1]
        metrics.total_return = (final - initial) / initial if initial > 0 else 0

        n_days = len(daily_pnls) if daily_pnls else len(equity_curve)
        if n_days > 0:
            metrics.annual_return = (1 + metrics.total_return) ** (252 / n_days) - 1

        # ── 日收益序列 ────────────────────────
        if daily_pnls:
            returns = np.array([d.pnl for d in daily_pnls])
        else:
            returns = np.diff(equity_curve) / np.array(equity_curve[:-1])
            returns = np.nan_to_num(returns, nan=0.0, posinf=0.0, neginf=0.0)

        if len(returns) > 0 and returns.std() > 0:
            # 夏普比率
            metrics.sharpe = (returns.mean() / returns.std()) * np.sqrt(252)

            # Sortino
            downside = returns[returns < 0]
            if len(downside) > 0 and downside.std() > 0:
                metrics.sortino = (returns.mean() / downside.std()) * np.sqrt(252)

        # ── 回撤 ──────────────────────────────
        if len(equity_curve) > 0:
            peak = np.maximum.accumulate(np.array(equity_curve))
            drawdown = (np.array(equity_curve) - peak) / peak
            metrics.max_drawdown = abs(float(np.min(drawdown)))

            # Calmar
            if metrics.max_drawdown > 0:
                metrics.calmar = metrics.annual_return / metrics.max_drawdown

        # ── 交易统计 ──────────────────────────
        if trades:
            metrics.total_trades = len(trades)
            trade_pnls = [t.pnl for t in trades]
            wins = [p for p in trade_pnls if p > 0]
            losses = [p for p in trade_pnls if p <= 0]

            metrics.win_rate = len(wins) / len(trades) if trades else 0

            if losses and sum(losses) != 0:
                metrics.profit_factor = sum(wins) / abs(sum(losses))

            if wins:
                metrics.avg_win = np.mean(wins)
            if losses:
                metrics.avg_loss = np.mean(losses)

            if metrics.avg_loss != 0:
                metrics.win_loss_ratio = abs(metrics.avg_win / metrics.avg_loss)

            metrics.expectancy = np.mean(trade_pnls) if trade_pnls else 0

        return metrics
