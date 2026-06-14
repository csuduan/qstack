"""
审计模块 CLI
"""

import argparse
from datetime import datetime
from pathlib import Path

from .audit_logger import AuditLogger
from .auditor import Auditor


def main():
    parser = argparse.ArgumentParser(description="qstack 审计工具")
    subparsers = parser.add_subparsers(dest="command", required=True)

    log_parser = subparsers.add_parser("log", help="记录审计日志")
    log_parser.add_argument("agent", help="Agent 名称")
    log_parser.add_argument("action", help="动作")
    log_parser.add_argument("resource", help="资源")
    log_parser.add_argument("--details", default="{}", help="JSON details")

    verify_parser = subparsers.add_parser("verify", help="验证审计日志完整性")

    report_parser = subparsers.add_parser("report", help="生成审计报告")
    report_parser.add_argument("--period", default="daily", help="报告周期")
    report_parser.add_argument("--output", help="输出文件路径")

    args = parser.parse_args()

    logger = AuditLogger()

    if args.command == "log":
        import json
        entry = logger.log(
            agent=args.agent,
            action=args.action,
            resource=args.resource,
            details=json.loads(args.details),
        )
        print(f"已记录: {entry.timestamp} {entry.agent} {entry.action}")

    elif args.command == "verify":
        total, tampered = logger.verify_all()
        print(f"总日志: {total}, 篡改: {tampered}")
        exit(0 if tampered == 0 else 1)

    elif args.command == "report":
        auditor = Auditor(audit_logger=logger)
        report = auditor.run_audit(period=args.period)
        md = auditor.generate_markdown_report(report)

        if args.output:
            output_path = Path(args.output)
            output_path.write_text(md, encoding="utf-8")
            print(f"报告已保存: {output_path}")
        else:
            print(md)


if __name__ == "__main__":
    main()
