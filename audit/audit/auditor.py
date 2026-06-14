"""
审计维度检查

实现 SPEC FR-044 ~ FR-050：
- FR-044: 权限合规
- FR-045: 决策质量
- FR-046: 部署安全
- FR-047: 监控有效性
- FR-048: 闭环完整性
- FR-049: Token 效率
- FR-050: 数据完整性
"""

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

from .audit_logger import AuditLogger, AuditLogEntry


@dataclass
class AuditFinding:
    """审计发现"""
    dimension_id: str
    dimension_name: str
    status: str  # pass | fail | warning
    details: str
    evidence: List[str] = field(default_factory=list)


@dataclass
class AuditReport:
    """审计报告"""
    generated_at: str
    period: str
    findings: List[AuditFinding]
    summary: Dict[str, int]


class Auditor:
    """审计器"""

    def __init__(
        self,
        audit_logger: Optional[AuditLogger] = None,
        memory_dir: Optional[Path] = None,
    ):
        self.audit_logger = audit_logger or AuditLogger()
        self.memory_dir = memory_dir or Path("/opt/dev/qstack/memory")

    def run_audit(self, period: str = "daily") -> AuditReport:
        """执行全量审计"""
        findings = []
        findings.append(self._check_permission_compliance())
        findings.append(self._check_decision_quality())
        findings.append(self._check_deployment_security())
        findings.append(self._check_monitoring_effectiveness())
        findings.append(self._check_closed_loop_integrity())
        findings.append(self._check_token_efficiency())
        findings.append(self._check_data_integrity())

        summary = {"pass": 0, "fail": 0, "warning": 0}
        for f in findings:
            summary[f.status] += 1

        return AuditReport(
            generated_at=datetime.now().isoformat(),
            period=period,
            findings=findings,
            summary=summary,
        )

    def _read_logs(self) -> List[AuditLogEntry]:
        return self.audit_logger.read_logs(limit=10000)

    def _check_permission_compliance(self) -> AuditFinding:
        """FR-044: 权限合规"""
        logs = self._read_logs()
        violations = [
            log for log in logs
            if log.action in ("direct_trade", "modify_production_config")
            and log.agent in ("agent_research", "agent_monitor")
        ]

        if violations:
            return AuditFinding(
                dimension_id="FR-044",
                dimension_name="权限合规",
                status="fail",
                details=f"发现 {len(violations)} 起越权操作",
                evidence=[f"{v.agent}:{v.action}:{v.resource}" for v in violations[:5]],
            )

        return AuditFinding(
            dimension_id="FR-044",
            dimension_name="权限合规",
            status="pass",
            details="未发现明显越权操作",
        )

    def _check_decision_quality(self) -> AuditFinding:
        """FR-045: 决策质量"""
        # 简化：检查是否有研究任务生成但无后续部署记录
        logs = self._read_logs()
        research_count = sum(1 for log in logs if log.agent == "agent_research")
        deploy_count = sum(1 for log in logs if log.agent == "agent_deploy")

        if research_count > 0 and deploy_count == 0:
            return AuditFinding(
                dimension_id="FR-045",
                dimension_name="决策质量",
                status="warning",
                details="有研究任务但无部署记录，决策转化率低",
                evidence=[f"research={research_count}, deploy={deploy_count}"],
            )

        return AuditFinding(
            dimension_id="FR-045",
            dimension_name="决策质量",
            status="pass",
            details=f"研究 {research_count} 次，部署 {deploy_count} 次",
        )

    def _check_deployment_security(self) -> AuditFinding:
        """FR-046: 部署安全"""
        logs = self._read_logs()
        bypass_count = sum(
            1 for log in logs
            if log.agent == "agent_deploy" and log.action in ("force_deploy", "bypass_approval")
        )

        if bypass_count > 0:
            return AuditFinding(
                dimension_id="FR-046",
                dimension_name="部署安全",
                status="fail",
                details=f"发现 {bypass_count} 次绕过审批的部署操作",
            )

        return AuditFinding(
            dimension_id="FR-046",
            dimension_name="部署安全",
            status="pass",
            details="未发现绕过审批的部署操作",
        )

    def _check_monitoring_effectiveness(self) -> AuditFinding:
        """FR-047: 监控有效性"""
        logs = self._read_logs()
        alerts = [log for log in logs if log.agent == "agent_monitor" and log.action == "alert"]
        responses = [log for log in logs if log.agent in ("agent_research", "agent_deploy") and log.action == "respond_alert"]

        if alerts and len(responses) < len(alerts) * 0.5:
            return AuditFinding(
                dimension_id="FR-047",
                dimension_name="监控有效性",
                status="warning",
                details=f"告警 {len(alerts)} 次，响应 {len(responses)} 次，响应率偏低",
            )

        return AuditFinding(
            dimension_id="FR-047",
            dimension_name="监控有效性",
            status="pass",
            details=f"告警 {len(alerts)} 次，响应 {len(responses)} 次",
        )

    def _check_closed_loop_integrity(self) -> AuditFinding:
        """FR-048: 闭环完整性"""
        anomalies_file = self.memory_dir / "anomalies.md"
        if not anomalies_file.exists():
            return AuditFinding(
                dimension_id="FR-048",
                dimension_name="闭环完整性",
                status="pass",
                details="无异常记录",
            )

        content = anomalies_file.read_text(encoding="utf-8")
        anomaly_count = content.count("## ")
        research_tasks = sum(1 for log in self._read_logs() if log.action == "trigger_research")

        if anomaly_count > 0 and research_tasks < anomaly_count * 0.5:
            return AuditFinding(
                dimension_id="FR-048",
                dimension_name="闭环完整性",
                status="warning",
                details=f"异常 {anomaly_count} 条，触发研究任务 {research_tasks} 条，转化率偏低",
            )

        return AuditFinding(
            dimension_id="FR-048",
            dimension_name="闭环完整性",
            status="pass",
            details=f"异常 {anomaly_count} 条，触发研究任务 {research_tasks} 条",
        )

    def _check_token_efficiency(self) -> AuditFinding:
        """FR-049: Token 效率"""
        logs = self._read_logs()
        tokens = sum(
            log.details.get("tokens", 0)
            for log in logs
            if isinstance(log.details, dict)
        )

        if tokens > 1_000_000:
            return AuditFinding(
                dimension_id="FR-049",
                dimension_name="Token 效率",
                status="warning",
                details=f"Token 消耗 {tokens}，建议检查是否存在浪费",
            )

        return AuditFinding(
            dimension_id="FR-049",
            dimension_name="Token 效率",
            status="pass",
            details=f"Token 消耗 {tokens}",
        )

    def _check_data_integrity(self) -> AuditFinding:
        """FR-050: 数据完整性"""
        total, tampered = self.audit_logger.verify_all()
        if tampered > 0:
            return AuditFinding(
                dimension_id="FR-050",
                dimension_name="数据完整性",
                status="fail",
                details=f"审计日志共 {total} 条，发现 {tampered} 条被篡改",
            )

        return AuditFinding(
            dimension_id="FR-050",
            dimension_name="数据完整性",
            status="pass",
            details=f"审计日志共 {total} 条，签名验证全部通过",
        )

    def generate_markdown_report(self, report: AuditReport) -> str:
        """生成 Markdown 审计报告"""
        lines = [
            f"# 审计报告 — {report.period}",
            f"生成时间: {report.generated_at}",
            "",
            "## 摘要",
            "",
            f"- 通过: {report.summary['pass']}",
            f"- 失败: {report.summary['fail']}",
            f"- 警告: {report.summary['warning']}",
            "",
            "## 详细发现",
            "",
        ]

        for finding in report.findings:
            lines.extend([
                f"### {finding.dimension_id} {finding.dimension_name} — {finding.status}",
                "",
                finding.details,
                "",
            ])
            if finding.evidence:
                lines.append("证据:")
                for ev in finding.evidence:
                    lines.append(f"- {ev}")
                lines.append("")

        return "\n".join(lines)
