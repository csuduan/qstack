"""
产物构建器

按 SPEC FR-012 生成策略产物：
    strategies/{strategy_name}/
    ├── strategy.py
    ├── params.yaml
    └── README.md

并调用回测引擎生成报告，将关键指标写回 params.yaml。
"""

import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

import yaml


@dataclass
class ArtifactPaths:
    strategy_dir: Path
    strategy_py: Path
    params_yaml: Path
    readme_md: Path
    report_url: Optional[str] = None


class ArtifactBuilder:
    """策略产物构建器"""

    def __init__(
        self,
        strategies_dir: Optional[Path] = None,
        backtest_url: str = "http://localhost:8080",
    ):
        self.strategies_dir = strategies_dir or Path("/opt/dev/qstack/strategies")
        self.backtest_url = backtest_url

    def build(
        self,
        strategy_name: str,
        strategy_code: str,
        symbol: str,
        start: str,
        end: str,
        strategy_type: str,
        optimized_params: Optional[Dict[str, Any]] = None,
        seasonal_report: str = "",
    ) -> ArtifactPaths:
        """构建完整策略产物"""
        strategy_dir = self.strategies_dir / strategy_name
        strategy_dir.mkdir(parents=True, exist_ok=True)

        # 1. 写入 strategy.py
        strategy_py = strategy_dir / "strategy.py"
        strategy_py.write_text(strategy_code, encoding="utf-8")

        # 2. 运行回测获取指标
        backtest_result = self._run_backtest(
            strategy_code=strategy_code,
            strategy_name=strategy_name,
            symbol=symbol,
            start=start,
            end=end,
            params=optimized_params or {},
        )

        # 3. 写入 params.yaml
        params = optimized_params or {}
        params_yaml = strategy_dir / "params.yaml"
        params_content = self._build_params_yaml(
            strategy_name=strategy_name,
            strategy_type=strategy_type,
            symbol=symbol,
            start=start,
            end=end,
            params=params,
            backtest_result=backtest_result,
        )
        params_yaml.write_text(params_content, encoding="utf-8")

        # 4. 写入 README.md
        readme_md = strategy_dir / "README.md"
        readme_content = self._build_readme(
            strategy_name=strategy_name,
            strategy_type=strategy_type,
            symbol=symbol,
            start=start,
            end=end,
            params=params,
            backtest_result=backtest_result,
            seasonal_report=seasonal_report,
        )
        readme_md.write_text(readme_content, encoding="utf-8")

        return ArtifactPaths(
            strategy_dir=strategy_dir,
            strategy_py=strategy_py,
            params_yaml=params_yaml,
            readme_md=readme_md,
            report_url=backtest_result.get("report_url"),
        )

    def _run_backtest(
        self,
        strategy_code: str,
        strategy_name: str,
        symbol: str,
        start: str,
        end: str,
        params: Dict[str, Any],
    ) -> Dict[str, Any]:
        """运行回测，优先直接调用 BacktestEngine，否则走 HTTP 客户端"""
        try:
            return self._run_backtest_direct(
                strategy_code, strategy_name, symbol, start, end, params
            )
        except Exception:
            return self._run_backtest_client(
                strategy_code, strategy_name, symbol, start, end, params
            )

    def _run_backtest_direct(
        self,
        strategy_code: str,
        strategy_name: str,
        symbol: str,
        start: str,
        end: str,
        params: Dict[str, Any],
    ) -> Dict[str, Any]:
        from backtest_engine.core.backtest_engine import BacktestEngine
        from backtest_engine.models.schemas import BacktestRequest, DataConfig, ExecutionConfig

        request = BacktestRequest(
            strategy_code=strategy_code,
            params={**params, "name": strategy_name},
            data_config=DataConfig(symbols=[symbol], start=start, end=end, freq="1d"),
            execution_config=ExecutionConfig(),
        )
        engine = BacktestEngine(request)
        result = engine.run()
        return result.model_dump()

    def _run_backtest_client(
        self,
        strategy_code: str,
        strategy_name: str,
        symbol: str,
        start: str,
        end: str,
        params: Dict[str, Any],
    ) -> Dict[str, Any]:
        from harness_agent.core.backtest_client import BacktestEngineClient

        client = BacktestEngineClient(base_url=self.backtest_url)
        try:
            resp = client.submit_backtest(
                strategy_code=strategy_code,
                symbols=[symbol],
                start=start,
                end=end,
                params={**params, "name": strategy_name},
            )
            return client.poll_until_complete(resp["job_id"])
        finally:
            client.close()

    def _build_params_yaml(
        self,
        strategy_name: str,
        strategy_type: str,
        symbol: str,
        start: str,
        end: str,
        params: Dict[str, Any],
        backtest_result: Dict[str, Any],
    ) -> str:
        metrics = backtest_result.get("metrics", {}) or {}
        risk = self._build_risk_check(params, metrics)

        data = {
            "strategy": {
                "name": strategy_name,
                "version": "1.0.0",
                "author": "agent_research",
                "created_at": datetime.now().isoformat(),
                "status": "research",
                "type": strategy_type,
                "symbol": symbol,
            },
            "parameters": {
                "long_months": params.get("long_months", [4, 5, 6]),
                "short_months": params.get("short_months", [1, 2, 12]),
                "position_pct": params.get("position_pct", 0.15),
                "stop_loss_pct": params.get("stop_loss_pct", 0.03),
                "take_profit_pct": params.get("take_profit_pct", 0.05),
            },
            "backtest": {
                "period": f"{start} ~ {end}",
                "initial_capital": 1_000_000,
                "commission": 0.0001,
                "slippage": 0.0002,
                "metrics": {
                    "sharpe": metrics.get("sharpe", 0.0),
                    "max_drawdown": metrics.get("max_drawdown", 0.0),
                    "win_rate": metrics.get("win_rate", 0.0),
                    "profit_factor": metrics.get("profit_factor", 0.0),
                    "total_return": metrics.get("total_return", 0.0),
                    "total_trades": metrics.get("total_trades", 0),
                },
                "report_url": backtest_result.get("report_url"),
            },
            "risk_check": risk,
        }
        return yaml.safe_dump(data, sort_keys=False, allow_unicode=True)

    def _build_readme(
        self,
        strategy_name: str,
        strategy_type: str,
        symbol: str,
        start: str,
        end: str,
        params: Dict[str, Any],
        backtest_result: Dict[str, Any],
        seasonal_report: str,
    ) -> str:
        metrics = backtest_result.get("metrics", {}) or {}
        lines = [
            f"# {strategy_name}",
            "",
            f"**策略类型**: {strategy_type}",
            f"**标的**: {symbol}",
            f"**回测区间**: {start} ~ {end}",
            f"**生成时间**: {datetime.now().isoformat()}",
            "",
            "## 策略说明",
            "",
            "本策略由 agent_research 自动生成。",
            "",
            "## 参数",
            "",
            "```yaml",
            yaml.safe_dump(params, allow_unicode=True).strip(),
            "```",
            "",
            "## 回测指标",
            "",
            "| 指标 | 数值 |",
            "|------|------|",
            f"| Sharpe | {metrics.get('sharpe', 0.0):.2f} |",
            f"| 最大回撤 | {metrics.get('max_drawdown', 0.0):.2%} |",
            f"| 胜率 | {metrics.get('win_rate', 0.0):.2%} |",
            f"| 盈亏比 | {metrics.get('profit_factor', 0.0):.2f} |",
            f"| 总收益 | {metrics.get('total_return', 0.0):.2%} |",
            f"| 总交易次数 | {metrics.get('total_trades', 0)} |",
            "",
        ]
        if seasonal_report:
            lines.extend(["## 季节性分析", "", seasonal_report, ""])
        if backtest_result.get("report_url"):
            lines.extend(["## 回测报告", "", f"- {backtest_result['report_url']}", ""])
        return "\n".join(lines)

    def _build_risk_check(self, params: Dict[str, Any], metrics: Dict[str, Any]) -> Dict[str, Any]:
        margin_usage_max = params.get("margin_usage_max", 0.45)
        single_position_max = params.get("position_pct", 0.15)
        daily_loss_limit = params.get("daily_loss_limit", 0.02)
        max_drawdown = metrics.get("max_drawdown", 0.0)

        passed = (
            single_position_max <= 0.2
            and max_drawdown < 0.20
        )

        return {
            "margin_usage_max": margin_usage_max,
            "single_position_max": single_position_max,
            "daily_loss_limit": daily_loss_limit,
            "max_drawdown_observed": max_drawdown,
            "passed": passed,
        }
