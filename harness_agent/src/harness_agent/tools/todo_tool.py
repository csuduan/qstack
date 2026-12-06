"""
Todo 管理工具
基于 learn-claude-code s03_todo_write 设计

提供轻量级的待办事项追踪，适合当前会话内的快速任务管理
"""

from dataclasses import dataclass

from ..core.tool_base import BaseTool, ToolDefinition, ToolResult


@dataclass
class TodoItem:
    content: str
    status: str = "pending"  # pending | in_progress | completed
    active_form: str = ""


class TodoManager:
    """Todo 状态管理器（内存中）"""

    def __init__(self):
        self.items: list[TodoItem] = []

    def update(self, items_data: list[dict]) -> str:
        """
        批量更新 todo 列表

        Args:
            items_data: 列表，每项包含 content, status, activeForm

        Returns:
            渲染后的 todo 列表字符串
        """
        validated = []
        in_progress_count = 0

        for i, item in enumerate(items_data):
            content = str(item.get("content", "")).strip()
            status = str(item.get("status", "pending")).lower()
            active_form = str(item.get("activeForm", "")).strip()

            if not content:
                raise ValueError(f"Item {i}: content required")
            if status not in ("pending", "in_progress", "completed"):
                raise ValueError(f"Item {i}: invalid status '{status}'")
            if not active_form:
                raise ValueError(f"Item {i}: activeForm required")
            if status == "in_progress":
                in_progress_count += 1

            validated.append(
                TodoItem(
                    content=content,
                    status=status,
                    active_form=active_form,
                )
            )

        if len(validated) > 20:
            raise ValueError("Max 20 todos")
        if in_progress_count > 1:
            raise ValueError("Only one in_progress allowed")

        self.items = validated
        return self.render()

    def render(self) -> str:
        """渲染 todo 列表为字符串"""
        if not self.items:
            return "No todos."

        lines = []
        for item in self.items:
            marker = {
                "completed": "[x]",
                "in_progress": "[>]",
                "pending": "[ ]",
            }.get(item.status, "[?]")
            suffix = f" <- {item.active_form}" if item.status == "in_progress" else ""
            lines.append(f"{marker} {item.content}{suffix}")

        done = sum(1 for t in self.items if t.status == "completed")
        lines.append(f"\n({done}/{len(self.items)} completed)")
        return "\n".join(lines)

    def has_open_items(self) -> bool:
        """是否有未完成的 todo"""
        return any(item.status != "completed" for item in self.items)


class TodoTool(BaseTool):
    """TodoWrite 工具"""

    def __init__(self, manager: TodoManager):
        self.manager = manager

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="TodoWrite",
            description="Update the task tracking list. Each item needs content, status (pending/in_progress/completed), and activeForm (present continuous verb phrase shown while in_progress).",
            input_schema={
                "type": "object",
                "properties": {
                    "items": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "content": {"type": "string"},
                                "status": {"type": "string", "enum": ["pending", "in_progress", "completed"]},
                                "activeForm": {"type": "string"},
                            },
                            "required": ["content", "status", "activeForm"],
                        },
                    },
                },
                "required": ["items"],
            },
        )

    def execute(self, items: list[dict], **kwargs) -> ToolResult:
        try:
            result = self.manager.update(items)
            return ToolResult(content=result)
        except ValueError as e:
            return ToolResult(content="", success=False, error=str(e))
        except Exception as e:
            return ToolResult(content="", success=False, error=str(e))
