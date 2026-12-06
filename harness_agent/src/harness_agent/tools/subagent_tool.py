"""
子代理工具
"""

from ..core.subagent import SubagentRunner
from ..core.tool_base import BaseTool, ToolDefinition, ToolResult


class SubagentTool(BaseTool):
    """启动子代理执行隔离任务"""

    def __init__(self, runner: SubagentRunner):
        self.runner = runner

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="subagent",
            description=(
                "Spawn a subagent for isolated work. "
                "Use Explore for read-only research (code reading, analysis). "
                "Use general-purpose for tasks that need file writes. "
                "The subagent runs in its own context and returns a summary."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "prompt": {
                        "type": "string",
                        "description": "Detailed prompt for the subagent",
                    },
                    "agent_type": {
                        "type": "string",
                        "enum": ["Explore", "general-purpose"],
                        "description": "Explore=read-only, general-purpose=read-write",
                        "default": "Explore",
                    },
                },
                "required": ["prompt"],
            },
        )

    def execute(self, prompt: str, agent_type: str = "Explore", **kwargs) -> ToolResult:
        try:
            result = self.runner.run(prompt, agent_type=agent_type)
            return ToolResult(content=result)
        except Exception as e:
            return ToolResult(content="", success=False, error=str(e))
