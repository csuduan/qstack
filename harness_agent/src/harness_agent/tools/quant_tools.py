"""
量化交易专用工具集
与 PRD 计算方案和架构设计对接

包含：
- 回测引擎调用（通过 BacktestEngineClient）
- 风险指标计算
- 策略参数管理
- 数据查询（行情/基本面）
"""

import json
from pathlib import Path
from typing import Optional, Dict, Any

from ..core.tool_base import BaseTool, ToolDefinition, ToolResult
from ..core.backtest_client import BacktestEngineClient


class BacktestSubmitTool(BaseTool):
    """提交回测任务到回测引擎"""

    def __init__(self, client: BacktestEngineClient):
        self.client = client

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="backtest_submit",
            description="Submit a backtest job to the backtest engine. Returns a job_id to track.",
            input_schema={
                "type": "object",
                "properties": {
                    "strategy_code": {"type": "string", "description": "Strategy Python code or file path"},
                    "params": {"type": "object", "description": "Strategy parameters"},
                    "symbols": {"type": "array", "items": {"type": "string"}, "description": "List of symbols to backtest"},
                    "start": {"type": "string", "description": "Start date (YYYY-MM-DD)"},
                    "end": {"type": "string", "description": "End date (YYYY-MM-DD)"},
                    "freq": {"type": "string", "enum": ["tick", "1min", "5min", "1d"], "default": "1d"},
                    "initial_capital": {"type": "number", "default": 1000000},
                    "commission": {"type": "number", "default": 0.0001},
                    "slippage": {"type": "number", "default": 0.0002},
                },
                "required": ["strategy_code", "symbols", "start", "end"],
            },
        )

    def execute(self, **kwargs) -> ToolResult:
        try:
            result = self.client.submit_backtest(**kwargs)
            return ToolResult(content=json.dumps(result, indent=2))
        except Exception as e:
            return ToolResult(content="", success=False, error=f"Failed to submit backtest: {e}")


class BacktestResultTool(BaseTool):
    """获取回测结果"""

    def __init__(self, client: BacktestEngineClient):
        self.client = client

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="backtest_result",
            description="Get backtest result by job_id. Use this after backtest_submit to check results.",
            input_schema={
                "type": "object",
                "properties": {
                    "job_id": {"type": "string"},
                    "wait": {"type": "boolean", "default": False, "description": "Wait for completion"},
                },
                "required": ["job_id"],
            },
        )

    def execute(self, job_id: str, wait: bool = False, **kwargs) -> ToolResult:
        try:
            if wait:
                result = self.client.poll_until_complete(job_id)
            else:
                result = self.client.get_result(job_id)
            return ToolResult(content=json.dumps(result, indent=2, default=str))
        except Exception as e:
            return ToolResult(content="", success=False, error=str(e))


class OptimizeSubmitTool(BaseTool):
    """提交参数优化任务"""

    def __init__(self, client: BacktestEngineClient):
        self.client = client

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="optimize_submit",
            description="Submit a parameter optimization job. Supports grid search.",
            input_schema={
                "type": "object",
                "properties": {
                    "strategy_code": {"type": "string"},
                    "param_space": {"type": "object", "description": "Dict of param name -> list of values"},
                    "symbols": {"type": "array", "items": {"type": "string"}},
                    "start": {"type": "string"},
                    "end": {"type": "string"},
                    "method": {"type": "string", "enum": ["grid", "genetic", "bayesian"], "default": "grid"},
                    "objective": {"type": "string", "enum": ["sharpe", "calmar", "total_return"], "default": "sharpe"},
                },
                "required": ["strategy_code", "param_space", "symbols", "start", "end"],
            },
        )

    def execute(self, **kwargs) -> ToolResult:
        try:
            result = self.client.submit_optimization(**kwargs)
            return ToolResult(content=json.dumps(result, indent=2))
        except Exception as e:
            return ToolResult(content="", success=False, error=str(e))


