"""
任务系统工具
基于 learn-claude-code s07_task_system 设计

持久化的文件任务管理，支持依赖关系
"""

import json
from pathlib import Path
from typing import Optional, List

from ..core.tool_base import BaseTool, ToolDefinition, ToolResult


class TaskManager:
    """
    基于文件的任务管理系统
    任务以 JSON 文件形式存储在 TASKS_DIR 中
    """

    def __init__(self, tasks_dir: Path):
        self.tasks_dir = tasks_dir
        self.tasks_dir.mkdir(parents=True, exist_ok=True)

    def _next_id(self) -> int:
        """生成下一个任务 ID"""
        ids = []
        for f in self.tasks_dir.glob("task_*.json"):
            try:
                tid = int(f.stem.split("_")[1])
                ids.append(tid)
            except (IndexError, ValueError):
                continue
        return max(ids, default=0) + 1

    def _task_path(self, tid: int) -> Path:
        return self.tasks_dir / f"task_{tid}.json"

    def _load(self, tid: int) -> dict:
        p = self._task_path(tid)
        if not p.exists():
            raise ValueError(f"Task {tid} not found")
        return json.loads(p.read_text())

    def _save(self, task: dict) -> None:
        p = self._task_path(task["id"])
        p.write_text(json.dumps(task, indent=2))

    def create(self, subject: str, description: str = "") -> dict:
        """创建新任务"""
        task = {
            "id": self._next_id(),
            "subject": subject,
            "description": description,
            "status": "pending",
            "owner": None,
            "blockedBy": [],
        }
        self._save(task)
        return task

    def get(self, tid: int) -> dict:
        """获取任务详情"""
        return self._load(tid)

    def update(self, tid: int, status: str = None,
               add_blocked_by: List[int] = None,
               remove_blocked_by: List[int] = None) -> dict:
        """更新任务状态"""
        task = self._load(tid)

        if status:
            task["status"] = status
            # 如果任务完成，解除对其他任务的阻塞
            if status == "completed":
                for f in self.tasks_dir.glob("task_*.json"):
                    t = json.loads(f.read_text())
                    if tid in t.get("blockedBy", []):
                        t["blockedBy"].remove(tid)
                        self._save(t)
            # 如果任务被删除，删除文件
            if status == "deleted":
                self._task_path(tid).unlink(missing_ok=True)
                return task

        if add_blocked_by:
            task["blockedBy"] = list(set(task.get("blockedBy", []) + add_blocked_by))
        if remove_blocked_by:
            task["blockedBy"] = [x for x in task.get("blockedBy", []) if x not in remove_blocked_by]

        self._save(task)
        return task

    def list_all(self) -> List[dict]:
        """列出所有任务"""
        tasks = []
        for f in sorted(self.tasks_dir.glob("task_*.json")):
            tasks.append(json.loads(f.read_text()))
        return tasks

    def claim(self, tid: int, owner: str) -> dict:
        """认领任务"""
        task = self._load(tid)
        task["owner"] = owner
        task["status"] = "in_progress"
        self._save(task)
        return task

    def render_list(self) -> str:
        """渲染任务列表为字符串"""
        tasks = self.list_all()
        if not tasks:
            return "No tasks."

        lines = []
        for t in tasks:
            marker = {
                "pending": "[ ]",
                "in_progress": "[>]",
                "completed": "[x]",
            }.get(t["status"], "[?]")
            owner = f" @{t['owner']}" if t.get("owner") else ""
            blocked = f" (blocked by: {t['blockedBy']})" if t.get("blockedBy") else ""
            lines.append(f"{marker} #{t['id']}: {t['subject']}{owner}{blocked}")
        return "\n".join(lines)


class TaskCreateTool(BaseTool):
    """创建任务工具"""

    def __init__(self, manager: TaskManager):
        self.manager = manager

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="task_create",
            description="Create a persistent task with subject and optional description.",
            input_schema={
                "type": "object",
                "properties": {
                    "subject": {"type": "string", "description": "Task subject (imperative form)"},
                    "description": {"type": "string", "description": "Detailed description"},
                },
                "required": ["subject"],
            },
        )

    def execute(self, subject: str, description: str = "", **kwargs) -> ToolResult:
        try:
            task = self.manager.create(subject, description)
            return ToolResult(content=json.dumps(task, indent=2))
        except Exception as e:
            return ToolResult(content="", success=False, error=str(e))


class TaskGetTool(BaseTool):
    """获取任务详情工具"""

    def __init__(self, manager: TaskManager):
        self.manager = manager

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="task_get",
            description="Get task details by ID.",
            input_schema={
                "type": "object",
                "properties": {
                    "task_id": {"type": "integer"},
                },
                "required": ["task_id"],
            },
        )

    def execute(self, task_id: int, **kwargs) -> ToolResult:
        try:
            task = self.manager.get(task_id)
            return ToolResult(content=json.dumps(task, indent=2))
        except Exception as e:
            return ToolResult(content="", success=False, error=str(e))


class TaskUpdateTool(BaseTool):
    """更新任务工具"""

    def __init__(self, manager: TaskManager):
        self.manager = manager

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="task_update",
            description="Update task status or dependencies. Can also delete a task.",
            input_schema={
                "type": "object",
                "properties": {
                    "task_id": {"type": "integer"},
                    "status": {"type": "string", "enum": ["pending", "in_progress", "completed", "deleted"]},
                    "add_blocked_by": {"type": "array", "items": {"type": "integer"}},
                    "remove_blocked_by": {"type": "array", "items": {"type": "integer"}},
                },
                "required": ["task_id"],
            },
        )

    def execute(self, task_id: int, status: str = None,
                add_blocked_by: List[int] = None,
                remove_blocked_by: List[int] = None,
                **kwargs) -> ToolResult:
        try:
            task = self.manager.update(task_id, status, add_blocked_by, remove_blocked_by)
            return ToolResult(content=json.dumps(task, indent=2))
        except Exception as e:
            return ToolResult(content="", success=False, error=str(e))


class TaskListTool(BaseTool):
    """列出所有任务工具"""

    def __init__(self, manager: TaskManager):
        self.manager = manager

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="task_list",
            description="List all tasks with their status.",
            input_schema={"type": "object", "properties": {}},
        )

    def execute(self, **kwargs) -> ToolResult:
        try:
            return ToolResult(content=self.manager.render_list())
        except Exception as e:
            return ToolResult(content="", success=False, error=str(e))
