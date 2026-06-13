"""
Bash 命令执行工具
"""

import subprocess
from pathlib import Path

from ..core.tool_base import BaseTool, ToolDefinition, ToolResult


class BashTool(BaseTool):
    """执行 shell 命令"""

    DANGEROUS_PATTERNS = [
        "rm -rf /", "sudo", "shutdown", "reboot", "> /dev/",
        "mkfs", "dd if=", ":(){ :|:& };:", "curl .* | sh",
    ]

    def __init__(self, workdir: Path, timeout: int = 120):
        self.workdir = workdir
        self.timeout = timeout

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="bash",
            description="Run a shell command in the working directory.",
            input_schema={
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Shell command to execute"},
                    "timeout": {"type": "integer", "description": "Timeout in seconds (default 120)"},
                },
                "required": ["command"],
            },
        )

    def execute(self, command: str, timeout: int = None, **kwargs) -> ToolResult:
        # 安全检查
        for pattern in self.DANGEROUS_PATTERNS:
            if pattern in command:
                return ToolResult(
                    content="",
                    success=False,
                    error=f"Dangerous command blocked: {command[:50]}"
                )

        actual_timeout = timeout or self.timeout

        try:
            result = subprocess.run(
                command, shell=True, cwd=self.workdir,
                capture_output=True, text=True, timeout=actual_timeout,
            )
            output = (result.stdout + result.stderr).strip()
            if not output:
                output = "(no output)"

            # 截断过长输出
            if len(output) > 50000:
                output = output[:50000] + f"\n... ({len(output) - 50000} more chars truncated)"

            return ToolResult(content=output, success=result.returncode == 0)

        except subprocess.TimeoutExpired:
            return ToolResult(
                content="",
                success=False,
                error=f"Command timed out after {actual_timeout}s"
            )
        except Exception as e:
            return ToolResult(
                content="",
                success=False,
                error=str(e)
            )
