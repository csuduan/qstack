#!/usr/bin/env python3
# ruff: noqa: E402
"""
Harness Agent 主入口 — 完整版（含回测引擎集成）

Run:  uv run python -m harness_agent.main
      uv run harness
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# 从项目根目录加载 .env
env_path = Path(__file__).parent.parent.parent / ".env"
if env_path.exists():
    load_dotenv(dotenv_path=env_path, override=True)
else:
    load_dotenv(override=True)

if os.getenv("ANTHROPIC_BASE_URL"):
    os.environ.pop("ANTHROPIC_AUTH_TOKEN", None)

from anthropic import Anthropic

from harness_agent.core import (
    AGENT_NAME,
    AGENT_ROLE,
    MODEL,
    TASKS_DIR,
    TEAM_DIR,
    TRANSCRIPT_DIR,
    WORKDIR,
    BackgroundManager,
    ContextManager,
    HarnessAgent,
    MessageBus,
    SkillLoader,
    SubagentRunner,
    TeamManager,
    ToolRegistry,
)
from harness_agent.core.backtest_client import BacktestEngineClient
from harness_agent.core.config import MEMORY_DIR
from harness_agent.core.memory_manager import MemoryManager
from harness_agent.core.qtrader_client import get_qtrader_client
from harness_agent.tools import (
    BackgroundCheckTool,
    BackgroundRunTool,
    BacktestResultTool,
    BacktestSubmitTool,
    BashTool,
    BroadcastTool,
    DataQueryTool,
    EditFileTool,
    ListTeamTool,
    MemoryReadTool,
    MemorySearchTool,
    MemoryWriteTool,
    OptimizeSubmitTool,
    PlanApprovalTool,
    QTraderAccountsTool,
    QTraderAlarmsTool,
    QTraderHealthTool,
    QTraderListStrategiesTool,
    QTraderOrdersTool,
    QTraderPauseTradingTool,
    QTraderPositionsTool,
    QTraderStartStrategyTool,
    QTraderStopStrategyTool,
    QTraderStrategyStatusTool,
    QTraderTradesTool,
    QTraderUpdateParamsTool,
    ReadFileTool,
    ReadInboxTool,
    RiskCalcTool,
    SendMessageTool,
    ShutdownRequestTool,
    SkillLoadTool,
    StrategyParamsTool,
    SubagentTool,
    TaskCreateTool,
    TaskGetTool,
    TaskListTool,
    TaskUpdateTool,
    TodoTool,
    WriteFileTool,
)
from harness_agent.tools.task_tools import TaskManager
from harness_agent.tools.todo_tool import TodoManager

# 回测引擎配置
BACKTEST_ENDPOINT = os.getenv("BACKTEST_ENDPOINT", "http://localhost:8080")


def build_agent() -> HarnessAgent:
    """构建并配置完整的 Harness Agent 实例"""

    # ── 基础服务 ──────────────────────────────────
    client = Anthropic(base_url=os.getenv("ANTHROPIC_BASE_URL"))
    registry = ToolRegistry()

    # ── 管理器 ────────────────────────────────────
    todo_manager = TodoManager()
    task_manager = TaskManager(TASKS_DIR)
    bg_manager = BackgroundManager(WORKDIR)
    skill_loader = SkillLoader(WORKDIR / "skills")
    bus = MessageBus(TEAM_DIR / "inbox")
    team = TeamManager(TEAM_DIR, bus)

    # ── 记忆系统 ───────────────────────────────────
    memory_manager = MemoryManager(MEMORY_DIR)

    # ── 回测引擎客户端 ─────────────────────────────
    bt_client = BacktestEngineClient(
        base_url=BACKTEST_ENDPOINT,
        bg_manager=bg_manager,
    )

    # ── qtrader 客户端 ─────────────────────────────
    qtrader_client = get_qtrader_client()

    # ── 子代理运行器 ───────────────────────────────
    subagent_tool_handlers = {
        "bash": lambda command: BashTool(WORKDIR).execute(command=command),
        "read_file": lambda path: ReadFileTool(WORKDIR).execute(path=path),
        "write_file": lambda path, content: WriteFileTool(WORKDIR).execute(path=path, content=content),
        "edit_file": lambda path, old_text, new_text: EditFileTool(WORKDIR).execute(
            path=path, old_text=old_text, new_text=new_text
        ),
    }
    subagent_runner = SubagentRunner(client, MODEL, subagent_tool_handlers)

    # ── 注册基础工具 ───────────────────────────────
    registry.register(BashTool(WORKDIR))
    registry.register(ReadFileTool(WORKDIR))
    registry.register(WriteFileTool(WORKDIR))
    registry.register(EditFileTool(WORKDIR))

    # ── 注册 Todo / 任务 ───────────────────────────
    registry.register(TodoTool(todo_manager))
    registry.register(TaskCreateTool(task_manager))
    registry.register(TaskGetTool(task_manager))
    registry.register(TaskUpdateTool(task_manager))
    registry.register(TaskListTool(task_manager))

    # ── 注册 Skill ─────────────────────────────────
    registry.register(SkillLoadTool(skill_loader))

    # ── 注册后台任务 ───────────────────────────────
    registry.register(BackgroundRunTool(bg_manager))
    registry.register(BackgroundCheckTool(bg_manager))

    # ── 注册子代理 ─────────────────────────────────
    registry.register(SubagentTool(subagent_runner))

    # ── 注册消息/团队 ──────────────────────────────
    registry.register(SendMessageTool(bus, sender=AGENT_NAME))
    registry.register(ReadInboxTool(bus, name=AGENT_NAME))
    registry.register(BroadcastTool(bus, team, sender=AGENT_NAME))
    registry.register(ListTeamTool(team))
    registry.register(ShutdownRequestTool(team))
    registry.register(PlanApprovalTool(team))

    # ── 注册记忆工具 ───────────────────────────────
    registry.register(MemoryReadTool(memory_manager))
    registry.register(MemoryWriteTool(memory_manager))
    registry.register(MemorySearchTool(memory_manager))

    # ── 注册量化专用工具 ───────────────────────────
    registry.register(BacktestSubmitTool(bt_client))
    registry.register(BacktestResultTool(bt_client))
    registry.register(OptimizeSubmitTool(bt_client))
    registry.register(RiskCalcTool())
    registry.register(StrategyParamsTool(WORKDIR / "strategies"))
    registry.register(DataQueryTool())

    # ── 注册 qtrader 工具（部署 + 监控合并）──────────
    registry.register(QTraderHealthTool(qtrader_client))
    registry.register(QTraderAccountsTool(qtrader_client))
    registry.register(QTraderPositionsTool(qtrader_client))
    registry.register(QTraderOrdersTool(qtrader_client))
    registry.register(QTraderTradesTool(qtrader_client))
    registry.register(QTraderAlarmsTool(qtrader_client))
    registry.register(QTraderListStrategiesTool(qtrader_client))
    registry.register(QTraderStrategyStatusTool(qtrader_client))
    registry.register(QTraderStartStrategyTool(qtrader_client))
    registry.register(QTraderStopStrategyTool(qtrader_client))
    registry.register(QTraderUpdateParamsTool(qtrader_client))
    registry.register(QTraderPauseTradingTool(qtrader_client))

    # ── 上下文管理器 ───────────────────────────────
    context_manager = ContextManager(client=client, model=MODEL)

    # ── 构建系统提示词（含 skill 列表）─────────────
    bt_status = (
        "connected"
        if bt_client.health_check()
        else "offline (start with: uv run --directory ../backtest_engine python -m backtest_engine.api.service)"
    )
    qtrader_status = (
        "connected" if qtrader_client.health_check() else "offline (check QTRADER_BASE_URL and credentials)"
    )
    system_prompt = f"""You are {AGENT_NAME}, a {AGENT_ROLE} at {WORKDIR}.

