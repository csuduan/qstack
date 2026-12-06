"""
Tests for harness_agent.core.backtest_client
"""

from unittest import mock

import httpx
import pytest

from harness_agent.core.backtest_client import BacktestEngineClient


def _response(method: str, url: str, status: int = 200, json=None):
    """构造带 request 的 httpx.Response，避免 raise_for_status 报错"""
    request = httpx.Request(method, url)
    return httpx.Response(status, json=json, request=request)


@pytest.fixture
def client():
    c = BacktestEngineClient(base_url="http://localhost:8080")
    yield c
    c.close()


def test_health_check_success(client):
    with mock.patch.object(client._client, "get") as mock_get:
        mock_get.return_value = _response("GET", "http://localhost:8080/health", json={"status": "ok"})
        assert client.health_check() is True
        mock_get.assert_called_once_with("http://localhost:8080/health", timeout=5.0)


def test_health_check_failure(client):
    with mock.patch.object(client._client, "get", side_effect=httpx.ConnectError("refused")):
        assert client.health_check() is False


def test_submit_backtest(client):
    expected = {"job_id": "job_123", "status": "running", "message": "Backtest job submitted"}
    with mock.patch.object(client._client, "post") as mock_post:
        mock_post.return_value = _response(
            "POST",
            "http://localhost:8080/api/v1/backtest/submit",
            json=expected,
        )
        result = client.submit_backtest(
            strategy_code="print('hello')",
            symbols=["RB.SHF"],
            start="2024-01-01",
            end="2024-03-01",
            params={"name": "demo"},
        )
        assert result == expected


def test_get_status(client):
    expected = {"job_id": "job_123", "status": "completed"}
    with mock.patch.object(client._client, "get") as mock_get:
        mock_get.return_value = _response("GET", "http://localhost:8080/api/v1/backtest/job_123/status", json=expected)
        result = client.get_status("job_123")
        assert result == expected


def test_poll_until_complete(client):
    with mock.patch.object(client._client, "get") as mock_get:
        mock_get.side_effect = [
            _response(
                "GET",
                "http://localhost:8080/api/v1/backtest/job_123/status",
                json={"job_id": "job_123", "status": "running"},
            ),
            _response(
                "GET",
                "http://localhost:8080/api/v1/backtest/job_123/status",
                json={"job_id": "job_123", "status": "completed"},
            ),
            _response(
                "GET",
                "http://localhost:8080/api/v1/backtest/job_123/result",
                json={"job_id": "job_123", "status": "completed", "metrics": {"sharpe": 1.0}},
            ),
        ]
        result = client.poll_until_complete("job_123", interval=0.01, max_wait=1.0)
        assert result["status"] == "completed"


def test_poll_timeout(client):
    with mock.patch.object(client._client, "get") as mock_get:
        mock_get.return_value = _response(
            "GET",
            "http://localhost:8080/api/v1/backtest/job_123/status",
            json={"job_id": "job_123", "status": "running"},
        )
        with pytest.raises(TimeoutError):
            client.poll_until_complete("job_123", interval=0.01, max_wait=0.05)
