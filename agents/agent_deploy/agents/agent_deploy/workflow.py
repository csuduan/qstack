"""
agent_deploy 工作流编排

职责：
- 审查策略代码
- 管理部署流水线
- 审批并应用参数热更
- 对接数据库配置中心
"""

import argparse
import os
from pathlib import Path
from typing import Optional

import yaml

from .code_review import CodeReviewer, ReviewResult
from .pipeline import DeploymentPipeline, DeployStage
from .approval_engine import ParameterUpdatePolicy, ApprovalResult
from .config_center import ConfigCenter, ConfigEntry


class DeployWorkflow:
    """部署 Agent 工作流"""

    def __init__(
        self,
        strategies_dir: Optional[Path] = None,
        config_center: Optional[ConfigCenter] = None,
        pipeline: Optional[DeploymentPipeline] = None,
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

        state = self.pipeline.start_review(strategy_name)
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

    def get_params(self, strategy_name: str) -> Optional[ConfigEntry]:
        """获取当前生效参数"""
        return self.config_center.get_config(strategy_name)

    def list_versions(self, strategy_name: str) -> list:
        """列出参数版本"""
        return self.config_center.list_versions(strategy_name)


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
