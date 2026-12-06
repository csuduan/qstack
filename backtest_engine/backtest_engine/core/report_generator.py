"""
回测报告生成器
生成 HTML 报告，包含可视化图表
"""

import base64
import io
from datetime import datetime
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")  # 无GUI环境
import matplotlib.pyplot as plt

from ..models.schemas import BacktestResult, DailyPnl, TradeRecord


class ReportGenerator:
    """
    回测报告生成器
    生成包含图表的 HTML 报告
    """

    def __init__(self, output_dir: Path):
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def generate(self, result: BacktestResult, strategy_name: str = "strategy") -> Path:
        """
        生成完整回测报告

        Returns:
            报告文件路径
        """
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        report_dir = self.output_dir / f"{strategy_name}_{timestamp}"
        report_dir.mkdir(parents=True, exist_ok=True)

        # 生成各个图表
        charts = {}

        if result.equity_curve and len(result.equity_curve) > 1:
            charts["equity"] = self._plot_equity_curve(result.equity_curve)
            charts["drawdown"] = self._plot_drawdown(result.equity_curve)

        if result.daily_pnl and len(result.daily_pnl) > 0:
            charts["daily_pnl"] = self._plot_daily_pnl(result.daily_pnl)
            charts["monthly"] = self._plot_monthly_heatmap(result.daily_pnl)

        if result.trades and len(result.trades) > 0:
            charts["trade_dist"] = self._plot_trade_distribution(result.trades)

        # 生成 HTML
        html = self._build_html(result, strategy_name, charts)

        report_path = report_dir / "report.html"
        report_path.write_text(html, encoding="utf-8")

        return report_path

    def _fig_to_base64(self, fig) -> str:
        """将 matplotlib figure 转为 base64 图片"""
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=100, bbox_inches="tight")
        buf.seek(0)
        img_base64 = base64.b64encode(buf.read()).decode("utf-8")
        plt.close(fig)
        return img_base64

    def _plot_equity_curve(self, equity_curve: list[float]) -> str:
        """资金曲线图"""
        fig, ax = plt.subplots(figsize=(10, 5))
        ax.plot(equity_curve, color="#2196F3", linewidth=1.2)
        ax.fill_between(range(len(equity_curve)), equity_curve, alpha=0.1, color="#2196F3")
        ax.set_title("Equity Curve", fontsize=14, fontweight="bold")
        ax.set_xlabel("Trading Days")
        ax.set_ylabel("Equity")
        ax.grid(True, alpha=0.3)
        return self._fig_to_base64(fig)

    def _plot_drawdown(self, equity_curve: list[float]) -> str:
        """回撤图"""
        arr = np.array(equity_curve)
        peak = np.maximum.accumulate(arr)
        drawdown = (arr - peak) / peak * 100

        fig, ax = plt.subplots(figsize=(10, 4))
        ax.fill_between(range(len(drawdown)), drawdown, 0, color="#F44336", alpha=0.4)
        ax.plot(drawdown, color="#F44336", linewidth=0.8)
        ax.set_title("Drawdown", fontsize=14, fontweight="bold")
        ax.set_xlabel("Trading Days")
        ax.set_ylabel("Drawdown (%)")
        ax.grid(True, alpha=0.3)
        return self._fig_to_base64(fig)

    def _plot_daily_pnl(self, daily_pnls: list[DailyPnl]) -> str:
        """日收益柱状图"""
        pnls = [d.pnl for d in daily_pnls]
        colors = ["#4CAF50" if p >= 0 else "#F44336" for p in pnls]

        fig, ax = plt.subplots(figsize=(12, 4))
        ax.bar(range(len(pnls)), pnls, color=colors, alpha=0.7, width=1)
        ax.axhline(y=0, color="black", linewidth=0.5)
        ax.set_title("Daily PnL", fontsize=14, fontweight="bold")
        ax.set_xlabel("Trading Days")
        ax.set_ylabel("PnL")
        ax.grid(True, alpha=0.3, axis="y")
        return self._fig_to_base64(fig)

    def _plot_monthly_heatmap(self, daily_pnls: list[DailyPnl]) -> str | None:
        """月度收益热力图"""
        if not daily_pnls:
            return None

        # 按年月聚合
        monthly_returns = {}
        for d in daily_pnls:
            try:
                dt = datetime.strptime(d.date, "%Y-%m-%d")
                key = (dt.year, dt.month)
                monthly_returns[key] = monthly_returns.get(key, 0) + d.pnl
            except Exception:
                pass

        if not monthly_returns:
            return None

        years = sorted({k[0] for k in monthly_returns})
        months = range(1, 13)

        data = np.zeros((len(years), 12))
        for i, year in enumerate(years):
            for j, month in enumerate(months):
                data[i, j] = monthly_returns.get((year, month), 0)

        fig, ax = plt.subplots(figsize=(10, len(years) * 0.8 + 1))
        im = ax.imshow(data, cmap="RdYlGn", aspect="auto")

        ax.set_xticks(range(12))
        ax.set_xticklabels(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])
        ax.set_yticks(range(len(years)))
        ax.set_yticklabels(years)
        ax.set_title("Monthly PnL Heatmap", fontsize=14, fontweight="bold")

        # 在每个格子里标注数值
        for i in range(len(years)):
            for j in range(12):
                val = data[i, j]
                if val != 0:
                    ax.text(
                        j,
                        i,
                        f"{val:.0f}",
                        ha="center",
                        va="center",
                        fontsize=8,
                        color="white" if abs(val) > data.std() else "black",
                    )

        plt.colorbar(im, ax=ax)
        return self._fig_to_base64(fig)

    def _plot_trade_distribution(self, trades: list[TradeRecord]) -> str:
        """交易盈亏分布"""
        pnls = [t.pnl for t in trades if hasattr(t, "pnl")]
        if not pnls:
            pnls = [0] * len(trades)

        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4))

        # 左：盈亏分布直方图
        colors = ["#4CAF50" if p >= 0 else "#F44336" for p in pnls]
        ax1.bar(range(len(pnls)), sorted(pnls), color=sorted(colors, key=lambda c: c == "#4CAF50"), alpha=0.7)
        ax1.axhline(y=0, color="black", linewidth=0.5)
        ax1.set_title("Trade PnL (Sorted)", fontsize=12, fontweight="bold")
        ax1.set_xlabel("Trade #")
        ax1.set_ylabel("PnL")
        ax1.grid(True, alpha=0.3, axis="y")

        # 右：盈亏饼图
        wins = sum(1 for p in pnls if p > 0)
        losses = sum(1 for p in pnls if p <= 0)
        ax2.pie(
            [wins, losses],
            labels=[f"Win ({wins})", f"Loss ({losses})"],
            colors=["#4CAF50", "#F44336"],
            autopct="%1.1f%%",
            startangle=90,
        )
        ax2.set_title("Win/Loss Ratio", fontsize=12, fontweight="bold")

        return self._fig_to_base64(fig)

    def _build_html(self, result: BacktestResult, strategy_name: str, charts: dict) -> str:
        """组装 HTML 报告"""
        m = result.metrics

        # 指标表格行
        metrics_rows = ""
        for name, value in [
            ("Sharpe Ratio", f"{m.sharpe:.2f}"),
            ("Max Drawdown", f"{m.max_drawdown:.2%}"),
            ("Total Return", f"{m.total_return:.2%}"),
            ("Annual Return", f"{m.annual_return:.2%}"),
            ("Win Rate", f"{m.win_rate:.2%}"),
            ("Profit Factor", f"{m.profit_factor:.2f}"),
            ("Total Trades", str(m.total_trades)),
            ("Avg Win", f"{m.avg_win:.2f}"),
            ("Avg Loss", f"{m.avg_loss:.2f}"),
            ("Expectancy", f"{m.expectancy:.2f}"),
        ]:
            metrics_rows += f"""
            <tr>
                <td style="padding:8px 16px;border-bottom:1px solid #eee;font-weight:500">{name}</td>
                <td style="padding:8px 16px;border-bottom:1px solid #eee;text-align:right;font-family:monospace">{value}</td>
            </tr>"""

        # 图表区域
        chart_sections = ""
        for title, img_data in charts.items():
            chart_title = {
                "equity": "Equity Curve",
                "drawdown": "Drawdown",
                "daily_pnl": "Daily PnL",
                "monthly": "Monthly Heatmap",
                "trade_dist": "Trade Distribution",
            }.get(title, title)
            chart_sections += f"""
            <div style="margin:30px 0">
                <h3 style="color:#333;border-left:4px solid #2196F3;padding-left:12px">{chart_title}</h3>
                <img src="data:image/png;base64,{img_data}" style="max-width:100%;border:1px solid #ddd;border-radius:4px">
            </div>"""

        # 交易明细表格（前20笔）
        trade_rows = ""
        for t in result.trades[:20]:
            pnl_str = f"{t.pnl:.2f}" if hasattr(t, "pnl") else "-"
            color = "color:#4CAF50" if hasattr(t, "pnl") and t.pnl > 0 else "color:#F44336"
            trade_rows += f"""
            <tr>
                <td style="padding:6px 12px;border-bottom:1px solid #eee;font-size:13px">{t.symbol}</td>
                <td style="padding:6px 12px;border-bottom:1px solid #eee;font-size:13px">{t.direction}</td>
                <td style="padding:6px 12px;border-bottom:1px solid #eee;font-size:13px;text-align:right">{t.size}</td>
                <td style="padding:6px 12px;border-bottom:1px solid #eee;font-size:13px;text-align:right">{t.price:.2f}</td>
                <td style="padding:6px 12px;border-bottom:1px solid #eee;font-size:13px;text-align:right;{color}">{pnl_str}</td>
            </tr>"""

        return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <title>QuantStack Backtest Report — {strategy_name}</title>
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; margin:0; padding:0; background:#f5f5f5 }}
        .container {{ max-width:1100px; margin:0 auto; padding:20px }}
        .header {{ background:linear-gradient(135deg, #1976D2, #2196F3); color:white; padding:30px; border-radius:8px; margin-bottom:20px }}
        .header h1 {{ margin:0; font-size:28px }}
        .header p {{ margin:8px 0 0; opacity:0.9 }}
        .card {{ background:white; border-radius:8px; padding:24px; margin-bottom:20px; box-shadow:0 1px 3px rgba(0,0,0,0.1) }}
        .metrics-table {{ width:100%; border-collapse:collapse }}
        .metrics-table tr:hover {{ background:#f8f9fa }}
        .status-completed {{ color:#4CAF50; font-weight:bold }}
        .status-failed {{ color:#F44336; font-weight:bold }}
        .trade-table {{ width:100%; border-collapse:collapse; font-size:14px }}
        .trade-table th {{ background:#f5f5f5; padding:8px 12px; text-align:left; font-size:13px; color:#666 }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>📊 QuantStack Backtest Report</h1>
            <p>Strategy: <b>{strategy_name}</b> | Job ID: {result.job_id} | Status: <span class="status-{result.status}">{result.status.upper()}</span></p>
        </div>

        <div class="card">
            <h2 style="margin-top:0;color:#333">Performance Metrics</h2>
            <table class="metrics-table">
                {metrics_rows}
            </table>
        </div>

        <div class="card">
            <h2 style="margin-top:0;color:#333">Charts</h2>
            {chart_sections}
        </div>

        <div class="card">
            <h2 style="margin-top:0;color:#333">Trades (Top 20)</h2>
            <table class="trade-table">
                <tr>
                    <th>Symbol</th>
                    <th>Direction</th>
                    <th style="text-align:right">Size</th>
                    <th style="text-align:right">Price</th>
                    <th style="text-align:right">PnL</th>
                </tr>
                {trade_rows}
            </table>
            {f"<p style='color:#999;font-size:13px'>... and {len(result.trades) - 20} more trades</p>" if len(result.trades) > 20 else ""}
        </div>

        <div style="text-align:center;color:#999;font-size:12px;padding:20px">
            Generated by QuantStack Backtest Engine at {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
        </div>
    </div>
</body>
</html>"""
