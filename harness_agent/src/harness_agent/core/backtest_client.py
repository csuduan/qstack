"""
回测引擎客户端
Agent 端通过 HTTP 与回测引擎服务通信
与后台任务系统深度集成
"""

import json
import time
from typing import Optional, Dict, Any
from pathlib import Path

import httpx

from ..core.background_manager import BackgroundManager


class BacktestEngineClient:
    """
    回测引擎 HTTP 客户端

    支持：
    - 异步提交回测任务
    - 轮询任务状态
    - 获取回测结果
    - 参数优化
    """

    def __init__(
        self,
        base_url: str = "http://localhost:8080",
        timeout: float = 30.0,
        bg_manager: Optional[BackgroundManager] = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.bg_manager = bg_manager
        self._client = httpx.Client(timeout=timeout)

    def submit_backtest(
        self,
        strategy_code: str,
        symbols: list[str],
        start: str,
        end: str,
        params: dict = None,
        freq: str = "1d",
        initial_capital: float = 1_000_000,
        commission: float = 0.0001,
        slippage: float = 0.0002,
    ) -> dict:
        """
        提交回测任务

        Returns:
            {"job_id": "...", "status": "running", "message": "..."}
        """
        payload = {
            "strategy_code": strategy_code,
            "params": params or {},
            "data_config": {
                "symbols": symbols,
                "start": start,
                "end": end,
                "freq": freq,
            },
            "execution_config": {
                "initial_capital": initial_capital,
                "commission": commission,
                "slippage": slippage,
            },
        }

        resp = self._client.post(
            f"{self.base_url}/api/v1/backtest/submit",
            json=payload,
        )
        resp.raise_for_status()
        return resp.json()

    def get_status(self, job_id: str) -> dict:
        """获取任务状态"""
        resp = self._client.get(
            f"{self.base_url}/api/v1/backtest/{job_id}/status"
        )
        resp.raise_for_status()
        return resp.json()

    def get_result(self, job_id: str) -> dict:
        """获取回测结果"""
        resp = self._client.get(
            f"{self.base_url}/api/v1/backtest/{job_id}/result"
        )
        resp.raise_for_status()
        return resp.json()

    def poll_until_complete(
        self,
        job_id: str,
        interval: float = 2.0,
        max_wait: float = 600.0,
    ) -> dict:
        """
        轮询直到任务完成

        Args:
            job_id: 任务 ID
            interval: 轮询间隔秒数
            max_wait: 最大等待秒数

        Returns:
            完整的回测结果
        """
        start = time.time()
        while time.time() - start < max_wait:
            status = self.get_status(job_id)
            if status["status"] in ("completed", "failed"):
                return self.get_result(job_id)
            time.sleep(interval)

        raise TimeoutError(f"Backtest job {job_id} did not complete within {max_wait}s")

    def submit_optimization(
        self,
        strategy_code: str,
        param_space: dict,
        symbols: list[str],
        start: str,
        end: str,
        method: str = "grid",
        objective: str = "sharpe",
        freq: str = "1d",
    ) -> dict:
        """提交参数优化任务"""
        payload = {
            "strategy_code": strategy_code,
            "param_space": param_space,
            "data_config": {
                "symbols": symbols,
                "start": start,
                "end": end,
                "freq": freq,
            },
            "method": method,
            "objective": objective,
        }

        resp = self._client.post(
            f"{self.base_url}/api/v1/optimize/submit",
            json=payload,
        )
        resp.raise_for_status()
        return resp.json()

    def get_optimize_result(self, job_id: str) -> dict:
        """获取优化结果"""
        resp = self._client.get(
            f"{self.base_url}/api/v1/optimize/{job_id}/result"
        )
        resp.raise_for_status()
        return resp.json()

    def submit_backtest_async(self, **kwargs) -> str:
        """
        通过后台任务系统提交回测
        返回 bg_task_id，用于 check_background 查询
        """
        if not self.bg_manager:
            raise RuntimeError("BackgroundManager not configured")

        def run_backtest():
            result = self.submit_backtest(**kwargs)
            job_id = result["job_id"]
            final = self.poll_until_complete(job_id)
            return json.dumps(final, indent=2, default=str)

        return self.bg_manager.submit(
            command=f"python -c 'import harness_agent.core.backtest_client as c; "
                    f"client = c.BacktestEngineClient(\"{self.base_url}\"); "
                    f"r = client.submit_backtest(**{kwargs!r}); "
                    f"print(r)'"
        )

    def health_check(self) -> bool:
        """检查回测引擎服务是否可用"""
        try:
            resp = self._client.get(f"{self.base_url}/health", timeout=5.0)
            return resp.status_code == 200
        except Exception:
            return False

    def close(self):
        """关闭 HTTP 客户端"""
        self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
