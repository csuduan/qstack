"""
进程管理器测试。
"""

import time

from agents.agent_supervisor.process_manager import ManagedProcess, ProcessManager


def test_start_and_stop_dummy_process():
    pm = ProcessManager()
    proc = ManagedProcess(
        name="dummy",
        cmd=["python", "-c", "import time; time.sleep(60)"],
        cwd=pm.project_root,
    )
    pm.processes["dummy"] = proc
    pm._launch(proc)

    assert proc.pid is not None
    assert proc.process is not None

    health = pm.health_check()
    assert health["dummy"] == "running"

    pm.stop("dummy", timeout=2)
    assert proc.process is None


def test_health_check_detects_exit():
    pm = ProcessManager()
    proc = ManagedProcess(
        name="exit42",
        cmd=["python", "-c", "import sys; sys.exit(42)"],
        cwd=pm.project_root,
    )
    pm.processes["exit42"] = proc
    pm._launch(proc)

    # 等待进程退出
    for _ in range(20):
        if proc.process.poll() is not None:
            break
        time.sleep(0.1)

    health = pm.health_check()
    assert health["exit42"] == "exited:42"
    assert proc.last_exit_code == 42


def test_restart_increments_count():
    pm = ProcessManager()
    proc = ManagedProcess(
        name="restartable",
        cmd=["python", "-c", "import time; time.sleep(60)"],
        cwd=pm.project_root,
    )
    pm.processes["restartable"] = proc
    pm._launch(proc)
    original_pid = proc.pid

    pm.restart("restartable")

    assert proc.pid != original_pid
    assert proc.restart_count == 1
    pm.stop("restartable", timeout=2)


def test_auto_restart_for_resident_agent():
    pm = ProcessManager()
    # 启动一个立即退出的常驻进程（模拟崩溃）
    proc = ManagedProcess(
        name="monitor",
        cmd=["python", "-c", "import sys; sys.exit(1)"],
        cwd=pm.project_root,
    )
    pm.processes["monitor"] = proc
    pm._launch(proc)

    # 等待退出
    for _ in range(20):
        if proc.process.poll() is not None:
            break
        time.sleep(0.1)

    pm.start_watch_loop()

    # 等待监控线程检测到崩溃并重启
    for _ in range(30):
        if proc.restart_count >= 1:
            break
        time.sleep(0.2)

    pm.stop_watch_loop()

    assert proc.restart_count >= 1
    pm.stop("monitor", timeout=2)
