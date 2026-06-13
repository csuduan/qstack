"""
qtrader Manager REST API 客户端

仅通过 RESTful 接口与 qtrader 交互（不订阅 WebSocket）。
支持 JWT 登录、Token 自动刷新、统一响应解析。
"""

import os
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import httpx


class QTraderError(Exception):
    """qtrader 接口错误"""
    pass


class QTraderClient:
    """
    qtrader Manager HTTP 客户端

    环境变量：
    - QTRADER_BASE_URL: Manager API 地址，默认 http://localhost:8000
    - QTRADER_USERNAME: 登录用户名
    - QTRADER_PASSWORD: 登录密码
    """

    def __init__(
        self,
        base_url: Optional[str] = None,
        username: Optional[str] = None,
        password: Optional[str] = None,
        timeout: float = 30.0,
    ):
        self.base_url = (base_url or os.getenv("QTRADER_BASE_URL", "http://localhost:8000")).rstrip("/")
        self.username = username or os.getenv("QTRADER_USERNAME")
        self.password = password or os.getenv("QTRADER_PASSWORD")
        self.timeout = timeout

        self._client = httpx.Client(timeout=timeout)
        self._token: Optional[str] = None
        self._token_expires_at: Optional[datetime] = None

    # ── 认证 ──────────────────────────────────────────────

    def login(self) -> str:
        """登录并获取 JWT token"""
        if not self.username or not self.password:
            raise QTraderError("QTrader username/password not configured")

        resp = self._client.post(
            f"{self.base_url}/api/auth/login",
            json={"username": self.username, "password": self.password},
            timeout=10.0,
        )
        resp.raise_for_status()
        payload = resp.json()

        if payload.get("code") != 0:
            raise QTraderError(f"Login failed: {payload.get('message')}")

        data = payload.get("data", {})
        self._token = data.get("token")
        if not self._token:
            raise QTraderError("No token in login response")

        # token 有效期 24h，预留 5 分钟提前刷新
        self._token_expires_at = datetime.now() + timedelta(hours=23, minutes=55)
        return self._token

    def _ensure_token(self) -> str:
        """确保 token 有效"""
        if self._token and self._token_expires_at and datetime.now() < self._token_expires_at:
            return self._token
        return self.login()

    def _headers(self) -> Dict[str, str]:
        """构造带认证的请求头"""
        token = self._ensure_token()
        return {"Authorization": f"Bearer {token}"}

    # ── 统一请求 ─────────────────────────────────────────

    def _request(
        self,
        method: str,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        json: Optional[Dict[str, Any]] = None,
        **kwargs,
    ) -> Dict[str, Any]:
        """发送请求并解析统一响应"""
        url = f"{self.base_url}{path}" if path.startswith("/") else f"{self.base_url}/{path}"
        headers = self._headers()

        resp = self._client.request(
            method=method,
            url=url,
            params=params,
            json=json,
            headers=headers,
            timeout=kwargs.get("timeout", self.timeout),
        )
        resp.raise_for_status()

        payload = resp.json()
        if payload.get("code") != 0:
            msg = payload.get("message", "unknown error")
            raise QTraderError(f"qtrader API error: {msg}")

        return payload.get("data", {})

    def _get(self, path: str, params: Optional[Dict[str, Any]] = None, **kwargs) -> Any:
        return self._request("GET", path, params=params, **kwargs)

    def _post(self, path: str, params: Optional[Dict[str, Any]] = None, json: Optional[Dict[str, Any]] = None, **kwargs) -> Any:
        return self._request("POST", path, params=params, json=json, **kwargs)

    def _patch(self, path: str, params: Optional[Dict[str, Any]] = None, json: Optional[Dict[str, Any]] = None, **kwargs) -> Any:
        return self._request("PATCH", path, params=params, json=json, **kwargs)

    # ── 健康检查 ─────────────────────────────────────────

    def health_check(self) -> bool:
        """检查 Manager 是否存活"""
        try:
            resp = self._client.get(f"{self.base_url}/health", timeout=5.0)
            return resp.status_code == 200 and resp.json().get("status") == "ok"
        except Exception:
            return False

    # ── 系统/账户 ────────────────────────────────────────

    def get_system_status(self, account_id: str) -> Dict[str, Any]:
        return self._get("/api/system/status", params={"account_id": account_id})

    def list_accounts(self) -> List[Dict[str, Any]]:
        return self._get("/api/account/all")

    def get_account(self, account_id: str) -> Dict[str, Any]:
        return self._get("/api/account", params={"account_id": account_id})

    # ── 持仓/订单/成交 ───────────────────────────────────

    def get_positions(self, account_id: str) -> List[Dict[str, Any]]:
        return self._get("/api/position", params={"account_id": account_id})

    def get_orders(self, account_id: str, status: Optional[str] = None) -> List[Dict[str, Any]]:
        params = {"account_id": account_id}
        if status:
            params["status"] = status
        return self._get("/api/order", params=params)

    def get_trades(self, account_id: str, date: Optional[str] = None) -> List[Dict[str, Any]]:
        params = {"account_id": account_id}
        if date:
            params["date"] = date
        return self._get("/api/trade", params=params)

    # ── 策略控制（部署）────────────────────────────────────

    def list_strategies(self, account_id: str) -> List[Dict[str, Any]]:
        return self._get("/api/strategies", params={"account_id": account_id})

    def get_strategy(self, account_id: str, strategy_id: str) -> Dict[str, Any]:
        return self._get(f"/api/strategies/{strategy_id}", params={"account_id": account_id})

    def get_strategy_params(self, account_id: str, strategy_id: str) -> Dict[str, Any]:
        return self._get(f"/api/strategies/{strategy_id}/params", params={"account_id": account_id})

    def start_strategy(self, account_id: str, strategy_id: str) -> Dict[str, Any]:
        return self._post(f"/api/strategies/{strategy_id}/start", params={"account_id": account_id})

    def stop_strategy(self, account_id: str, strategy_id: str) -> Dict[str, Any]:
        return self._post(f"/api/strategies/{strategy_id}/stop", params={"account_id": account_id})

    def update_strategy_params(
        self,
        account_id: str,
        strategy_id: str,
        params: Dict[str, Any],
        restart: bool = False,
    ) -> Dict[str, Any]:
        """更新策略内存参数；如需持久化，需配合 CSV 文件写入"""
        return self._patch(
            f"/api/strategies/{strategy_id}",
            params={"account_id": account_id},
            json={"params": params, "restart": restart},
        )

    def set_strategy_trading_status(
        self,
        account_id: str,
        strategy_id: str,
        opening_paused: Optional[bool] = None,
        closing_paused: Optional[bool] = None,
    ) -> Dict[str, Any]:
        body = {}
        if opening_paused is not None:
            body["opening_paused"] = opening_paused
        if closing_paused is not None:
            body["closing_paused"] = closing_paused
        return self._post(
            f"/api/strategies/{strategy_id}/trading-status",
            params={"account_id": account_id},
            json=body,
        )

    def init_strategy(self, account_id: str, strategy_id: str) -> Dict[str, Any]:
        """重新初始化策略（读取 CSV 参数）"""
        return self._post(f"/api/strategies/{strategy_id}/init", params={"account_id": account_id})

    # ── 告警 ─────────────────────────────────────────────

    def get_alarm_stats(self, account_id: str) -> Dict[str, Any]:
        return self._get("/api/alarm/stats", params={"account_id": account_id})

    def get_today_alarms(self, account_id: str) -> List[Dict[str, Any]]:
        return self._get("/api/alarm/today", params={"account_id": account_id})

    # ── 网关/交易 ────────────────────────────────────────

    def connect_gateway(self, account_id: str) -> Dict[str, Any]:
        return self._post("/api/system/connect", params={"account_id": account_id})

    def disconnect_gateway(self, account_id: str) -> Dict[str, Any]:
        return self._post("/api/system/disconnect", params={"account_id": account_id})

    def pause_trading(self, account_id: str) -> Dict[str, Any]:
        return self._post("/api/system/pause", params={"account_id": account_id})

    def resume_trading(self, account_id: str) -> Dict[str, Any]:
        return self._post("/api/system/resume", params={"account_id": account_id})

    # ── 资源清理 ─────────────────────────────────────────

    def close(self):
        self._client.close()


# 全局默认实例
_default_qtrader_client: Optional[QTraderClient] = None


def get_qtrader_client() -> QTraderClient:
    """获取默认 qtrader 客户端"""
    global _default_qtrader_client
    if _default_qtrader_client is None:
        _default_qtrader_client = QTraderClient()
    return _default_qtrader_client
