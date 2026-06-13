"""
Skill 加载工具
"""

from ..core.tool_base import BaseTool, ToolDefinition, ToolResult
from ..core.skill_loader import SkillLoader


class SkillLoadTool(BaseTool):
    """加载 Skill 知识包"""

    def __init__(self, loader: SkillLoader):
        self.loader = loader

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="load_skill",
            description="Load specialized knowledge by skill name. Use this when you need domain-specific guidance (e.g., strategy patterns, risk rules).",
            input_schema={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Skill name to load"},
                },
                "required": ["name"],
            },
        )

    def execute(self, name: str, **kwargs) -> ToolResult:
        if name not in self.loader.skills:
            available = ", ".join(self.loader.list_skills())
            return ToolResult(
                content="",
                success=False,
                error=f"Unknown skill '{name}'. Available: {available or 'none'}",
            )
        return ToolResult(content=self.loader.format_for_prompt(name))
