"""
回测引擎 FastAPI 服务
提供 REST API 供 Agent 调用
"""

import asyncio
from datetime import datetime

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from ..core.backtest_engine import BacktestEngine
from ..models.schemas import (
    BacktestRequest,
    BacktestResult,
    JobResponse,
    JobStatus,
    OptimizeRequest,
    OptimizeResult,
)

app = FastAPI(
    title="Backtest Engine",
    description="Quantitative trading backtest engine service",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 内存中的任务存储（生产环境应使用 Redis/DB）
jobs: dict[str, BacktestResult] = {}
optimize_jobs: dict[str, OptimizeResult] = {}


@app.get("/health")
async def health():
    """健康检查"""
    return {"status": "ok", "jobs_running": len([j for j in jobs.values() if j.status == "running"])}


@app.post("/api/v1/backtest/submit", response_model=JobResponse)
async def submit_backtest(request: BacktestRequest, background: BackgroundTasks):
    """
    提交回测任务
    """
    engine = BacktestEngine(request)
    job_id = engine.job_id

    # 初始化结果
    jobs[job_id] = BacktestResult(
        job_id=job_id,
        status="running",
        metrics={},
    )

    # 后台执行
    background.add_task(_run_backtest, engine, job_id)

    return JobResponse(
        job_id=job_id,
        status="running",
        message="Backtest job submitted",
    )


@app.get("/api/v1/backtest/{job_id}/status", response_model=JobStatus)
async def get_backtest_status(job_id: str):
    """
    获取回测任务状态
    """
    result = jobs.get(job_id)
    if not result:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")

    return JobStatus(
        job_id=job_id,
        status=result.status,
        message=result.error or "",
    )


@app.get("/api/v1/backtest/{job_id}/result", response_model=BacktestResult)
async def get_backtest_result(job_id: str):
    """
    获取回测结果
    """
    result = jobs.get(job_id)
    if not result:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")

    return result


@app.post("/api/v1/optimize/submit", response_model=JobResponse)
async def submit_optimization(request: OptimizeRequest, background: BackgroundTasks):
    """
    提交参数优化任务（简化版：网格搜索）
    """
    job_id = f"opt_{__import__('uuid').uuid4().hex[:8]}"

    optimize_jobs[job_id] = OptimizeResult(
        job_id=job_id,
        status="running",
    )

    background.add_task(_run_optimization, request, job_id)

    return JobResponse(
        job_id=job_id,
        status="running",
        message="Optimization job submitted",
    )


@app.get("/api/v1/optimize/{job_id}/status")
async def get_optimization_status(job_id: str):
    """获取优化任务状态"""
    result = optimize_jobs.get(job_id)
    if not result:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
    return {"job_id": job_id, "status": result.status}


@app.get("/api/v1/optimize/{job_id}/result", response_model=OptimizeResult)
async def get_optimization_result(job_id: str):
    """获取优化结果"""
    result = optimize_jobs.get(job_id)
    if not result:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
    return result


# ── 后台任务 ──────────────────────────────────


async def _run_backtest(engine: BacktestEngine, job_id: str):
    """在后台运行回测"""
    try:
        # 使用线程池执行同步的回测引擎
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(None, engine.run)
        jobs[job_id] = result
    except Exception as e:
        jobs[job_id] = BacktestResult(
            job_id=job_id,
            status="failed",
            metrics={},
            error=str(e),
            completed_at=datetime.now(),
        )


async def _run_optimization(request: OptimizeRequest, job_id: str):
    """在后台运行参数优化（简化网格搜索）"""
    import itertools

    try:
        param_names = list(request.param_space.keys())
        param_values = list(request.param_space.values())

        all_results = []
        best_metrics = None
        best_params = None
        best_score = -float("inf")

        for combo in itertools.product(*param_values):
            params = dict(zip(param_names, combo, strict=True))

            bt_request = BacktestRequest(
                strategy_code=request.strategy_code,
                params=params,
                data_config=request.data_config,
                execution_config=request.execution_config,
            )

            engine = BacktestEngine(bt_request)
            result = engine.run()

            if result.status == "completed":
                score = result.metrics.sharpe
                all_results.append(
                    {
                        "params": params,
                        "metrics": result.metrics.model_dump(),
                        "score": score,
                    }
                )

                if score > best_score:
                    best_score = score
                    best_params = params
                    best_metrics = result.metrics

        optimize_jobs[job_id] = OptimizeResult(
            job_id=job_id,
            status="completed",
            best_params=best_params,
            best_metrics=best_metrics,
            all_results=all_results,
            completed_at=datetime.now(),
        )

    except Exception as e:
        optimize_jobs[job_id] = OptimizeResult(
            job_id=job_id,
            status="failed",
            error=str(e),
            completed_at=datetime.now(),
        )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8080)
