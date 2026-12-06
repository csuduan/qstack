"""
agent_deploy 工作流编排

职责：
- 审查策略代码
- 管理部署流水线
- 审批并应用参数热更
- 对接数据库配置中心
"""

import argparse
import time
from pathlib import Path

import yaml
from agent_bus.bus import ZeroMQBus
from agent_bus.channels import DEPLOY_STATUS, SUPERVISOR_TASK
from agent_bus.envelope import MessageEnvelope, Priority

from .approval_engine import ParameterUpdatePolicy
from .code_review import CodeReviewer, ReviewResult
from .config_center import ConfigCenter, ConfigEntry
from .pipeline import DeploymentPipeline, DeployStage


class DeployWorkflow:
    """部署 Agent 工作流"""

    def __init__(
        self,
        strategies_dir: Path | None = None,
        config_center: ConfigCenter | None = None,
        pipeline: DeploymentPipeline | None = None,
    ):
        self.strategies_dir = strategies_dir or Path("/opt/dev/qstack/strategies")
        self.config_center = config_center or ConfigCenter()
        self.pipeline = pipeline or DeploymentPipeline(config_center=self.config_center)
        self.reviewer = CodeReviewer()
        self.approval_engine = ParameterUpdatePolicy()

    def review(self, strategy_name: str) -> ReviewResult:
        """审查策略代码"""
        strategy_dir = self.strategies_dir / strategy_name
        result = self.reviewer.review(strategy_dir)

        self.pipeline.start_review(strategy_name)
        if result.passed:
            self.pipeline.complete_review(strategy_name, passed=True)
        else:
            self.pipeline.complete_review(strategy_name, passed=False, error="代码审查未通过")

        return result

    def deploy(self, strategy_name: str, skip_paper: bool = False) -> str:
        """部署策略"""
        state = self.pipeline.get_state(strategy_name)
        if not state or not state.review_passed:
            return f"策略 {strategy_name} 未通过审查，无法部署"

        if skip_paper:
            self.pipeline.promote_to_live(strategy_name)
            return f"策略 {strategy_name} 已直接部署到 LIVE"

        state = self.pipeline.check_paper_trade(strategy_name)
        if state.stage == DeployStage.LIVE:
            return f"策略 {strategy_name} 已进入 LIVE"
        return f"策略 {strategy_name} 正在 PAPER_TRADE，已进行 {state.paper_days_elapsed} 天"

    def rollback(self, strategy_name: str) -> str:
        """回滚策略"""
        self.pipeline.rollback(strategy_name)
        return f"策略 {strategy_name} 已回滚"

    def update_params(
        self,
        strategy_name: str,
        new_params: dict,
        changed_by: str = "agent_deploy",
        change_reason: str = "",
        force: bool = False,
    ) -> str:
        """参数热更：审批 + 应用"""
        current = self.config_center.get_config(strategy_name)
        old_params = current.params if current else {}

        approval = self.approval_engine.evaluate(old_params, new_params)

        if approval.decision == "forbidden":
            return f"参数更新被拒绝: {approval.reason}"

        if approval.decision == "manual_approve" and not force:
            return f"参数更新需要人工审批: {approval.reason} (changed: {approval.changed_fields})"

        # 写入配置中心
        self.config_center.set_config(
            strategy_id=strategy_name,
            params=new_params,
            changed_by=changed_by,
            change_reason=change_reason or f"auto_approve: {approval.reason}",
        )

        return f"参数更新已{approval.decision}: {approval.changed_fields}"

    def get_params(self, strategy_name: str) -> ConfigEntry | None:
        """获取当前生效参数"""
        return self.config_center.get_config(strategy_name)

    def list_versions(self, strategy_name: str) -> list:
        """列出参数版本"""
        return self.config_center.list_versions(strategy_name)


def service_main():
    """deploy Agent 服务入口：监听 supervisor 任务并执行部署/回滚/参数热更。"""
    parser = argparse.ArgumentParser(description="agent_deploy 服务入口")
    parser.add_argument("--strategies-dir", default="/opt/dev/qstack/strategies", help="策略目录")
    parser.add_argument("--transport", default="ipc", choices=["ipc", "tcp"], help="Agent Bus 传输方式")
    args = parser.parse_args()

    workflow = DeployWorkflow(strategies_dir=Path(args.strategies_dir))

    bus = ZeroMQBus(agent_name="deploy", transport=args.transport)
    bus.bind()
    bus.subscribe(SUPERVISOR_TASK, "supervisor", lambda env: _handle_supervisor_task(env, workflow, bus))
    bus.start()

    try:
        while True:
            time.sleep(1)
    finally:
        bus.stop()


