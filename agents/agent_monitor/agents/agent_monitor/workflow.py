"""
agent_monitor 工作流编排

- 定期采集 qtrader 指标
- 评估反馈触发规则
- 生成日终报告
- 写入记忆并触发研究任务
"""

import argparse
import os
import time
from datetime import datetime
from pathlib import Path

from agent_bus.bus import ZeroMQBus
from agent_bus.channels import MONITOR_FEEDBACK, SUPERVISOR_TASK
from agent_bus.envelope import MessageEnvelope, Priority

from .collector import QTraderCollector
from .eod_report import EodReportGenerator
from .feedback_engine import FeedbackContext, FeedbackTriggerEngine, TriggerEvent
from .metrics import Snapshot


class MonitorWorkflow:
    """监控 Agent 工作流"""

    def __init__(
        self,
        account_id: str | None = None,
        base_url: str | None = None,
        use_mock: bool = False,
        poll_interval: int = 300,
        history_size: int = 30,
        backtest_metrics: dict | None = None,
    ):
        self.collector = QTraderCollector(
            account_id=account_id,
            base_url=base_url,
            use_mock=use_mock,
        )
        self.feedback_engine = FeedbackTriggerEngine()
        self.report_generator = EodReportGenerator()
        self.poll_interval = poll_interval
        self.history: list[Snapshot] = []
        self.history_size = history_size
        self.backtest_metrics = backtest_metrics or {}
        self._last_eod_date: str | None = None

    def run_once(self) -> list[TriggerEvent]:
        """执行一次监控循环"""
        snapshot = self.collector.collect()
        self.history.append(snapshot)
        if len(self.history) > self.history_size:
            self.history = self.history[-self.history_size :]

        context = FeedbackContext(
            snapshot=snapshot,
            history=self.history,
            backtest_metrics=self.backtest_metrics,
        )
        events = self.feedback_engine.evaluate(context)

        # 写入异常记忆
        if events:
            self._write_anomalies(events)

        # 日终报告
        self._maybe_generate_eod_report(snapshot, events)

        return events

    def run_daemon(self):
        """常驻运行"""
        print(f"[{datetime.now()}] agent_monitor 启动，轮询间隔 {self.poll_interval}s")
        while True:
            try:
                events = self.run_once()
                if events:
                    print(f"[{datetime.now()}] 触发 {len(events)} 条规则: {[e.rule_id for e in events]}")
            except Exception as e:
                print(f"[{datetime.now()}] 监控循环异常: {e}")

            time.sleep(self.poll_interval)

    def _maybe_generate_eod_report(self, snapshot: Snapshot, events: list[TriggerEvent]):
        """在收盘后生成日终报告（每天一次）"""
        now = datetime.now()
        date_str = now.strftime("%Y-%m-%d")

        # 简单判断：如果已经是收盘后（15:30 之后）且当天未生成过
        market_close = now.replace(hour=15, minute=30, second=0, microsecond=0)
        if now < market_close:
            return

        if self._last_eod_date == date_str:
            return

        report = self.report_generator.generate(snapshot, self.history, events)
        self._last_eod_date = date_str
        print(f"[{datetime.now()}] 日终报告已生成: {report.file_path}")

    def _write_anomalies(self, events: list[TriggerEvent]):
        """将触发事件写入 memory/anomalies.md"""
        anomalies_path = Path("/opt/dev/qstack/memory/anomalies.md")
        anomalies_path.parent.mkdir(parents=True, exist_ok=True)

        lines = [f"\n## {datetime.now().isoformat()} — agent_monitor 异常触发\n"]
        for e in events:
            lines.extend(
                [
                    f"- **规则**: {e.rule_id} {e.rule_name}",
                    f"  - 优先级: {e.priority}",
                    f"  - 动作: {e.action}",
                    f"  - 详情: {e.details}",
                    "",
                ]
            )

        with anomalies_path.open("a", encoding="utf-8") as f:
            f.write("\n".join(lines))

    def close(self):
        self.collector.close()


