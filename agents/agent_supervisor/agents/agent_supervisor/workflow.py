"""
agent_supervisor 工作流编排

- 维护全局状态
- 调度任务给 research/deploy/monitor
- 仲裁冲突
- 生成 supervisor 状态报告
"""

import argparse
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

from .scheduler import TaskScheduler, TaskType, TaskStatus, ScheduledTask
from .arbitrator import ConflictArbitrator, AgentAction

# 审计日志（可选依赖）
try:
    from audit.audit_logger import AuditLogger
    _AUDIT_AVAILABLE = True
except ImportError:
    _AUDIT_AVAILABLE = False


class SupervisorWorkflow:
    """Supervisor 工作流"""

    def __init__(
        self,
        poll_interval: int = 60,
        state_file: Optional[Path] = None,
    ):
        self.scheduler = TaskScheduler()
        self.arbitrator = ConflictArbitrator()
        self.poll_interval = poll_interval
        self.state_file = state_file or Path("/opt/dev/qstack/memory/supervisor_state.md")
        self.audit_logger = AuditLogger() if _AUDIT_AVAILABLE else None
        self._register_handlers()

    def _register_handlers(self):
        """注册任务处理器"""
        self.scheduler.register_handler(TaskType.RESEARCH, self._handle_research)
        self.scheduler.register_handler(TaskType.DEPLOY, self._handle_deploy)
        self.scheduler.register_handler(TaskType.MONITOR, self._handle_monitor)
        self.scheduler.register_handler(TaskType.AUDIT, self._handle_audit)

    def _handle_research(self, task: ScheduledTask) -> str:
        """处理研究任务"""
        desc = task.payload.get("description", "")
        # 实际应调用 agent_research.workflow.run
        return f"research task triggered: {desc}"

    def _handle_deploy(self, task: ScheduledTask) -> str:
        """处理部署任务"""
        strategy_id = task.payload.get("strategy_id", "")
        return f"deploy task triggered for {strategy_id}"

    def _handle_monitor(self, task: ScheduledTask) -> str:
        """处理监控任务"""
        return "monitor task triggered"

    def _handle_audit(self, task: ScheduledTask) -> str:
        """处理审计任务"""
        return "audit task triggered"

    def submit_task(
        self,
        task_type: TaskType,
        payload: dict,
        priority: str = "P2",
        dependencies: Optional[list] = None,
    ) -> ScheduledTask:
        """提交新任务"""
        action = AgentAction(
            agent="agent_supervisor",
            action=f"submit_{task_type.value}",
            strategy_id=payload.get("strategy_id", "global"),
            priority=priority,
        )
        conflict = self.arbitrator.check_conflict(action)
        if conflict:
            chosen = self.arbitrator.resolve(conflict, action)
            if chosen != action:
                # 如果有冲突且仲裁结果不是当前动作，则排队
                pass

        self.arbitrator.record_action(action)
        task = self.scheduler.schedule(task_type, payload, priority, dependencies)

        if self.audit_logger:
            self.audit_logger.log(
                agent="agent_supervisor",
                action="submit_task",
                resource=payload.get("strategy_id", "global"),
                details={
                    "task_id": task.task_id,
                    "task_type": task.task_type.value,
                    "priority": priority,
                    "conflict": conflict.conflict_type if conflict else None,
                },
            )

        return task

    def run_once(self) -> list:
        """执行一次调度循环"""
        return self.scheduler.execute_ready()

    def run_daemon(self):
        """常驻运行"""
        print(f"[{datetime.now()}] agent_supervisor 启动")
        while True:
            try:
                results = self.run_once()
                if results:
                    for task in results:
                        print(f"[{datetime.now()}] {task.task_id} {task.task_type.value} -> {task.status.value}")
                self._write_state()
            except Exception as e:
                print(f"[{datetime.now()}] supervisor 异常: {e}")
            time.sleep(self.poll_interval)

    def _write_state(self):
        """写入 supervisor 状态到记忆文件"""
        lines = [
            f"# Supervisor 状态 — {datetime.now().isoformat()}",
            "",
            "## 任务队列",
            "",
            "| 任务ID | 类型 | 优先级 | 状态 | 结果 |",
            "|--------|------|--------|------|------|",
        ]
        for task in self.scheduler.list_tasks():
            result = (task.result or task.error or "")[:30]
            lines.append(f"| {task.task_id} | {task.task_type.value} | {task.priority} | {task.status.value} | {result} |")

        lines.extend(["", "## 活跃策略", ""])
        for strategy_id, actions in self.arbitrator.get_active_strategies().items():
            lines.append(f"- **{strategy_id}**: {len(actions)} 个近期动作")

        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.state_file.write_text("\n".join(lines), encoding="utf-8")

    def get_status(self) -> dict:
        """获取当前状态"""
        return {
            "tasks": {
                status.value: len(self.scheduler.list_tasks(status))
                for status in TaskStatus
            },
            "active_strategies": len(self.arbitrator.get_active_strategies()),
        }


def main():
    parser = argparse.ArgumentParser(description="agent_supervisor 监管 Agent")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="运行一次调度循环")
    run_parser.add_argument("--daemon", action="store_true", help="常驻运行")

    status_parser = subparsers.add_parser("status", help="查看状态")

    submit_parser = subparsers.add_parser("submit", help="提交任务")
    submit_parser.add_argument("type", choices=["research", "deploy", "monitor", "audit"])
    submit_parser.add_argument("--payload", default="{}", help="JSON payload")
    submit_parser.add_argument("--priority", default="P2", help="P0/P1/P2")

    args = parser.parse_args()

    workflow = SupervisorWorkflow()

    if args.command == "run":
        if args.daemon:
            workflow.run_daemon()
        else:
            results = workflow.run_once()
            print(f"执行了 {len(results)} 个任务")
            for task in results:
                print(f"  {task.task_id}: {task.status.value}")

    elif args.command == "status":
        status = workflow.get_status()
        print(yaml.safe_dump(status, allow_unicode=True))

    elif args.command == "submit":
        import json
        task = workflow.submit_task(
            TaskType(args.type),
            json.loads(args.payload),
            priority=args.priority,
        )
        print(f"已提交任务: {task.task_id}")


if __name__ == "__main__":
    import yaml  # noqa: F401
    main()
