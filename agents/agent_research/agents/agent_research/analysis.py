"""
策略研究分析模块

包含：
- 季节性分析
- 简单因子分析（IC/IR 占位）
- 参数优化（调用回测引擎做网格搜索）
"""

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd


@dataclass
class SeasonalProfile:
    """季节性分析结果"""

    monthly_returns: dict[int, float] = field(default_factory=dict)
    best_months: list[int] = field(default_factory=list)
    worst_months: list[int] = field(default_factory=list)
    report: str = ""


@dataclass
class FactorProfile:
    """因子分析结果（占位，后续接入真实因子）"""

    factors: dict[str, float] = field(default_factory=dict)
    report: str = ""


@dataclass
class OptimizationResult:
    """参数优化结果"""

    best_params: dict[str, Any] = field(default_factory=dict)
    best_metrics: dict[str, float] = field(default_factory=dict)
    all_results: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None


class DataLoader:
    """数据加载器：优先使用数据服务，回退到 mock 数据"""

    def __init__(self, use_mock: bool = False):
        self.use_mock = use_mock

    def load_ohlcv(
        self,
        symbol: str,
        start: str,
        end: str,
        freq: str = "1d",
    ) -> pd.DataFrame:
        if not self.use_mock:
            try:
                from harness_agent.core.data_service import get_data_service

                ds = get_data_service()
                df = ds.get_ohlcv(symbol, start=start, end=end, freq=freq)
                if df is not None and len(df) > 0:
                    return df
            except Exception:
                pass  # fallback to mock
        return self._generate_mock_ohlcv(symbol, start, end)

    def _generate_mock_ohlcv(self, symbol: str, start: str, end: str) -> pd.DataFrame:
        """生成模拟日线数据"""
        np.random.seed(42)
        dates = pd.date_range(start=start, end=end, freq="B")  # 工作日
        base_price = 3500 if "rb" in symbol.lower() else 50000

        prices = [base_price]
        for _ in range(1, len(dates)):
            ret = np.random.normal(0.0002, 0.015)
            prices.append(prices[-1] * (1 + ret))

        df = pd.DataFrame(
            {
                "open": prices,
                "high": [p * (1 + abs(np.random.normal(0, 0.005))) for p in prices],
                "low": [p * (1 - abs(np.random.normal(0, 0.005))) for p in prices],
                "close": prices,
                "volume": np.random.randint(10000, 100000, size=len(dates)),
            },
            index=dates,
        )
        return df


class SeasonalAnalyzer:
    """季节性分析器"""

    def analyze(self, df: pd.DataFrame) -> SeasonalProfile:
        """计算月度收益率分布并识别最佳/最差月份"""
        df = df.copy()
        if "close" not in df.columns:
            raise ValueError("DataFrame must contain 'close' column")

        df["month"] = df.index.month
        df["daily_ret"] = df["close"].pct_change()

        monthly = df.groupby("month")["daily_ret"].mean()
        monthly_returns = {int(m): round(float(r), 6) for m, r in monthly.items()}

        # 按收益率排序
        sorted_months = sorted(monthly_returns.items(), key=lambda x: x[1], reverse=True)
        best = [m for m, _ in sorted_months[:3]]
        worst = [m for m, _ in sorted_months[-3:]]

        report_lines = [
            "## 季节性分析报告",
            "",
            "| 月份 | 日均收益率 |",
            "|------|-----------|",
        ]
        for m in range(1, 13):
            ret = monthly_returns.get(m, 0.0)
            marker = ""
            if m in best:
                marker = " ★ 偏多"
            elif m in worst:
                marker = " ☆ 偏空"
            report_lines.append(f"| {m:02d} | {ret:.4%}{marker} |")
        report_lines.extend(
            [
                "",
                f"最佳做多月份：{best}",
                f"最佳做空月份：{worst}",
            ]
        )

        return SeasonalProfile(
            monthly_returns=monthly_returns,
            best_months=best,
            worst_months=worst,
            report="\n".join(report_lines),
        )


class FactorAnalyzer:
    """因子分析器（当前为占位实现）"""

    def analyze(self, df: pd.DataFrame) -> FactorProfile:
        # 未来可接入 IC/IR、相关性矩阵等
        return FactorProfile(
            factors={"momentum_5d": 0.0, "momentum_20d": 0.0},
            report="因子分析模块已预留，待接入真实因子数据。",
        )


class ParameterOptimizer:
    """参数优化器：调用回测引擎执行网格搜索"""

    def __init__(self, backtest_url: str = "http://localhost:8080"):
        self.backtest_url = backtest_url

    def optimize(
        self,
        strategy_code: str,
        param_space: dict[str, list[Any]],
        symbol: str,
        start: str,
        end: str,
        objective: str = "sharpe",
    ) -> OptimizationResult:
        """网格搜索参数空间"""
        try:
            from harness_agent.core.backtest_client import BacktestEngineClient
        except ImportError:
            # 如果无法导入，返回空结果
            return OptimizationResult()

        try:
            client = BacktestEngineClient(base_url=self.backtest_url)
            try:
                opt_resp = client.submit_optimization(
                    strategy_code=strategy_code,
                    param_space=param_space,
                    symbols=[symbol],
                    start=start,
                    end=end,
                    method="grid",
                    objective=objective,
                )
                job_id = opt_resp.get("job_id") if opt_resp else None
                if not job_id:
                    return OptimizationResult()
                result = client.poll_until_complete(job_id, interval=1.0, max_wait=300.0)

                best_params = result.get("best_params") or {}
                best_metrics = {}
                bm = result.get("best_metrics")
                if bm:
                    best_metrics = {k: v for k, v in bm.items() if isinstance(v, (int, float, str))}
                all_results = result.get("all_results") or []

                return OptimizationResult(
                    best_params=best_params,
                    best_metrics=best_metrics,
                    all_results=all_results,
                )
            finally:
                client.close()
        except Exception as e:
            # 回测引擎不可用时返回空优化结果，不影响后续产物生成
            return OptimizationResult(error=str(e))

    def suggest_param_space(self, strategy_type: str) -> dict[str, list[Any]]:
        """根据策略类型推荐默认参数空间"""
        if strategy_type == "seasonal":
            return {
                "position_pct": [0.1, 0.15, 0.2],
                "stop_loss_pct": [0.02, 0.03, 0.05],
            }
        if strategy_type == "momentum":
            return {
                "lookback": [10, 20, 30],
                "position_pct": [0.1, 0.2],
            }
        return {
            "position_pct": [0.1, 0.15, 0.2],
            "stop_loss_pct": [0.02, 0.03],
        }
