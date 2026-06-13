# Backtest Engine

Quantitative trading backtest engine service.

## API

- `POST /api/v1/backtest/submit` — Submit backtest job
- `GET /api/v1/backtest/{job_id}/status` — Check status
- `GET /api/v1/backtest/{job_id}/result` — Get results
- `POST /api/v1/optimize/submit` — Submit optimization job

## Run

```bash
uv sync
uv run python -m backtest_engine
```