def service_main():
    """monitor Agent 服务入口：连接 Agent Bus 并常驻运行。"""
    parser = argparse.ArgumentParser(description="agent_monitor 服务入口")
    parser.add_argument("--mock", action="store_true", help="使用 mock 数据")
    parser.add_argument("--account-id", default=os.getenv("QTRADER_ACCOUNT_ID"), help="qtrader 账户 ID")
    parser.add_argument("--base-url", default=os.getenv("QTRADER_BASE_URL"), help="qtrader Manager URL")
    parser.add_argument("--interval", type=int, default=300, help="轮询间隔秒数")
    parser.add_argument("--transport", default="ipc", choices=["ipc", "tcp"], help="Agent Bus 传输方式")
    args = parser.parse_args()

    workflow = MonitorWorkflow(
        account_id=args.account_id,
        base_url=args.base_url,
        use_mock=args.mock,
        poll_interval=args.interval,
    )

    bus = ZeroMQBus(agent_name="monitor", transport=args.transport)
    bus.bind()
    bus.subscribe(SUPERVISOR_TASK, "supervisor", lambda env: _handle_supervisor_task(env, workflow, bus))
    bus.start()

    try:
        workflow.run_daemon()
    finally:
        workflow.close()
        bus.stop()


def _handle_supervisor_task(
    envelope: MessageEnvelope,
    workflow: MonitorWorkflow,
    bus: ZeroMQBus,
) -> None:
    """处理 supervisor 下发的任务。"""
    payload = envelope.payload
    action = payload.get("action", "run_once")

    if action == "run_once":
        events = workflow.run_once()
        bus.publish(
            MONITOR_FEEDBACK,
            MessageEnvelope.create(
                source="monitor",
                channel=MONITOR_FEEDBACK,
                payload={
                    "action": "run_once",
                    "events": [{"rule_id": e.rule_id, "priority": e.priority} for e in events],
                },
                priority=Priority.P1 if any(e.priority == "P0" for e in events) else Priority.P2,
            ),
        )
    elif action == "set_interval":
        workflow.poll_interval = payload.get("interval", workflow.poll_interval)
        bus.publish(
            MONITOR_FEEDBACK,
            MessageEnvelope.create(
                source="monitor",
                channel=MONITOR_FEEDBACK,
                payload={"action": "set_interval", "interval": workflow.poll_interval},
            ),
        )


def main():
    parser = argparse.ArgumentParser(description="agent_monitor 监控与反馈 Agent")
    parser.add_argument("--run-once", action="store_true", help="运行一次后退出")
    parser.add_argument("--mock", action="store_true", help="使用 mock 数据")
    parser.add_argument("--account-id", default=os.getenv("QTRADER_ACCOUNT_ID"), help="qtrader 账户 ID")
    parser.add_argument("--base-url", default=os.getenv("QTRADER_BASE_URL"), help="qtrader Manager URL")
    parser.add_argument("--interval", type=int, default=300, help="轮询间隔秒数")
    parser.add_argument("--backtest-metrics", help="回测指标 YAML 文件路径（用于偏差检测）")
    args = parser.parse_args()

    backtest_metrics = {}
    if args.backtest_metrics and Path(args.backtest_metrics).exists():
        import yaml

        with open(args.backtest_metrics, encoding="utf-8") as f:
            backtest_metrics = yaml.safe_load(f).get("backtest", {}).get("metrics", {})

    workflow = MonitorWorkflow(
        account_id=args.account_id,
        base_url=args.base_url,
        use_mock=args.mock,
        poll_interval=args.interval,
        backtest_metrics=backtest_metrics,
    )

    try:
        if args.run_once:
            events = workflow.run_once()
            print(f"监控完成，触发规则数: {len(events)}")
            for e in events:
                print(f"  - {e.rule_id} {e.rule_name} ({e.priority})")
        else:
            workflow.run_daemon()
    finally:
        workflow.close()


if __name__ == "__main__":
    main()
