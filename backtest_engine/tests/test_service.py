"""
Backtest engine API tests
"""

import time

import pytest
from fastapi.testclient import TestClient

from backtest_engine.api.service import app


@pytest.fixture
def client():
    return TestClient(app)


SIMPLE_STRATEGY = """
from backtest_engine.core.strategy_interface import StrategyInterface, Context, Bar

class SimpleStrategy(StrategyInterface):
    def on_bar(self, ctx: Context, bar: Bar):
        pos = ctx.get_position(bar.symbol)
        if pos is None or pos.long_size == 0 and bar.close > bar.open:
            ctx.buy(bar.symbol, 1)
        elif pos is not None and pos.long_size > 0 and bar.close < bar.open:
            ctx.sell(bar.symbol, 1)

    def on_init(self, ctx: Context):
        pass
"""


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"


def test_submit_and_get_result(client):
    payload = {
        "strategy_code": SIMPLE_STRATEGY,
        "params": {"name": "simple_ma"},
        "data_config": {
            "symbols": ["RB.SHF"],
            "start": "2024-01-01",
            "end": "2024-03-01",
            "freq": "1d",
        },
        "execution_config": {
            "initial_capital": 1_000_000,
            "commission": 0.0001,
            "slippage": 0.0002,
        },
    }

    resp = client.post("/api/v1/backtest/submit", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "running"
    job_id = data["job_id"]

    # poll until complete
    for _ in range(30):
        status_resp = client.get(f"/api/v1/backtest/{job_id}/status")
        status = status_resp.json()
        if status["status"] in ("completed", "failed"):
            break
        time.sleep(0.5)
    else:
        pytest.fail("Backtest did not complete in time")

    result_resp = client.get(f"/api/v1/backtest/{job_id}/result")
    assert result_resp.status_code == 200
    result = result_resp.json()
    assert result["job_id"] == job_id
    if result["status"] == "failed":
        pytest.fail(f"Backtest failed: {result.get('error', 'unknown error')}")
    assert result["status"] == "completed"
    assert "sharpe" in result["metrics"]


def test_backtest_not_found(client):
    resp = client.get("/api/v1/backtest/nonexistent/status")
    assert resp.status_code == 404


def test_submit_optimization(client):
    payload = {
        "strategy_code": SIMPLE_STRATEGY,
        "param_space": {"threshold": [0.01, 0.02]},
        "data_config": {
            "symbols": ["RB.SHF"],
            "start": "2024-01-01",
            "end": "2024-02-01",
            "freq": "1d",
        },
    }

    resp = client.post("/api/v1/optimize/submit", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "running"
    job_id = data["job_id"]

    for _ in range(60):
        status_resp = client.get(f"/api/v1/optimize/{job_id}/status")
        status = status_resp.json()
        if status["status"] in ("completed", "failed"):
            break
        time.sleep(0.5)
    else:
        pytest.fail("Optimization did not complete in time")

    result_resp = client.get(f"/api/v1/optimize/{job_id}/result")
    assert result_resp.status_code == 200
    result = result_resp.json()
    assert result["status"] in ("completed", "failed")
