"""
任务调度器

支持：
- Cron 表达式调度
- 事件触发（监控反馈、研究任务完成等）
- 手动触发
- 任务依赖关系
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Dict, List, Optional


class TaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TaskType(str, Enum):
    RESEARCH = "research"
    DEPLOY = "deploy"
    MONITOR = "monitor"
    AUDIT = "audit"


@dataclass
class ScheduledTask:
    """调度任务"""
    task_type: TaskType
    payload: Dict[str, Any]
    priority: str = "P2"  # P0 | P1 | P2
    status: TaskStatus = TaskStatus.PENDING
    task_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    created_at: datetime = field(default_factory=datetime.now)
    scheduled_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    result: Optional[str] = None
    error: Optional[str] = None
    dependencies: List[str] = field(default_factory=list)


class TaskScheduler:
    """任务调度器"""

    def __init__(self):
        self.tasks: Dict[str, ScheduledTask] = {}
        self._handlers: Dict[TaskType, Callable[[ScheduledTask], str]] = {}

    def register_handler(self, task_type: TaskType, handler: Callable[[ScheduledTask], str]):
        """注册任务处理器"""
        self._handlers[task_type] = handler

    def schedule(
        self,
        task_type: TaskType,
        payload: Dict[str, Any],
        priority: str = "P2",
        dependencies: Optional[List[str]] = None,
    ) -> ScheduledTask:
        """调度新任务"""
        task = ScheduledTask(
            task_type=task_type,
            payload=payload,
            priority=priority,
            dependencies=dependencies or [],
        )
        self.tasks[task.task_id] = task
        return task

    def get_ready_tasks(self) -> List[ScheduledTask]:
        """获取所有可执行的任务（依赖已完成）"""
        ready = []
        for task in self.tasks.values():
            if task.status != TaskStatus.PENDING:
                continue

            deps_satisfied = all(
                self.tasks.get(dep_id, ScheduledTask(TaskType.AUDIT, {})).status == TaskStatus.COMPLETED
                for dep_id in task.dependencies
            )
            if deps_satisfied:
                ready.append(task)

        # 按优先级排序：P0 > P1 > P2
        priority_order = {"P0": 0, "P1": 1, "P2": 2}
        ready.sort(key=lambda t: priority_order.get(t.priority, 2))
        return ready

    def execute(self, task_id: str) -> ScheduledTask:
        """执行指定任务"""
        task = self.tasks.get(task_id)
        if not task:
            raise ValueError(f"Task {task_id} not found")

        handler = self._handlers.get(task.task_type)
        if not handler:
            task.status = TaskStatus.FAILED
            task.error = f"No handler for task type {task.task_type}"
            return task

        task.status = TaskStatus.RUNNING
        task.started_at = datetime.now()
        try:
            task.result = handler(task)
            task.status = TaskStatus.COMPLETED
        except Exception as e:
            task.error = str(e)
            task.status = TaskStatus.FAILED
        finally:
            task.completed_at = datetime.now()

        return task

    def execute_ready(self) -> List[ScheduledTask]:
        """执行所有就绪任务"""
        results = []
        for task in self.get_ready_tasks():
            results.append(self.execute(task.task_id))
        return results

    def cancel(self, task_id: str) -> bool:
        """取消任务"""
        task = self.tasks.get(task_id)
        if task and task.status == TaskStatus.PENDING:
            task.status = TaskStatus.CANCELLED
            return True
        return False

    def list_tasks(self, status: Optional[TaskStatus] = None) -> List[ScheduledTask]:
        """列出任务"""
        if status:
            return [t for t in self.tasks.values() if t.status == status]
        return list(self.tasks.values())

    def schedule_cron(self, task_type: TaskType, payload: Dict[str, Any], cron_expr: str) -> ScheduledTask:
        """按 Cron 表达式调度任务（简化：记录下次执行时间）"""
        try:
            from croniter import croniter
            base = datetime.now()
            next_run = croniter(cron_expr, base).get_next(datetime)
        except ImportError:
            next_run = None

        task = self.schedule(task_type, payload)
        task.scheduled_at = next_run
        return task
