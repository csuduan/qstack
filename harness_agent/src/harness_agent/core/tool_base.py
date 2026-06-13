"""
工具基类与注册表
基于 learn-claude-code s02_tool_use 设计

每个工具 = 定义(schema) + 实现(handler)
注册表负责统一调度
"""

from abc import ABC, abstractmethod
from typing import Dict, Any, Callable, Optional
from dataclasses import dataclass


@dataclass
class ToolDefinition:
    """工具定义（用于 LLM tool_use）"""
    name: str
    description: str
    input_schema: Dict[str, Any]


@dataclass
class ToolResult:
    """工具执行结果"""
    content: str
    success: bool = True
    error: Optional[str] = None

    def __str__(self) -> str:
        if not self.success and self.error:
            return f"Error: {self.error}"
        return self.content


class BaseTool(ABC):
    """工具基类"""

    @property
    @abstractmethod
    def definition(self) -> ToolDefinition:
        """返回工具定义（schema）"""
        pass

    @abstractmethod
    def execute(self, **kwargs) -> ToolResult:
        """执行工具逻辑"""
        pass


class ToolRegistry:
    """
    工具注册表
    统一管理所有工具的注册、查找和调度
    """

    def __init__(self):
        self._tools: Dict[str, BaseTool] = {}
        self._handlers: Dict[str, Callable] = {}

    def register(self, tool: BaseTool) -> None:
        """注册一个工具"""
        self._tools[tool.definition.name] = tool
        self._handlers[tool.definition.name] = tool.execute

    def get(self, name: str) -> Optional[BaseTool]:
        """按名称获取工具"""
        return self._tools.get(name)

    def get_handler(self, name: str) -> Optional[Callable]:
        """按名称获取工具处理器"""
        return self._handlers.get(name)

    def get_definitions(self) -> list[Dict[str, Any]]:
        """获取所有工具定义（用于 LLM 的 tools 参数）"""
        defs = []
        for tool in self._tools.values():
            d = tool.definition
            defs.append({
                "name": d.name,
                "description": d.description,
                "input_schema": d.input_schema,
            })
        return defs

    def dispatch(self, name: str, **kwargs) -> ToolResult:
        """
        调度工具执行

        Args:
            name: 工具名称
            **kwargs: 工具参数

        Returns:
            ToolResult

        Raises:
            ToolNotFoundError: 工具不存在
        """
        tool = self._tools.get(name)
        if not tool:
            from .exceptions import ToolNotFoundError
            raise ToolNotFoundError(f"Unknown tool: {name}")

        try:
            return tool.execute(**kwargs)
        except Exception as e:
            return ToolResult(
                content="",
                success=False,
                error=str(e)
            )

    def list_tools(self) -> list[str]:
        """列出所有已注册工具名称"""
        return list(self._tools.keys())

    def __contains__(self, name: str) -> bool:
        return name in self._tools
