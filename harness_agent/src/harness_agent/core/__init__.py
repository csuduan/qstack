"""
Harness Agent 核心模块
"""

from .agent_loop import HarnessAgent
from .background_manager import BackgroundManager
from .config import AGENT_NAME, AGENT_ROLE, MODEL, TASKS_DIR, TEAM_DIR, TRANSCRIPT_DIR, WORKDIR
from .context_manager import ContextManager
from .data_service import DataProviderError, DataService, RicequantProvider, TqSdkProvider
from .exceptions import (
    AgentError,
    PermanentError,
    RetryableError,
    ToolError,
    ToolNotFoundError,
)
from .memory_manager import MemoryEntry, MemoryManager
from .message_bus import Message, MessageBus
from .qtrader_client import QTraderClient, QTraderError
from .skill_loader import Skill, SkillLoader
from .subagent import SubagentRunner
from .team_manager import TeamManager, Teammate
from .tool_base import BaseTool, ToolDefinition, ToolRegistry, ToolResult

__all__ = [
    "HarnessAgent",
    "ToolRegistry",
    "BaseTool",
    "ToolDefinition",
    "ToolResult",
    "ContextManager",
    "SkillLoader",
    "Skill",
    "BackgroundManager",
    "SubagentRunner",
    "MessageBus",
    "Message",
    "TeamManager",
    "Teammate",
    "WORKDIR",
    "MODEL",
    "AGENT_NAME",
    "AGENT_ROLE",
    "TASKS_DIR",
    "TRANSCRIPT_DIR",
    "TEAM_DIR",
    "AgentError",
    "ToolError",
    "ToolNotFoundError",
    "RetryableError",
    "PermanentError",
    "MemoryManager",
    "MemoryEntry",
    "DataService",
    "TqSdkProvider",
    "RicequantProvider",
    "DataProviderError",
    "QTraderClient",
    "QTraderError",
]
