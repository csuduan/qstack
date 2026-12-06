"""
日终报告生成器

SPEC FR-037 要求收盘后 30 分钟内自动生成报告，包含：
1. 账户概览
2. 策略表现
3. 成交分析
4. 风险指标
5. 异常事件
6. 明日关注
7. 反馈记录
"""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .feedback_engine import TriggerEvent
from .metrics import Snapshot


@dataclass
class EodReport:
    """日终报告"""

    date: str
    markdown: str
    html: str
    file_path: Path | None = None


class EodReportGenerator:
    """日终报告生成器"""

    def __init__(self, output_dir: Path | None = None):
        self.output_dir = output_dir or Path("/opt/dev/qstack/artifacts/reports/eod")
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def generate(
        self,
        snapshot: Snapshot,
        history: list[Snapshot],
        events: list[TriggerEvent],
    ) -> EodReport:
        """生成日终报告"""
        date_str = snapshot.timestamp.strftime("%Y-%m-%d")
        md = self._build_markdown(snapshot, history, events, date_str)
        html = self._build_html(snapshot, history, events, date_str)

        file_path = self.output_dir / f"eod_report_{date_str}.md"
        file_path.write_text(md, encoding="utf-8")

        html_path = self.output_dir / f"eod_report_{date_str}.html"
        html_path.write_text(html, encoding="utf-8")

        return EodReport(date=date_str, markdown=md, html=html, file_path=file_path)

    def _build_markdown(
        self,
        snapshot: Snapshot,
        history: list[Snapshot],
        events: list[TriggerEvent],
        date_str: str,
    ) -> str:
        lines = [
            f"# 日终报告 — {date_str}",
            "",
            f"生成时间: {datetime.now().isoformat()}",
            "",
            "## 1. 账户概览",
            "",
        ]

        if snapshot.account:
            acc = snapshot.account
            lines.extend(
                [
                    f"- 总资产: {acc.total_assets:,.2f}",
                    f"- 当日盈亏: {acc.daily_pnl:+,.2f}",
                    f"- 保证金占用: {acc.margin_used:,.2f}",
                    f"- 可用资金: {acc.available:,.2f}",
                    f"- 累计盈亏: {acc.total_pnl:+,.2f}",
                ]
            )
        else:
            lines.append("- 暂无账户数据")

        lines.extend(["", "## 2. 策略表现", ""])
        if snapshot.strategies:
            lines.append("| 策略 | 状态 | 当日盈亏 | 累计盈亏 | 交易次数 |")
            lines.append("|------|------|---------|---------|---------|")
            for s in snapshot.strategies:
                lines.append(
                    f"| {s.strategy_id} | {s.status} | {s.daily_pnl:+,.2f} | {s.total_pnl:+,.2f} | {s.trades_count} |"
                )
        else:
            lines.append("- 暂无策略数据")

        lines.extend(["", "## 3. 成交分析", ""])
        exec_m = snapshot.execution
        lines.extend(
            [
                f"- 总指令数: {exec_m.total_orders}",
                f"- 成交率: {exec_m.fill_rate:.2%}",
                f"- 完全成交: {exec_m.filled_orders}",
                f"- 部分成交: {exec_m.partial_orders}",
                f"- 已撤单: {exec_m.cancelled_orders}",
                f"- 平均滑点: {exec_m.avg_slippage:.4%}",
            ]
        )

        lines.extend(["", "## 4. 风险指标", ""])
        risk = snapshot.risk
        lines.extend(
            [
                f"- 最大回撤: {risk.max_drawdown:.2%}",
                f"- VaR(95%): {risk.var_95:,.2f}",
                f"- 保证金占用率: {risk.margin_usage_rate:.2%}",
                f"- 当日亏损: {risk.daily_loss:,.2f}",
            ]
        )

        lines.extend(["", "## 5. 异常事件", ""])
        if events:
            for e in events:
                lines.append(f"- **[{e.priority}] {e.rule_id} {e.rule_name}**: {e.action}")
        else:
            lines.append("- 当日无异常触发")

        lines.extend(["", "## 6. 明日关注", ""])
        if snapshot.positions:
            lines.append("- 当前持仓策略次日开盘需关注持仓风险与流动性")
        if events:
            lines.append("- 已触发反馈规则，建议次日开盘前评估是否调整参数或暂停策略")
        lines.append("- 关注宏观事件与持仓品种的夜盘波动")

        lines.extend(["", "## 7. 反馈记录", ""])
        lines.append(f"- 触发规则数: {len(events)}")
        lines.append(f"- 历史快照数: {len(history)}")
        lines.append(f"- 已写入 memory/anomalies.md: {len(events)} 条")

        return "\n".join(lines)

    def _build_html(
        self,
        snapshot: Snapshot,
        history: list[Snapshot],
        events: list[TriggerEvent],
        date_str: str,
    ) -> str:
        md = self._build_markdown(snapshot, history, events, date_str)
        # 简单转换 markdown 为 HTML
        html_lines = ["<html><head><meta charset='utf-8'><title>日终报告</title></head><body>"]
        for line in md.split("\n"):
            if line.startswith("# "):
                html_lines.append(f"<h1>{line[2:]}</h1>")
            elif line.startswith("## "):
                html_lines.append(f"<h2>{line[3:]}</h2>")
            elif line.startswith("| ") and "|" in line[1:]:
                # 跳过 markdown 表格分隔线
                if "---" not in line:
                    cells = [c.strip() for c in line.split("|")[1:-1]]
                    html_lines.append("<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>")
            elif line.startswith("- "):
                html_lines.append(f"<li>{line[2:]}</li>")
            elif line.strip() == "":
                html_lines.append("<br/>")
            else:
                html_lines.append(f"<p>{line}</p>")
        html_lines.append("</body></html>")
        return "\n".join(html_lines)
