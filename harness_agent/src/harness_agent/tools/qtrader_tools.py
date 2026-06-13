"""
qtrader 工具组 — 部署 + 监控合并

通过 qtrader Manager REST API 实现：
- 策略控制（启停、参数更新、状态查询）
- 账户/持仓/订单/成交/告警监控

不订阅 WebSocket，纯 REST 轮询。
"""

import json
from typing import Optional

from ..core.tool_base import BaseTool, ToolDefinition, ToolResult
from ..core.qtrader_client import QTraderClient, get_qtrader_client


def _json_dump(data) -> str:
    """统一 JSON 输出格式"""
    return json.dumps(data, indent=2, default=str, ensure_ascii=False)


class QTraderHealthTool(BaseTool):
    """检查 qtrader Manager 健康状态"""

    def __init__(self, client: Optional[QTraderClient] = None):
        self.client = client or get_qtrader_client()

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="qtrader_health",
            description="Check qtrader Manager health and authentication status.",
            input_schema={"type": "object", "properties": {}},
        )

    def execute(self, **kwargs) -> ToolResult:
        try:
            ok = self.client.health_check()
            if not ok:
                return ToolResult(content="", success=False, error="qtrader Manager health check failed")
            # 尝试登录验证
            token = self.client.login()
            return ToolResult(content=f"qtrader Manager is healthy. Login OK, token prefix: {token[:20]}...")
        except Exception as e:
            return ToolResult(content="", success=False, error=f"qtrader health/login failed: {e}")


class QTraderAccountsTool(BaseTool):
    """查询所有账户资金状态"""

    def __init__(self, client: Optional[QTraderClient] = None):
        self.client = client or get_qtrader_client()

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="qtrader_accounts",
            description="Query all qtrader accounts balance, available, margin, PnL.",
            input_schema={"type": "object", "properties": {}},
        )

    def execute(self, **kwargs) -> ToolResult:
        try:
            accounts = self.client.list_accounts()
            return ToolResult(content=_json_dump(accounts))
        except Exception as e:
            return ToolResult(content="", success=False, error=str(e))


class QTraderPositionsTool(BaseTool):
    """查询指定账户持仓"""

    def __init__(self, client: Optional[QTraderClient] = None):
        self.client = client or get_qtrader_client()

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="qtrader_positions",
            description="Query positions for a specific qtrader account.",
            input_schema={
                "type": "object",
                "properties": {
                    "account_id": {"type": "string", "description": "Account ID, e.g. DQ"},
                },
                "required": ["account_id"],
            },
        )

    def execute(self, account_id: str, **kwargs) -> ToolResult:
        try:
            positions = self.client.get_positions(account_id)
            return ToolResult(content=_json_dump(positions))
        except Exception as e:
            return ToolResult(content="", success=False, error=str(e))


class QTraderOrdersTool(BaseTool):
    """查询指定账户订单"""

    def __init__(self, client: Optional[QTraderClient] = None):
        self.client = client or get_qtrader_client()

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="qtrader_orders",
            description="Query orders for a specific qtrader account. Default returns active orders.",
            input_schema={
                "type": "object",
                "properties": {
                    "account_id": {"type": "string"},
                    "status": {
                        "type": "string",
                        "enum": ["ALIVE", "FINISHED", "REJECTED"],
                        "default": "ALIVE",
                    },
                },
                "required": ["account_id"],
            },
        )

    def execute(self, account_id: str, status: str = "ALIVE", **kwargs) -> ToolResult:
        try:
            orders = self.client.get_orders(account_id, status=status)
            return ToolResult(content=_json_dump(orders))
        except Exception as e:
            return ToolResult(content="", success=False, error=str(e))


class QTraderTradesTool(BaseTool):
    """查询指定账户成交"""

    def __init__(self, client: Optional[QTraderClient] = None):
        self.client = client or get_qtrader_client()

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="qtrader_trades",
            description="Query trades for a specific qtrader account. Default returns today's trades.",
            input_schema={
                "type": "object",
                "properties": {
                    "account_id": {"type": "string"},
                    "date": {"type": "string", "description": "Date YYYY-MM-DD, default today"},
                },
                "required": ["account_id"],
            },
        )

    def execute(self, account_id: str, date: Optional[str] = None, **kwargs) -> ToolResult:
        try:
            from datetime import date as dt
            if not date:
                date = dt.today().isoformat()
            trades = self.client.get_trades(account_id, date=date)
            return ToolResult(content=_json_dump(trades))
        except Exception as e:
            return ToolResult(content="", success=False, error=str(e))


class QTraderAlarmsTool(BaseTool):
    """查询指定账户告警"""

    def __init__(self, client: Optional[QTraderClient] = None):
        self.client = client or get_qtrader_client()

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="qtrader_alarms",
            description="Query alarm stats and today's alarms for a qtrader account.",
            input_schema={
                "type": "object",
                "properties": {
                    "account_id": {"type": "string"},
                },
                "required": ["account_id"],
            },
        )

    def execute(self, account_id: str, **kwargs) -> ToolResult:
        try:
            stats = self.client.get_alarm_stats(account_id)
            alarms = self.client.get_today_alarms(account_id)
            return ToolResult(content=_json_dump({"stats": stats, "alarms": alarms}))
        except Exception as e:
            return ToolResult(content="", success=False, error=str(e))


