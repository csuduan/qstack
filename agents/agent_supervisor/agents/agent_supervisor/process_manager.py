"""
Supervisor 进程管理器。

负责启动、停止、重启其他 Agent 进程，并监控其健康状态。
当前阶段为单机进程直部署，不依赖 systemd/Docker/Kubernetes。
"""

from __future__ import annotations

import logging
import os
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

# 常驻进程：崩溃后自动重启
RESIDENT_AGENTS = {"monitor"}

# 按需进程：不自动重启
ON_DEMAND_AGENTS = {"research", "deploy", "backtest_engine"}

# Agent 到 Python 模块的映射
AGENT_MODULE_MAP = {
    "monitor": "agents.agent_monitor.workflow",
    "deploy": "agents.agent_deploy.workflow",
    "research": "agents.agent_research.workflow",
    "backtest_engine": "backtest_engine.api.service",
}


@dataclass
class ManagedProcess:
    """被管理的进程状态。"""

    name: str
    cmd: list[str]
    cwd: Path
    env: dict[str, str] = field(default_factory=dict)
    process: subprocess.Popen | None = None
    pid: int | None = None
    start_time: datetime | None = None
    restart_count: int = 0
    last_exit_code: int | None = None
    expected: bool = False  # True 表示由 supervisor 主动停止


class ProcessManager:
    """
    轻量级进程管理器。

    特性：
    - 启动/停止/重启 Agent 进程
    - 健康检查
    - 常驻进程崩溃后自动重启
    - 跨平台支持（macOS/Linux 使用 process group，Windows 使用 creationflags）
    """

    def __init__(self, project_root: Path | None = None):
        self.project_root = project_root or Path("/opt/dev/qstack")
        self.processes: dict[str, ManagedProcess] = {}
        self._running = False
        self._poll_interval = 5
        self._watch_thread: threading.Thread | None = None

    def _agent_dir(self, name: str) -> Path:
        """获取 Agent 的工作目录。"""
        if name == "backtest_engine":
            return self.project_root / "backtest_engine"
        return self.project_root / "agents" / f"agent_{name}"

    def _build_cmd(self, name: str, daemon: bool = False) -> list[str]:
        """构造启动命令。"""
        module = AGENT_MODULE_MAP.get(name)
        if not module:
            raise ValueError(f"Unknown agent: {name}")

        cmd = ["uv", "run", "python", "-m", module, "service_main"]
        if daemon and name in RESIDENT_AGENTS:
            cmd.append("--daemon")
        return cmd

    def start(self, name: str, daemon: bool = False) -> ManagedProcess:
        """启动一个 Agent 进程。"""
        if name in self.processes and self.processes[name].process is not None:
            logger.info("[%s] already running (pid=%s)", name, self.processes[name].pid)
            return self.processes[name]

        cmd = self._build_cmd(name, daemon)
        cwd = self._agent_dir(name)
        proc = ManagedProcess(name=name, cmd=cmd, cwd=cwd)
        self._launch(proc)
        self.processes[name] = proc
        return proc

    def _launch(self, proc: ManagedProcess) -> None:
        """执行实际启动。"""
        env = {**os.environ, **proc.env}
        kwargs: dict = {
            "cwd": proc.cwd,
            "env": env,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.STDOUT,
        }

        if sys.platform != "win32":
            kwargs["preexec_fn"] = os.setsid
        else:
            kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP

        proc.process = subprocess.Popen(proc.cmd, **kwargs)
        proc.pid = proc.process.pid
        proc.start_time = datetime.now()
        proc.expected = False
        logger.info("[%s] started pid=%s cmd=%s", proc.name, proc.pid, " ".join(proc.cmd))

    def stop(self, name: str, timeout: int = 10) -> bool:
        """优雅停止一个进程。"""
        proc = self.processes.get(name)
        if not proc or not proc.process:
            return False

        proc.expected = True
        process = proc.process

        try:
            if sys.platform != "win32":
                os.killpg(os.getpgid(process.pid), signal.SIGTERM)
            else:
                process.send_signal(signal.CTRL_BREAK_EVENT)

            try:
                process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                logger.warning("[%s] SIGTERM timeout, killing", name)
                if sys.platform != "win32":
                    os.killpg(os.getpgid(process.pid), signal.SIGKILL)
                else:
                    process.kill()
                process.wait()
        except ProcessLookupError:
            pass
        except Exception:  # noqa: BLE001
            logger.exception("[%s] error stopping process", name)
            return False

        proc.last_exit_code = process.returncode
        proc.process = None
        proc.pid = None
        logger.info("[%s] stopped with exit code %s", name, proc.last_exit_code)
        return True

    def restart(self, name: str) -> ManagedProcess:
        """重启一个进程。"""
        self.stop(name)
        proc = self.processes[name]
        proc.restart_count += 1
        self._launch(proc)
        return proc

    def health_check(self) -> dict[str, str]:
        """检查所有管理进程的状态。"""
        result = {}
        for name, proc in self.processes.items():
            if proc.process is None:
                result[name] = "stopped"
                continue
            ret = proc.process.poll()
            if ret is None:
                result[name] = "running"
            else:
                result[name] = f"exited:{ret}"
                proc.last_exit_code = ret
                proc.process = None
        return result

    def start_watch_loop(self) -> None:
        """启动后台监控线程，自动重启崩溃的常驻进程。"""
        if self._running:
            return
        self._running = True
        self._watch_thread = threading.Thread(target=self._watch, daemon=True)
        self._watch_thread.start()
        logger.info("ProcessManager watch loop started")

    def stop_watch_loop(self) -> None:
        """停止后台监控线程。"""
        self._running = False
        if self._watch_thread and self._watch_thread.is_alive():
            self._watch_thread.join(timeout=2.0)

    def _watch(self) -> None:
        """监控循环。"""
        while self._running:
            health = self.health_check()
            for name, status in health.items():
                if name in RESIDENT_AGENTS and status.startswith("exited") and not self.processes[name].expected:
                    logger.warning(
                        "[%s] crashed (%s), auto-restarting (count=%s)",
                        name,
                        status,
                        self.processes[name].restart_count + 1,
                    )
                    self.restart(name)
            time.sleep(self._poll_interval)

    def stop_all(self, timeout: int = 10) -> None:
        """停止所有管理的进程。"""
        self.stop_watch_loop()
        for name in list(self.processes.keys()):
            self.stop(name, timeout=timeout)