class RiskCalcTool(BaseTool):
    """计算风险指标"""

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="risk_calc",
            description="Calculate risk metrics from a PnL series or trade list.",
            input_schema={
                "type": "object",
                "properties": {
                    "pnl_series": {"type": "array", "items": {"type": "number"}, "description": "Daily PnL values"},
                    "trades": {"type": "array", "description": "List of trade dicts with 'pnl' field"},
                    "confidence": {"type": "number", "default": 0.95},
                },
            },
        )

    def execute(self, pnl_series: list = None, trades: list = None,
                confidence: float = 0.95, **kwargs) -> ToolResult:
        try:
            import numpy as np

            if trades and not pnl_series:
                pnl_series = [t["pnl"] for t in trades if "pnl" in t]

            if not pnl_series or len(pnl_series) < 2:
                return ToolResult(content="", success=False, error="Need at least 2 PnL values")

            returns = np.array(pnl_series)

            # 基础指标
            total_return = (returns[-1] / returns[0]) - 1 if returns[0] != 0 else 0

            # 夏普比率
            ret_changes = np.diff(returns) / returns[:-1]
            sharpe = 0.0
            if ret_changes.std() > 0:
                sharpe = ret_changes.mean() / ret_changes.std() * np.sqrt(252)

            # 最大回撤
            peak = np.maximum.accumulate(returns)
            drawdown = (returns - peak) / peak
            max_dd = drawdown.min()

            # VaR (历史模拟法)
            var = np.percentile(ret_changes, (1 - confidence) * 100) if len(ret_changes) > 0 else 0

            # 胜率
            wins = sum(1 for r in ret_changes if r > 0)
            win_rate = wins / len(ret_changes) if len(ret_changes) > 0 else 0

            result = {
                "sharpe": round(sharpe, 2),
                "max_drawdown": round(abs(max_dd), 4),
                "total_return": round(total_return, 4),
                "win_rate": round(win_rate, 2),
                "VaR_" + str(int(confidence * 100)): round(var, 4),
                "sample_size": len(returns),
            }
            return ToolResult(content=json.dumps(result, indent=2))

        except ImportError:
            return ToolResult(content="", success=False, error="numpy required for risk calculations")
        except Exception as e:
            return ToolResult(content="", success=False, error=str(e))


class StrategyParamsTool(BaseTool):
    """策略参数管理"""

    def __init__(self, strategies_dir: Path):
        self.strategies_dir = strategies_dir
        self.strategies_dir.mkdir(parents=True, exist_ok=True)

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="strategy_params",
            description="Read or write strategy parameters (params.yaml).",
            input_schema={
                "type": "object",
                "properties": {
                    "strategy_name": {"type": "string"},
                    "action": {"type": "string", "enum": ["read", "write"]},
                    "params": {"type": "object", "description": "Parameters to write (for action=write)"},
                },
                "required": ["strategy_name", "action"],
            },
        )

    def execute(self, strategy_name: str, action: str, params: dict = None, **kwargs) -> ToolResult:
        import yaml

        params_path = self.strategies_dir / strategy_name / "params.yaml"

        if action == "read":
            if not params_path.exists():
                return ToolResult(content="", success=False, error=f"Strategy {strategy_name} not found")
            content = params_path.read_text()
            return ToolResult(content=content)

        elif action == "write":
            if not params:
                return ToolResult(content="", success=False, error="params required for write")
            params_path.parent.mkdir(parents=True, exist_ok=True)
            params_path.write_text(yaml.dump(params, default_flow_style=False, allow_unicode=True))
            return ToolResult(content=f"Wrote params for {strategy_name}")

        return ToolResult(content="", success=False, error=f"Unknown action: {action}")


class DataQueryTool(BaseTool):
    """数据查询工具 — 统一接入 tqsdk / ricequant"""

    def __init__(self, data_service=None):
        from ..core.data_service import get_data_service
        self.data_service = data_service or get_data_service()

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="data_query",
            description=(
                "Query market data from connected data providers (tqsdk, ricequant). "
                "Returns OHLCV, quote snapshot, or contract info. "
                "Use symbol format like 'SHFE.rb2608' for futures or '000001.XSHE' for stocks."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "symbol": {"type": "string"},
                    "data_type": {
                        "type": "string",
                        "enum": ["ohlcv", "quote", "contract_info"],
                        "default": "ohlcv",
                    },
                    "start": {"type": "string"},
                    "end": {"type": "string"},
                    "freq": {"type": "string", "default": "1d"},
                    "fields": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Optional fields to return for ohlcv",
                    },
                },
                "required": ["symbol"],
            },
        )

    def execute(
        self,
        symbol: str,
        data_type: str = "ohlcv",
        start: str = None,
        end: str = None,
        freq: str = "1d",
        fields: list = None,
        **kwargs,
    ) -> ToolResult:
        try:
            if data_type == "ohlcv":
                df = self.data_service.get_ohlcv(symbol, start=start, end=end, freq=freq, fields=fields)
                # 返回 CSV 格式，便于 LLM 阅读
                csv_text = df.head(50).to_csv()
                meta = f"rows: {len(df)}, columns: {list(df.columns)}\n"
                return ToolResult(content=meta + csv_text)

            elif data_type == "quote":
                quote = self.data_service.get_quote(symbol)
                return ToolResult(content=json.dumps(quote, indent=2, default=str))

            elif data_type == "contract_info":
                info = self.data_service.get_contract_info(symbol)
                return ToolResult(content=json.dumps(info, indent=2, default=str))

            else:
                return ToolResult(content="", success=False, error=f"Unknown data_type: {data_type}")

        except Exception as e:
            return ToolResult(content="", success=False, error=f"Data query failed: {e}")
