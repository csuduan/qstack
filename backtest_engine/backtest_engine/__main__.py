"""
Backtest Engine entry point

Run: python -m backtest_engine
"""

import uvicorn

from backtest_engine.api.service import app

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8080)
