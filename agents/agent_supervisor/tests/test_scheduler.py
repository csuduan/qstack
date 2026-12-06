"""
Tests for agent_supervisor.scheduler
"""

from agents.agent_supervisor.scheduler import TaskScheduler, TaskStatus, TaskType


def test_schedule_and_execute():
    scheduler = TaskScheduler()
    results = []

    def handler(task):
        results.append(task.task_id)
        return "ok"

    scheduler.register_handler(TaskType.RESEARCH, handler)
    task = scheduler.schedule(TaskType.RESEARCH, {"description": "test"})

    executed = scheduler.execute_ready()
    assert len(executed) == 1
    assert executed[0].status == TaskStatus.COMPLETED
    assert results == [task.task_id]


def test_priority_order():
    scheduler = TaskScheduler()

    def handler(task):
        return task.priority

    scheduler.register_handler(TaskType.RESEARCH, handler)
    scheduler.schedule(TaskType.RESEARCH, {"d": "1"}, priority="P2")
    p0 = scheduler.schedule(TaskType.RESEARCH, {"d": "2"}, priority="P0")

    ready = scheduler.get_ready_tasks()
    assert ready[0].task_id == p0.task_id


def test_dependencies():
    scheduler = TaskScheduler()

    def handler(task):
        return "ok"

    scheduler.register_handler(TaskType.RESEARCH, handler)
    t1 = scheduler.schedule(TaskType.RESEARCH, {"d": "1"})
    t2 = scheduler.schedule(TaskType.RESEARCH, {"d": "2"}, dependencies=[t1.task_id])

    ready = scheduler.get_ready_tasks()
    assert len(ready) == 1
    assert ready[0].task_id == t1.task_id

    scheduler.execute(t1.task_id)
    ready = scheduler.get_ready_tasks()
    assert len(ready) == 1
    assert ready[0].task_id == t2.task_id


def test_cancel():
    scheduler = TaskScheduler()
    task = scheduler.schedule(TaskType.RESEARCH, {"d": "1"})
    assert scheduler.cancel(task.task_id) is True
    assert task.status == TaskStatus.CANCELLED
