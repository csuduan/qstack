"""
Tests for audit.auditor
"""

import tempfile
from pathlib import Path

import pytest

from audit.audit_logger import AuditLogger
from audit.auditor import Auditor


@pytest.fixture
def auditor():
    tmpdir = tempfile.mkdtemp()
    log_dir = Path(tmpdir) / "audit"
    log_dir.mkdir()
    logger = AuditLogger(log_dir=log_dir, secret_key="test-key")
    memory_dir = Path(tmpdir) / "memory"
    memory_dir.mkdir()
    return Auditor(audit_logger=logger, memory_dir=memory_dir)


def test_permission_compliance_pass(auditor):
    auditor.audit_logger.log("agent_research", "submit_strategy", "rb_test", {})
    report = auditor.run_audit()

    fr044 = next(f for f in report.findings if f.dimension_id == "FR-044")
    assert fr044.status == "pass"


def test_permission_compliance_fail(auditor):
    auditor.audit_logger.log("agent_research", "direct_trade", "rb_test", {})
    report = auditor.run_audit()

    fr044 = next(f for f in report.findings if f.dimension_id == "FR-044")
    assert fr044.status == "fail"


def test_deployment_security_fail(auditor):
    auditor.audit_logger.log("agent_deploy", "bypass_approval", "rb_test", {})
    report = auditor.run_audit()

    fr046 = next(f for f in report.findings if f.dimension_id == "FR-046")
    assert fr046.status == "fail"


def test_data_integrity(auditor):
    auditor.audit_logger.log("agent_research", "action", "r1", {})
    report = auditor.run_audit()

    fr050 = next(f for f in report.findings if f.dimension_id == "FR-050")
    assert fr050.status == "pass"


def test_generate_markdown_report(auditor):
    auditor.audit_logger.log("agent_research", "action", "r1", {})
    report = auditor.run_audit()
    md = auditor.generate_markdown_report(report)

    assert "审计报告" in md
    assert "FR-044" in md
    assert "摘要" in md
