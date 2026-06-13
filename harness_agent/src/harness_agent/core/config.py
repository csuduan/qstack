"""
Harness Agent 配置模块
基于 learn-claude-code 的 agent 架构
"""

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(override=True)

# 如果设置了自定义 base_url，清除可能冲突的 token
if os.getenv("ANTHROPIC_BASE_URL"):
    os.environ.pop("ANTHROPIC_AUTH_TOKEN", None)

# ── 工作目录 ─────────────────────────────────────────────
WORKDIR = Path("/opt/dev/qstack")
AGENT_DIR = WORKDIR / "harness_agent"

# ── LLM 配置 ──────────────────────────────────────────────
MODEL = os.environ.get("MODEL_ID", "claude-sonnet-4-6")
FALLBACK_MODEL = os.getenv("FALLBACK_MODEL_ID", "claude-haiku-4-5-20251001")
DEFAULT_MAX_TOKENS = 8000
ESCALATED_MAX_TOKENS = 16000

# ── 上下文管理 ────────────────────────────────────────────
TOKEN_THRESHOLD = 100000          # 触发自动压缩的 token 阈值
CONTEXT_LIMIT = 50000             # 上下文上限
KEEP_RECENT_TOOL_RESULTS = 3      # 保留最近工具结果数量
PERSIST_THRESHOLD = 30000         # 持久化阈值

# ── 错误恢复 ──────────────────────────────────────────────
MAX_RETRIES = 3
MAX_CONSECUTIVE_529 = 2
MAX_RECOVERY_RETRIES = 2
BASE_DELAY_MS = 500

# ── 团队/任务 ─────────────────────────────────────────────
TEAM_DIR = WORKDIR / ".team"
INBOX_DIR = TEAM_DIR / "inbox"
TASKS_DIR = WORKDIR / ".tasks"
SKILLS_DIR = AGENT_DIR / "skills"
TRANSCRIPT_DIR = AGENT_DIR / ".transcripts"

# ── 记忆系统 ──────────────────────────────────────────────
MEMORY_DIR = WORKDIR / "memory"
MEMORY_MAX_INDEX_LINES = 200
MEMORY_PROGRESS_HALF_LIFE_DAYS = 7

# ── 轮询配置 ──────────────────────────────────────────────
POLL_INTERVAL = 5                 # 队友状态轮询间隔（秒）
IDLE_TIMEOUT = 60                 # 空闲超时（秒）

# ── Agent 角色定义 ────────────────────────────────────────
AGENT_NAME = "qstack"
AGENT_ROLE = "quant_stack_agent"
