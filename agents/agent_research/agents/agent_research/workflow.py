"""
agent_research 工作流编排

将任务解析、数据分析、策略生成、产物构建、Git 提交串联成完整流程。
"""

import argparse
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from agent_bus.bus import ZeroMQBus
from agent_bus.channels import RESEARCH_RESULT, SUPERVISOR_TASK
from agent_bus.envelope import MessageEnvelope, Priority

from .analysis import DataLoader, FactorAnalyzer, ParameterOptimizer, SeasonalAnalyzer
from .artifact_builder import ArtifactBuilder, ArtifactPaths
from .git_submitter import GitSubmitResult, GitSubmitter
from .strategy_generator import StrategyGenerator
from .task_parser import ResearchTask, TaskParser


@dataclass
class ResearchResult:
    """研究工作流结果"""

    task: ResearchTask
    artifact_paths: ArtifactPaths
    git_result: GitSubmitResult | None = None
    success: bool = True
    error: str | None = None


class ResearchWorkflow:
    """策略研究工作流"""

    def __init__(
        self,
        strategies_dir: Path | None = None,
        backtest_url: str = "http://localhost:8080",
        use_mock_data: bool = False,
    ):
        self.strategies_dir = strategies_dir or Path("/opt/dev/qstack/strategies")
        self.backtest_url = backtest_url
        self.use_mock_data = use_mock_data

        self.parser = TaskParser()
        self.data_loader = DataLoader(use_mock=use_mock_data)
        self.seasonal_analyzer = SeasonalAnalyzer()
        self.factor_analyzer = FactorAnalyzer()
        self.optimizer = ParameterOptimizer(backtest_url=backtest_url)
        self.strategy_generator = StrategyGenerator()
        self.artifact_builder = ArtifactBuilder(
            strategies_dir=self.strategies_dir,
            backtest_url=backtest_url,
        )

    def run(self, raw_input: str, source: str = "user", priority: str = "P2") -> ResearchResult:
        """执行完整研究流程"""
        try:
            # 1. 解析任务
            task = self.parser.parse(raw_input, source=source, priority=priority)
            if not task.symbol:
                return ResearchResult(
                    task=task,
                    artifact_paths=ArtifactPaths(strategy_dir=Path()),
                    success=False,
                    error="未能从输入中提取交易标的",
                )

            # 2. 加载数据
            df = self.data_loader.load_ohlcv(
                symbol=task.symbol,
                start=task.start,
                end=task.end,
                freq=task.freq,
            )

            # 3. 分析
            seasonal_profile = self.seasonal_analyzer.analyze(df)
            self.factor_analyzer.analyze(df)

            # 4. 参数优化
            strategy_code_draft = self.strategy_generator.generate(
                strategy_name=task.strategy_name,
                strategy_type=task.strategy_type,
                symbol=task.symbol,
                seasonal_profile=seasonal_profile,
            )
            param_space = self.optimizer.suggest_param_space(task.strategy_type)
            opt_result = self.optimizer.optimize(
                strategy_code=strategy_code_draft,
                param_space=param_space,
                symbol=task.symbol,
                start=task.start,
                end=task.end,
            )
            optimized_params = opt_result.best_params or {}

            # 将分析结论补充到参数中
            optimized_params["long_months"] = seasonal_profile.best_months
            optimized_params["short_months"] = seasonal_profile.worst_months

            # 5. 生成最终策略代码
            final_strategy_code = self.strategy_generator.generate(
                strategy_name=task.strategy_name,
                strategy_type=task.strategy_type,
                symbol=task.symbol,
                seasonal_profile=seasonal_profile,
                optimized_params=optimized_params,
            )

            # 6. 构建产物
            artifact_paths = self.artifact_builder.build(
                strategy_name=task.strategy_name,
                strategy_code=final_strategy_code,
                symbol=task.symbol,
                start=task.start,
                end=task.end,
                strategy_type=task.strategy_type,
                optimized_params=optimized_params,
                seasonal_report=seasonal_profile.report,
            )

            # 7. Git 提交
            git_result = self._submit_to_git(task.strategy_name, artifact_paths)

            # 8. 更新记忆
            self._write_progress(task, artifact_paths, git_result)

            return ResearchResult(
                task=task,
                artifact_paths=artifact_paths,
                git_result=git_result,
                success=True,
            )

        except Exception as e:
            return ResearchResult(
                task=ResearchTask(source=source, raw_input=raw_input),
                artifact_paths=ArtifactPaths(
                    strategy_dir=Path(),
                    strategy_py=Path(),
                    params_yaml=Path(),
                    readme_md=Path(),
                ),
                success=False,
                error=str(e),
            )

    def _submit_to_git(
        self,
        strategy_name: str,
        artifact_paths: ArtifactPaths,
    ) -> GitSubmitResult | None:
        """提交到 Git（仅在仓库可用时执行）"""
        from importlib.util import find_spec

        repo_path = Path("/opt/dev/qstack")
        if find_spec("git") is None or not (repo_path / ".git").exists():
            return None

        submitter = GitSubmitter(repo_path=repo_path)
        return submitter.submit(
            strategy_name=strategy_name,
            strategy_dir=artifact_paths.strategy_dir,
            report_url=artifact_paths.report_url,
        )

    def _write_progress(
        self,
        task: ResearchTask,
        artifact_paths: ArtifactPaths,
        git_result: GitSubmitResult | None,
    ):
        """写入项目记忆文件"""
        progress_path = Path("/opt/dev/qstack/memory/progress.md")
        if not progress_path.exists():
            return

        lines = [
            "",
            f"## {datetime.now().isoformat()} — agent_research 生成策略",
            "",
            f"- **策略名称**: {task.strategy_name}",
            f"- **标的**: {task.symbol}",
            f"- **类型**: {task.strategy_type}",
            f"- **产物目录**: `{artifact_paths.strategy_dir}`",
        ]
        if artifact_paths.report_url:
            lines.append(f"- **回测报告**: {artifact_paths.report_url}")
        if git_result:
            lines.extend(
                [
                    f"- **Git 分支**: `{git_result.branch}`",
                    f"- **Commit**: `{git_result.commit_hash[:8]}`",
                ]
            )
            if git_result.pr_url:
                lines.append(f"- **PR**: {git_result.pr_url}")
        lines.append("")

        with progress_path.open("a", encoding="utf-8") as f:
            f.write("\n".join(lines))