# ── 部署类工具 ─────────────────────────────────────────


class QTraderListStrategiesTool(BaseTool):
    """列出指定账户的策略"""

    def __init__(self, client: Optional[QTraderClient] = None):
        self.client = client or get_qtrader_client()

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="qtrader_list_strategies",
            description="List all strategies for a qtrader account.",
            input_schema={
                "type": "object",
                "properties": {"account_id": {"type": "string"}},
                "required": ["account_id"],
            },
        )

    def execute(self, account_id: str, **kwargs) -> ToolResult:
        try:
            strategies = self.client.list_strategies(account_id)
            return ToolResult(content=_json_dump(strategies))
        except Exception as e:
            return ToolResult(content="", success=False, error=str(e))


class QTraderStrategyStatusTool(BaseTool):
    """查询指定策略状态"""

    def __init__(self, client: Optional[QTraderClient] = None):
        self.client = client or get_qtrader_client()

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="qtrader_strategy_status",
            description="Get status of a specific qtrader strategy.",
            input_schema={
                "type": "object",
                "properties": {
                    "account_id": {"type": "string"},
                    "strategy_id": {"type": "string"},
                },
                "required": ["account_id", "strategy_id"],
            },
        )

    def execute(self, account_id: str, strategy_id: str, **kwargs) -> ToolResult:
        try:
            status = self.client.get_strategy(account_id, strategy_id)
            return ToolResult(content=_json_dump(status))
        except Exception as e:
            return ToolResult(content="", success=False, error=str(e))


class QTraderStartStrategyTool(BaseTool):
    """启动策略"""

    def __init__(self, client: Optional[QTraderClient] = None):
        self.client = client or get_qtrader_client()

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="qtrader_start_strategy",
            description="Start a qtrader strategy.",
            input_schema={
                "type": "object",
                "properties": {
                    "account_id": {"type": "string"},
                    "strategy_id": {"type": "string"},
                },
                "required": ["account_id", "strategy_id"],
            },
        )

    def execute(self, account_id: str, strategy_id: str, **kwargs) -> ToolResult:
        try:
            result = self.client.start_strategy(account_id, strategy_id)
            return ToolResult(content=_json_dump(result))
        except Exception as e:
            return ToolResult(content="", success=False, error=str(e))


class QTraderStopStrategyTool(BaseTool):
    """停止策略"""

    def __init__(self, client: Optional[QTraderClient] = None):
        self.client = client or get_qtrader_client()

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="qtrader_stop_strategy",
            description="Stop a qtrader strategy.",
            input_schema={
                "type": "object",
                "properties": {
                    "account_id": {"type": "string"},
                    "strategy_id": {"type": "string"},
                },
                "required": ["account_id", "strategy_id"],
            },
        )

    def execute(self, account_id: str, strategy_id: str, **kwargs) -> ToolResult:
        try:
            result = self.client.stop_strategy(account_id, strategy_id)
            return ToolResult(content=_json_dump(result))
        except Exception as e:
            return ToolResult(content="", success=False, error=str(e))


class QTraderUpdateParamsTool(BaseTool):
    """更新策略参数（内存热更）"""

    def __init__(self, client: Optional[QTraderClient] = None):
        self.client = client or get_qtrader_client()

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="qtrader_update_params",
            description=(
                "Update qtrader strategy parameters in-memory. "
                "Set restart=true to restart the strategy after update. "
                "For persistent params, use qtrader_write_params_csv."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "account_id": {"type": "string"},
                    "strategy_id": {"type": "string"},
                    "params": {"type": "object"},
                    "restart": {"type": "boolean", "default": False},
                },
                "required": ["account_id", "strategy_id", "params"],
            },
        )

    def execute(
        self,
        account_id: str,
        strategy_id: str,
        params: dict,
        restart: bool = False,
        **kwargs,
    ) -> ToolResult:
        try:
            result = self.client.update_strategy_params(account_id, strategy_id, params, restart=restart)
            return ToolResult(content=_json_dump(result))
        except Exception as e:
            return ToolResult(content="", success=False, error=str(e))


class QTraderPauseTradingTool(BaseTool):
    """暂停/恢复账户交易"""

    def __init__(self, client: Optional[QTraderClient] = None):
        self.client = client or get_qtrader_client()

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="qtrader_pause_trading",
            description="Pause or resume trading for a qtrader account.",
            input_schema={
                "type": "object",
                "properties": {
                    "account_id": {"type": "string"},
                    "action": {"type": "string", "enum": ["pause", "resume"]},
                },
                "required": ["account_id", "action"],
            },
        )

    def execute(self, account_id: str, action: str, **kwargs) -> ToolResult:
        try:
            if action == "pause":
                result = self.client.pause_trading(account_id)
            else:
                result = self.client.resume_trading(account_id)
            return ToolResult(content=_json_dump(result))
        except Exception as e:
            return ToolResult(content="", success=False, error=str(e))
