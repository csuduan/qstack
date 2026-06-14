"""
Tests for audit.audit_logger
"""

import tempfile
from pathlib import Path

import pytest

from audit.audit_logger import AuditLogger


@pytest.fixture
def logger():
    tmpdir = tempfile.mkdtemp()
    log = AuditLogger(log_dir=Path(tmpdir), secret_key="test-key")
    yield log
    log.wal_file.unlink(missing_ok=True)


def test_log_and_read(logger):
    entry = logger.log("agent_research", "submit_strategy", "rb_test", {"sharpe": 1.2})
    logs = logger.read_logs()

    assert len(logs) == 1
    assert logs[0].agent == "agent_research"
    assert logs[0].action == "submit_strategy"
    assert logs[0].resource == "rb_test"


def test_signature_verification(logger):
    entry = logger.log("agent_deploy", "deploy", "rb_test", {})
    assert logger.verify(entry) is True


def test_tamper_detection(logger):
    entry = logger.log("agent_deploy", "deploy", "rb_test", {})
    entry.action = "malicious"
    assert logger.verify(entry) is False


def test_verify_all(logger):
    logger.log("agent_research", "action1", "r1", {})
    logger.log("agent_deploy", "action2", "r2", {})

    total, tampered = logger.verify_all()
    assert total == 2
    assert tampered == 0
