"""
文件操作工具：读、写、编辑
"""

from pathlib import Path

from ..core.tool_base import BaseTool, ToolDefinition, ToolResult
from ..utils.path_utils import safe_path


class ReadFileTool(BaseTool):
    """读取文件内容"""

    def __init__(self, base_dir: Path):
        self.base_dir = base_dir

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="read_file",
            description="Read contents of a file. Optionally limit number of lines.",
            input_schema={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path relative to workspace"},
                    "limit": {"type": "integer", "description": "Max lines to read"},
                },
                "required": ["path"],
            },
        )

    def execute(self, path: str, limit: int = None, **kwargs) -> ToolResult:
        try:
            fp = safe_path(path, self.base_dir)
            if not fp.exists():
                return ToolResult(
                    content="", success=False, error=f"File not found: {path}"
                )

            lines = fp.read_text().splitlines()
            if limit and limit < len(lines):
                lines = lines[:limit] + [f"... ({len(lines) - limit} more lines)"]

            content = "\n".join(lines)
            if len(content) > 50000:
                content = content[:50000] + f"\n... ({len(content) - 50000} more chars truncated)"

            return ToolResult(content=content)

        except ValueError as e:
            return ToolResult(content="", success=False, error=str(e))
        except Exception as e:
            return ToolResult(content="", success=False, error=str(e))


class WriteFileTool(BaseTool):
    """写入文件内容"""

    def __init__(self, base_dir: Path):
        self.base_dir = base_dir

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="write_file",
            description="Write content to a file. Creates parent directories if needed.",
            input_schema={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path relative to workspace"},
                    "content": {"type": "string", "description": "File content"},
                },
                "required": ["path", "content"],
            },
        )

    def execute(self, path: str, content: str, **kwargs) -> ToolResult:
        try:
            fp = safe_path(path, self.base_dir)
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(content)
            return ToolResult(content=f"Wrote {len(content)} bytes to {path}")
        except ValueError as e:
            return ToolResult(content="", success=False, error=str(e))
        except Exception as e:
            return ToolResult(content="", success=False, error=str(e))


class EditFileTool(BaseTool):
    """编辑文件（精确替换文本）"""

    def __init__(self, base_dir: Path):
        self.base_dir = base_dir

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="edit_file",
            description="Replace exact text in a file. The old_text must match exactly.",
            input_schema={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path relative to workspace"},
                    "old_text": {"type": "string", "description": "Exact text to replace"},
                    "new_text": {"type": "string", "description": "Replacement text"},
                },
                "required": ["path", "old_text", "new_text"],
            },
        )

    def execute(self, path: str, old_text: str, new_text: str, **kwargs) -> ToolResult:
        try:
            fp = safe_path(path, self.base_dir)
            if not fp.exists():
                return ToolResult(
                    content="", success=False, error=f"File not found: {path}"
                )

            content = fp.read_text()
            if old_text not in content:
                return ToolResult(
                    content="",
                    success=False,
                    error=f"Text not found in {path}. Make sure it matches exactly (including whitespace).",
                )

            fp.write_text(content.replace(old_text, new_text, 1))
            return ToolResult(content=f"Edited {path}")

        except ValueError as e:
            return ToolResult(content="", success=False, error=str(e))
        except Exception as e:
            return ToolResult(content="", success=False, error=str(e))
