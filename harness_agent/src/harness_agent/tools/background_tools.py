"""
后台任务工具
"""

from ..core.tool_base import BaseTool, ToolDefinition, ToolResult
from ..core.background_manager import BackgroundManager


class BackgroundRunTool(BaseTool):
    """在后台运行命令"""

    def __init__(self, manager: BackgroundManager):
        self.manager = manager

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="background_run",
            description="Run a long command in the background. Returns a task_id immediately. Use check_background to get results later.",
            input_schema={
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Shell command to run in background"},
                    "timeout": {"type": "integer", "description": "Timeout in seconds (default 300)", "default": 300},
                },
                "required": ["command"],
            },
        )

    def execute(self, command: str, timeout: int = 300, **kwargs) -> ToolResult:
        try:
            task_id = self.manager.submit(command, timeout)
            return ToolResult(
                content=f"Background task {task_id} started: {command[:80]}"
            )
        except Exception as e:
            return ToolResult(content="", success=False, error=str(e))


class BackgroundCheckTool(BaseTool):
    """检查后台任务状态"""

    def __init__(self, manager: BackgroundManager):
        self.manager = manager

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="check_background",
            description="Check the status of a background task by task_id, or list all tasks if no id given.",
            input_schema={
                "type": "object",
                "properties": {
                    "task_id": {"type": "string", "description": "Task ID to check"},
                },
            },
        )

    def execute(self, task_id: str = None, **kwargs) -> ToolResult:
        if task_id:
            task = self.manager.get(task_id)
            if not task:
                return ToolResult(content="", success=False, error=f"Unknown task: {task_id}")
            return ToolResult(
                content=f"[{task.status}] {task.command[:60]}\nResult: {task.result[:500]}"
            )
        return ToolResult(content=self.manager.render_list())