Backtest engine: {bt_status}
qtrader: {qtrader_status}
Available skills: {skill_loader.descriptions() or "(none loaded)"}

Guidelines:
1. Use tools to act, don't just explain
2. Prefer task_create/task_update for multi-step work
3. Use TodoWrite for short checklists within a session
4. Use subagent for isolated exploration or complex tasks
5. Use background_run for long commands (data download, backtests)
6. Use load_skill when you need domain-specific guidance
7. After backtest_submit, use backtest_result with wait=true to get results
8. Use optimize_submit for parameter grid search
9. When editing files, ensure old_text matches exactly
10. If context gets long, use compress to summarize
11. Always validate your work with read_file after write/edit
12. Use memory_write to record important facts, user preferences, and strategy learnings
13. Use memory_search to recall relevant context from past sessions
14. Use memory_read type=index to see the MEMORY.md overview
15. Mark anomalies as resolved with memory_write when they are fixed
16. Use qtrader_* tools to monitor accounts, positions, orders, trades and control strategies
17. qtrader strategy deployment requires the strategy to be pre-defined in account YAML; use qtrader_update_params for in-memory hot updates
18. For persistent parameter changes in qtrader, edit the CSV params file directly and call qtrader_init_strategy (if available) or restart the strategy
"""

    # ── 构建 Agent ─────────────────────────────────
    agent = HarnessAgent(
        client=client,
        tool_registry=registry,
        context_manager=context_manager,
        todo_manager=todo_manager,
        task_manager=task_manager,
        background_manager=bg_manager,
        bus=bus,
        team=team,
        skill_loader=skill_loader,
        memory_manager=memory_manager,
        system_prompt=system_prompt,
    )

    return agent


def repl():
    """交互式 REPL"""
    print(f"═══ {AGENT_NAME} ({AGENT_ROLE}) ═══")
    print(f"Working directory: {WORKDIR}")
    print(f"Model: {MODEL}")
    print(f"Backtest endpoint: {BACKTEST_ENDPOINT}")
    qtrader_status = (
        "connected" if get_qtrader_client().health_check() else "offline (check QTRADER_BASE_URL and credentials)"
    )
    print(f"qtrader: {qtrader_status}")
    print("Commands: /compact /tasks /skills /bg /team /inbox /memory /summary /clear /q\n")

    agent = build_agent()

    while True:
        try:
            query = input("\033[36mharness >> \033[0m")
        except (EOFError, KeyboardInterrupt):
            print("\nBye.")
            break

        cmd = query.strip()

        if cmd.lower() in ("q", "exit", "quit"):
            print(agent.summarize_session())
            print("Bye.")
            break

        if cmd == "":
            continue

        # REPL 快捷命令
        if cmd == "/compact":
            print("[Manual compact triggered]")
            agent.messages = agent.context.auto_compact(agent.messages, TRANSCRIPT_DIR)
            continue

        if cmd == "/tasks":
            print(agent.tasks.render_list())
            continue

        if cmd == "/skills":
            for name in agent.skill_loader.list_skills():
                skill = agent.skill_loader.get(name)
                print(f"  {name}: {skill.description}")
            continue

        if cmd == "/bg":
            print(agent.background.render_list())
            continue

        if cmd == "/team":
            print(agent.team.render_team())
            continue

        if cmd == "/inbox":
            msgs = agent.bus.read_inbox(AGENT_NAME)
            if msgs:
                for m in msgs:
                    print(f"[{m.msg_type}] from {m.sender}: {m.content}")
            else:
                print("Inbox is empty.")
            continue

        if cmd == "/summary":
            print(agent.get_conversation_summary())
            continue

        if cmd == "/memory":
            if agent.memory:
                print(agent.memory.get_index_summary())
            else:
                print("[No memory manager configured]")
            continue

        if cmd == "/clear":
            agent.messages = []
            print("[Conversation cleared]")
            continue

        # 处理用户输入
        try:
            response = agent.run(cmd)
            print(response)
        except Exception as e:
            print(f"Error: {e}")

        print()


if __name__ == "__main__":
    repl()