def service_main():
    """research Agent 服务入口：监听 supervisor 任务并执行研究。"""
    parser = argparse.ArgumentParser(description="agent_research 服务入口")
    parser.add_argument("--mock-data", action="store_true", help="使用模拟数据")
    parser.add_argument("--backtest-url", default="http://localhost:8080", help="回测引擎地址")
    parser.add_argument("--transport", default="ipc", choices=["ipc", "tcp"], help="Agent Bus 传输方式")
    args = parser.parse_args()

    workflow = ResearchWorkflow(
        use_mock_data=args.mock_data,
        backtest_url=args.backtest_url,
    )

    bus = ZeroMQBus(agent_name="research", transport=args.transport)
    bus.bind()
    bus.subscribe(SUPERVISOR_TASK, "supervisor", lambda env: _handle_supervisor_task(env, workflow, bus))
    bus.start()

    # 服务启动后保持运行，等待任务
    try:
        while True:
            import time

            time.sleep(1)
    finally:
        bus.stop()


def _handle_supervisor_task(
    envelope: MessageEnvelope,
    workflow: ResearchWorkflow,
    bus: ZeroMQBus,
) -> None:
    """处理 supervisor 下发的研究任务。"""
    payload = envelope.payload
    description = payload.get("description", "")
    source = payload.get("source", "supervisor")
    priority = payload.get("priority", "P2")

    result = workflow.run(description, source=source, priority=priority)

    response_payload = {
        "task_id": envelope.msg_id,
        "success": result.success,
        "strategy_dir": str(result.artifact_paths.strategy_dir),
    }
    if result.git_result:
        response_payload["branch"] = result.git_result.branch
        response_payload["pr_url"] = result.git_result.pr_url
    if result.error:
        response_payload["error"] = result.error

    bus.publish(
        RESEARCH_RESULT,
        MessageEnvelope.create(
            source="research",
            channel=RESEARCH_RESULT,
            payload=response_payload,
            correlation_id=envelope.msg_id,
            priority=Priority.P0 if not result.success else Priority.P2,
        ),
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="agent_research 策略研究工作流")
    parser.add_argument("task", help="研究任务描述，例如：研究螺纹钢季节性规律")
    parser.add_argument("--mock-data", action="store_true", help="使用模拟数据")
    parser.add_argument("--backtest-url", default="http://localhost:8080", help="回测引擎地址")
    parser.add_argument("--source", default="user", help="任务来源")
    parser.add_argument("--priority", default="P2", help="优先级")
    args = parser.parse_args()

    workflow = ResearchWorkflow(
        use_mock_data=args.mock_data,
        backtest_url=args.backtest_url,
    )
    result = workflow.run(args.task, source=args.source, priority=args.priority)

    if result.success:
        print(f"策略生成成功: {result.artifact_paths.strategy_dir}")
        print(f"回测报告: {result.artifact_paths.report_url}")
        if result.git_result:
            print(f"Git 分支: {result.git_result.branch}")
            print(f"PR: {result.git_result.pr_url}")
    else:
        print(f"策略生成失败: {result.error}")
        exit(1)
