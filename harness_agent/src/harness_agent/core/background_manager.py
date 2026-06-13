"""
后台任务管理器
基于 learn-claude-code s08_background_tasks 设计

将耗时命令放到后台线程执行，通过消息队列通知主循环
"""

import uuid
import subprocess
import threading
from queue import Queue
from pathlib import Path
from dataclasses import dataclass, field
from typing import Dict, Optional, Callable
from datetime import datetime


@dataclass
class BackgroundTask:
    """后台任务对象"""
    task_id: str
    command: str
    status: str = "running"  # running | completed | error | cancelled
    result: str = ""
    created_at: str = ""
    completed_at: Optional[str] = None
    stdout: str = ""
    stderr: str = ""
    returncode: Optional[int] = None

    def __post_init__(self):
        if not self.created_at:
            self.created_at = datetime.now().isoformat()


class BackgroundManager:
    """
    后台任务管理器
    管理后台线程执行的长耗时任务
    """

    def __init__(self, workdir: Path, max_tasks: int = 10):
        self.workdir = workdir
        self.max_tasks = max_tasks
        self.tasks: Dict[str, BackgroundTask] = {}
        self.notifications: Queue = Queue()
        self._lock = threading.Lock()

    def submit(
        self,
        command: str,
        timeout: int = 300,
        callback: Optional[Callable[[BackgroundTask], None]] = None,
    ) -> str:
        """
        提交后台任务

        Args:
            command: shell 命令
            timeout: 超时秒数
            callback: 完成后的回调函数

        Returns:
            task_id
        """
        with self._lock:
            if len(self.tasks) >= self.max_tasks:
                # 清理已完成的任务
                self.tasks = {
                    k: v for k, v in self.tasks.items()
                    if v.status == "running"
                }
            if len(self.tasks) >= self.max_tasks:
                raise RuntimeError(f"Max {self.max_tasks} concurrent background tasks")

            task_id = str(uuid.uuid4())[:8]
            task = BackgroundTask(task_id=task_id, command=command)
            self.tasks[task_id] = task

        # 启动后台线程
        thread = threading.Thread(
            target=self._execute,
            args=(task_id, command, timeout, callback),
            daemon=True,
        )
        thread.start()

        return task_id

    def _execute(
        self,
        task_id: str,
        command: str,
        timeout: int,
        callback: Optional[Callable],
    ) -> None:
        """在后台线程中执行命令"""
        task = self.tasks[task_id]

        try:
            result = subprocess.run(
                command,
                shell=True,
                cwd=self.workdir,
                capture_output=True,
                text=True,
                timeout=timeout,
            )

            stdout = result.stdout[:25000] if result.stdout else ""
            stderr = result.stderr[:25000] if result.stderr else ""
            output = f"{stdout}\n{stderr}".strip()

            if result.returncode == 0:
                task.status = "completed"
            else:
                task.status = "error"

            task.stdout = stdout
            task.stderr = stderr
            task.returncode = result.returncode
            task.result = output or "(no output)"

        except subprocess.TimeoutExpired:
            task.status = "error"
            task.result = f"Timeout after {timeout}s"
        except Exception as e:
            task.status = "error"
            task.result = str(e)

        task.completed_at = datetime.now().isoformat()

        # 通知主循环
        self.notifications.put(task)

        # 执行回调
        if callback:
            try:
                callback(task)
            except Exception:
                pass

    def get(self, task_id: str) -> Optional[BackgroundTask]:
        """获取任务状态"""
        return self.tasks.get(task_id)

    def list_all(self) -> list[BackgroundTask]:
        """列出所有任务"""
        return list(self.tasks.values())

    def drain_notifications(self) -> list[BackgroundTask]:
        """
         drain 所有已完成任务的通知
        在主循环的每次迭代中调用
        """
        notifications = []
        while not self.notifications.empty():
            try:
                notifications.append(self.notifications.get_nowait())
            except:
                break
        return notifications

    def render_list(self) -> str:
        """渲染任务列表"""
        if not self.tasks:
            return "No background tasks."

        lines = []
        for task in self.tasks.values():
            marker = {
                "running": "[>]",
                "completed": "[x]",
                "error": "[!]",
                "cancelled": "[-]",
            }.get(task.status, "[?]")
            preview = task.command[:50]
            lines.append(f"{marker} {task.task_id}: {preview}")
        return "\n".join(lines)

    def cancel(self, task_id: str) -> bool:
        """
        取消任务（仅标记，不强制终止线程）
        实际终止需要借助进程管理（如 psutil）
        """
        task = self.tasks.get(task_id)
        if task and task.status == "running":
            task.status = "cancelled"
            return True
        return False