def _handle_supervisor_task(
    envelope: MessageEnvelope,
    workflow: DeployWorkflow,
    bus: ZeroMQBus,
) -> None:
    """处理 supervisor 下发的部署任务。"""
    payload = envelope.payload
    action = payload.get("action", "")
    strategy_name = payload.get("strategy_name", "")

    response: dict = {"task_id": envelope.msg_id, "action": action, "strategy_name": strategy_name}
    try:
        if action == "review":
            result = workflow.review(strategy_name)
            response["passed"] = result.passed
            response["issues"] = [{"tool": i.tool, "severity": i.severity, "message": i.message} for i in result.issues]
        elif action == "deploy":
            skip_paper = payload.get("skip_paper", False)
            msg = workflow.deploy(strategy_name, skip_paper=skip_paper)
            response["message"] = msg
        elif action == "rollback":
            msg = workflow.rollback(strategy_name)
            response["message"] = msg
        elif action == "update_params":
            params = payload.get("params", {})
            msg = workflow.update_params(
                strategy_name,
                params,
                changed_by=payload.get("changed_by", "supervisor"),
                change_reason=payload.get("change_reason", ""),
                force=payload.get("force", False),
            )
            response["message"] = msg
        elif action == "get_params":
            entry = workflow.get_params(strategy_name)
            response["params"] = entry.params if entry else {}
        else:
            response["error"] = f"未知 action: {action}"
    except Exception as exc:
        response["error"] = str(exc)

    bus.publish(
        DEPLOY_STATUS,
        MessageEnvelope.create(
            source="deploy",
            channel=DEPLOY_STATUS,
            payload=response,
            correlation_id=envelope.msg_id,
            priority=Priority.P0 if response.get("error") else Priority.P2,
        ),
    )


def main():
    parser = argparse.ArgumentParser(description="agent_deploy 部署 Agent")
    subparsers = parser.add_subparsers(dest="command", required=True)

    review_parser = subparsers.add_parser("review", help="审查策略代码")
    review_parser.add_argument("strategy_name", help="策略名称")

    deploy_parser = subparsers.add_parser("deploy", help="部署策略")
    deploy_parser.add_argument("strategy_name", help="策略名称")
    deploy_parser.add_argument("--skip-paper", action="store_true", help="跳过模拟盘直接上线")

    rollback_parser = subparsers.add_parser("rollback", help="回滚策略")
    rollback_parser.add_argument("strategy_name", help="策略名称")

    update_parser = subparsers.add_parser("update-params", help="更新策略参数")
    update_parser.add_argument("strategy_name", help="策略名称")
    update_parser.add_argument("--file", help="参数 YAML 文件路径")
    update_parser.add_argument("--reason", default="", help="变更原因")
    update_parser.add_argument("--force", action="store_true", help="强制应用（绕过人工审批）")

    get_parser = subparsers.add_parser("get-params", help="获取当前参数")
    get_parser.add_argument("strategy_name", help="策略名称")

    versions_parser = subparsers.add_parser("versions", help="列出参数版本")
    versions_parser.add_argument("strategy_name", help="策略名称")

    args = parser.parse_args()

    workflow = DeployWorkflow()

    if args.command == "review":
        result = workflow.review(args.strategy_name)
        print(f"审查结果: {'通过' if result.passed else '未通过'}")
        for issue in result.issues:
            print(f"  [{issue.tool}/{issue.severity}] {issue.message}")
        exit(0 if result.passed else 1)

    elif args.command == "deploy":
        msg = workflow.deploy(args.strategy_name, skip_paper=args.skip_paper)
        print(msg)

    elif args.command == "rollback":
        msg = workflow.rollback(args.strategy_name)
        print(msg)

    elif args.command == "update-params":
        if not args.file:
            print("错误: 请提供 --file 参数文件路径")
            exit(1)
        with open(args.file, encoding="utf-8") as f:
            params = yaml.safe_load(f).get("parameters", {})
        msg = workflow.update_params(
            args.strategy_name,
            params,
            change_reason=args.reason,
            force=args.force,
        )
        print(msg)

    elif args.command == "get-params":
        entry = workflow.get_params(args.strategy_name)
        if entry:
            print(yaml.safe_dump(entry.params, allow_unicode=True))
        else:
            print("未找到参数配置")

    elif args.command == "versions":
        versions = workflow.list_versions(args.strategy_name)
        for v in versions:
            print(f"v{v.version_id} @ {v.created_at.isoformat()} by {v.changed_by}")


if __name__ == "__main__":
    main()
