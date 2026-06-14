"""
审计日志 WAL

- 追加写入审计日志文件
- 可选数字签名保证不可篡改
"""

import hashlib
import json
import os
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path
from typing import Optional


@dataclass
class AuditLogEntry:
    """审计日志条目"""
    timestamp: str
    agent: str
    action: str
    resource: str
    details: dict
    decision_chain: Optional[str] = None
    signature: Optional[str] = None


class AuditLogger:
    """审计日志器"""

    def __init__(
        self,
        log_dir: Optional[Path] = None,
        secret_key: Optional[str] = None,
    ):
        self.log_dir = log_dir or Path("/opt/dev/qstack/artifacts/audit")
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.wal_file = self.log_dir / "audit.wal"
        self.secret_key = secret_key or os.getenv("QSTACK_AUDIT_SECRET", "default-secret")

    def log(
        self,
        agent: str,
        action: str,
        resource: str,
        details: dict,
        decision_chain: Optional[str] = None,
    ) -> AuditLogEntry:
        """记录审计日志"""
        entry = AuditLogEntry(
            timestamp=datetime.now().isoformat(),
            agent=agent,
            action=action,
            resource=resource,
            details=details,
            decision_chain=decision_chain,
        )
        entry.signature = self._sign(entry)

        with self.wal_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(asdict(entry), ensure_ascii=False) + "\n")

        return entry

    def _sign(self, entry: AuditLogEntry) -> str:
        """使用 HMAC 生成日志签名"""
        data = f"{entry.timestamp}|{entry.agent}|{entry.action}|{entry.resource}|{json.dumps(entry.details, sort_keys=True)}"
        return hashlib.sha256((data + self.secret_key).encode()).hexdigest()[:32]

    def verify(self, entry: AuditLogEntry) -> bool:
        """验证日志签名"""
        expected = self._sign(entry)
        return expected == entry.signature

    def read_logs(self, limit: int = 1000) -> list:
        """读取审计日志"""
        if not self.wal_file.exists():
            return []

        logs = []
        with self.wal_file.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                data = json.loads(line)
                entry = AuditLogEntry(**data)
                logs.append(entry)

        return logs[-limit:]

    def verify_all(self) -> tuple:
        """验证所有日志完整性"""
        logs = self.read_logs(limit=100000)
        tampered = [log for log in logs if not self.verify(log)]
        return len(logs), len(tampered)
