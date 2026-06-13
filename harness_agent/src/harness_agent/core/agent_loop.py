"""
Harness Agent 核心循环
基于 learn-claude-code 的综合设计

核心模式：
    while stop_reason == "tool_use":
        response = LLM(messages, tools)
        execute tools
        append results
        loop

集成：
- 工具调度 (s02)
- Todo 管理 (s03)
- 上下文压缩 (s06)
- 任务系统 (s07)
- 错误恢复 (s11)
"""

import json
import time
from typing import List, Dict, Any, Optional
from pathlib import Path

from anthropic import Anthropic

from .config import (
    WORKDIR, MODEL, FALLBACK_MODEL, DEFAULT_MAX_TOKENS, ESCALATED_MAX_TOKENS,
    TOKEN_THRESHOLD, MAX_RETRIES, MAX_CONSECUTIVE_529, MAX_RECOVERY_RETRIES,
    BASE_DELAY_MS, TRANSCRIPT_DIR, AGENT_NAME, AGENT_ROLE,
)
from .tool_base import ToolRegistry, ToolResult
from .context_manager import ContextManager
from .exceptions import RetryableError, PermanentError


class HarnessAgent:
    """
    Harness Agent 主类

    整合所有子系统，提供统一的 agent 运行环境
    """

    def __init__(
        self,
        client: Anthropic,
        tool_registry: ToolRegistry,
        context_manager: ContextManager,
        todo_manager=None,
        task_manager=None,
        background_manager=None,
        bus=None,
        team=None,
        skill_loader=None,
        memory_manager=None,
        system_prompt: str = None,
    ):
        self.client = client
        self.tools = tool_registry
        self.context = context_manager
        self.todo = todo_manager
        self.tasks = task_manager
        self.background = background_manager
        self.bus = bus
        self.team = team
        self.skill_loader = skill_loader
        self.memory = memory_manager

        # 构建系统提示词
        self.system_prompt = system_prompt or self._build_system_prompt()

        # 运行状态
        self.messages: List[Dict[str, Any]] = []
        self.consecutive_529 = 0
        self.todo_nag_counter = 0
        self.session_start = time.time()

    def _build_system_prompt(self) -> str:
        """构建系统提示词"""
        tool_list = self.tools.list_tools()
        return f"""You are {AGENT_NAME}, a {AGENT_ROLE} at {WORKDIR}.

Your job is to help with quantitative trading development and operations.
You have access to the following tools:
{chr(10).join(f"  - {name}" for name in tool_list)}

Guidelines:
1. Use tools to act, don't just explain
2. Prefer task_create/task_update for multi-step work
3. Use TodoWrite for short checklists within a session
4. When editing files, ensure old_text matches exactly
5. If context gets long, use compress to summarize
6. Always validate your work with read_file after write/edit
"""

    def run(self, user_input: str) -> str:
        """
        处理用户输入，运行 agent 循环

        Args:
            user_input: 用户输入文本

        Returns:
            最终响应文本
        """
        self.messages.append({"role": "user", "content": user_input})

        try:
            self._agent_loop()
        except RetryableError as e:
            return f"[Temporary error, please retry: {e}]"
        except PermanentError as e:
            return f"[Permanent error: {e}]"
        except Exception as e:
            return f"[Unexpected error: {e}]"

        # 提取并返回最终文本响应
        return self._extract_final_text()

    def _agent_loop(self) -> None:
        """
        核心 Agent 循环
        """
        while True:
            # ── 0. 记忆上下文注入 ────────────────────────
            if self.memory:
                self._inject_memory_if_needed()

            # ── 1. 上下文压缩 ────────────────────────────
            self.context.microcompact(self.messages)

            if self.context.estimate_tokens(self.messages) > TOKEN_THRESHOLD:
                print("[auto-compact triggered]")
                self.messages = self.context.auto_compact(
                    self.messages, TRANSCRIPT_DIR
                )

            # ── 2. LLM 调用 ──────────────────────────────
            response = self._call_llm()

            # 将 assistant 响应添加到消息历史
            self.messages.append({"role": "assistant", "content": response.content})

            # ── 3. 检查是否结束 ──────────────────────────
            if response.stop_reason != "tool_use":
                return

            # ── 4. 执行工具 ──────────────────────────────
            results = self._execute_tools(response.content)

            # ── 4b. 自动记忆捕获 ─────────────────────────
            if self.memory:
                self._auto_capture_memories(response.content)

            # ── 5. 后台任务通知 ──────────────────────────
            if self.background:
                notifs = self.background.drain_notifications()
                if notifs:
                    txt = "\n".join(
                        f"[bg:{n.task_id}] {n.status}: {n.result[:200]}"
                        for n in notifs
                    )
                    results.append({
                        "type": "text",
                        "text": f"<background-results>\n{txt}\n</background-results>"
                    })

            # ── 6. 收件箱消息 ─────────────────────────────
            if self.bus:
                msgs = self.bus.read_inbox(AGENT_NAME)
                if msgs:
                    lines = [f"[{m.msg_type}] from {m.sender}: {m.content}" for m in msgs]
                    results.append({
                        "type": "text",
                        "text": f"<inbox>\n{chr(10).join(lines)}\n</inbox>"
                    })

            # ── 7. Todo 提醒 ─────────────────────────────
            if self.todo and self.todo.has_open_items():
                used_todo = any(
                    block.type == "tool_use" and block.name == "TodoWrite"
                    for block in response.content
                )
                self.todo_nag_counter = 0 if used_todo else self.todo_nag_counter + 1
                if self.todo_nag_counter >= 3:
                    results.append({
                        "type": "text",
                        "text": "<reminder>You have open todo items. Please update them when ready.</reminder>"
                    })
                    self.todo_nag_counter = 0

            # ── 6. 将结果反馈给模型 ──────────────────────
            self.messages.append({"role": "user", "content": results})

    def _call_llm(self):
        """
        调用 LLM，带重试和错误恢复
        """
        last_error = None

        for attempt in range(MAX_RETRIES):
            try:
                response = self.client.messages.create(
                    model=MODEL,
                    system=self.system_prompt,
                    messages=self.messages,
                    tools=self.tools.get_definitions(),
                    max_tokens=DEFAULT_MAX_TOKENS,
                )
                self.consecutive_529 = 0
                return response

            except Exception as e:
                last_error = e
                error_str = str(e).lower()

                # 529 错误处理（服务过载）
                if "529" in error_str:
                    self.consecutive_529 += 1
                    if self.consecutive_529 >= MAX_CONSECUTIVE_529:
                        # 切换到降级模式
                        return self._fallback_call()
                    delay = BASE_DELAY_MS * (2 ** attempt) / 1000
                    time.sleep(delay)
                    continue

                # 其他可重试错误
                if any(x in error_str for x in ["timeout", "connection", "temporarily"]):
                    delay = BASE_DELAY_MS * (2 ** attempt) / 1000
                    time.sleep(delay)
                    continue

                # 不可恢复的错误
                raise PermanentError(f"LLM call failed: {e}")

        # 重试用尽
        if self.consecutive_529 >= MAX_CONSECUTIVE_529:
            return self._fallback_call()

        raise PermanentError(f"LLM call failed after {MAX_RETRIES} retries: {last_error}")

    def _fallback_call(self):
        """
        降级调用：使用备用模型或增加 max_tokens
        """
        if FALLBACK_MODEL and FALLBACK_MODEL != MODEL:
            print(f"[Fallback to {FALLBACK_MODEL}]")
            return self.client.messages.create(
                model=FALLBACK_MODEL,
                system=self.system_prompt,
                messages=self.messages,
                tools=self.tools.get_definitions(),
                max_tokens=ESCALATED_MAX_TOKENS,
            )
        else:
            # 增加 token 重试
            return self.client.messages.create(
                model=MODEL,
                system=self.system_prompt,
                messages=self.messages,
                tools=self.tools.get_definitions(),
                max_tokens=ESCALATED_MAX_TOKENS,
            )

    def _execute_tools(self, content) -> List[Dict[str, Any]]:
        """
        执行工具调用

        Args:
            content: LLM 响应内容（包含 tool_use block）

        Returns:
            工具结果列表
        """
        results = []

        for block in content:
            if block.type != "tool_use":
                continue

            tool_name = block.name
            tool_input = block.input
            tool_id = block.id

            print(f"> {tool_name}: {str(tool_input)[:120]}")

            try:
                result = self.tools.dispatch(tool_name, **tool_input)
                output = str(result)
                if len(output) > 50000:
                    output = output[:50000] + f"\n... ({len(output) - 50000} more chars truncated)"

                results.append({
                    "type": "tool_result",
                    "tool_use_id": tool_id,
                    "content": output,
                })

            except Exception as e:
                results.append({
                    "type": "tool_result",
                    "tool_use_id": tool_id,
                    "content": f"Error: {e}",
                })

        return results

    def _extract_final_text(self) -> str:
        """从最后一条消息中提取文本内容"""
        if not self.messages:
            return ""

        last = self.messages[-1]
        content = last.get("content", [])

        if isinstance(content, list):
            texts = []
            for block in content:
                if hasattr(block, "text"):
                    texts.append(block.text)
            return "\n".join(texts)
        elif isinstance(content, str):
            return content

        return ""

    def get_conversation_summary(self) -> str:
        """获取当前会话摘要（用于调试）"""
        return f"""Session Summary:
- Duration: {time.time() - self.session_start:.0f}s
- Messages: {len(self.messages)}
- Estimated tokens: {self.context.estimate_tokens(self.messages)}
- Tools registered: {self.tools.list_tools()}
"""

    # ── 记忆系统辅助方法 ───────────────────────────────────

    def _inject_memory_if_needed(self) -> None:
        """
        在 LLM 调用前注入相关记忆到上下文。
        若上一轮已存在 <memory> 块则替换，避免重复累积。
        """
        if not self.memory:
            return

        user_input = self._get_last_user_message()
        relevant = self.memory.get_relevant_for_context(user_input, max_entries=15)
        if not relevant:
            return

        memory_block = self._format_memory_block(relevant)

        # 查找上一轮是否已有 <memory> 注入，有则替换
        for i, msg in enumerate(self.messages):
            if msg.get("role") != "user":
                continue
            content = msg.get("content", "")
            if isinstance(content, str) and "<memory>" in content and "</memory>" in content:
                # 替换已有的 memory 块
                self.messages[i]["content"] = memory_block
                return

        # 没有找到已有 memory 块，作为新 user 消息插入
        # 插入到 messages 的合适位置（紧接在最后一条 user 消息之后，
        # 但需要在当前轮次开始时就注入）
        # 由于我们在 while True 开头调用，最后一条 user 消息就是当前轮次的输入
        # 所以我们 prepend 到当前轮次
        self.messages.append({"role": "user", "content": memory_block})

    def _get_last_user_message(self) -> str:
        """获取最后一条纯用户输入文本（排除 memory 注入和 tool_result）"""
        for msg in reversed(self.messages):
            if msg.get("role") == "user":
                content = msg.get("content", "")
                if isinstance(content, str):
                    if "<memory>" in content and "</memory>" in content:
                        continue  # 跳过记忆注入块
                    return content
                elif isinstance(content, list):
                    # 提取文本块
                    texts = []
                    for block in content:
                        if isinstance(block, dict) and block.get("type") == "text":
                            texts.append(block.get("text", ""))
                    return " ".join(texts)
        return ""

    def _format_memory_block(self, entries) -> str:
        """将记忆条目格式化为 <memory> XML 块"""
        lines = ["<memory>"]
        lines.append("  <relevant_memories_from_past_sessions>")
        for e in entries:
            status = ""
            if e.memory_type == "anomaly":
                status = " [RESOLVED]" if e.is_resolved else " [OPEN]"
            tag_str = f" (tags: {', '.join(e.tags)})" if e.tags else ""
            lines.append(f"    [{e.memory_type}]{status} {e.content}{tag_str}")
        lines.append("  </relevant_memories_from_past_sessions>")
        lines.append("</memory>")
        return "\n".join(lines)

    def _auto_capture_memories(self, content) -> None:
        """
        在特定工具执行后自动捕获学习/进展到记忆。
        触发工具: backtest_submit, optimize_submit, task_create
        """
        CAPTURE_TOOLS = {"backtest_submit", "optimize_submit", "task_create"}

        for block in content:
            if block.type != "tool_use":
                continue
            if block.name not in CAPTURE_TOOLS:
                continue

            from datetime import datetime, timedelta
            from .memory_manager import MemoryEntry

            input_summary = str(block.input)[:120]
            self.memory.add(MemoryEntry(
                memory_type="progress",
                content=f"{block.name}: {input_summary}",
                source=block.name,
                tags=[block.name],
                expires_at=(datetime.now() + timedelta(days=7)).strftime("%Y-%m-%d"),
            ))

    def summarize_session(self) -> str:
        """
        会话结束时调用：提取关键学习并写入记忆，然后清理。
        返回总结文本供用户查看。
        """
        if not self.memory:
            return "[No memory manager configured]"

        lines = ["Session summary — extracting learnings..."]
        learnings = 0

        # 启发式提取：扫描消息中的用户纠错和策略提及
        for msg in self.messages:
            content = msg.get("content", "")
            if not isinstance(content, str):
                continue

            # 用户纠错模式
            if msg.get("role") == "user" and any(
                kw in content.lower() for kw in ["wrong", "incorrect", "not right", "fix", "correction"]
            ):
                snippet = content[:200].replace("\n", " ")
                self.memory.add(MemoryEntry(
                    memory_type="lesson",
                    content=f"User corrected: {snippet}",
                    source="session_summary",
                ))
                learnings += 1

            # 成功回测模式
            if msg.get("role") == "assistant" and "sharpe" in content.lower() and "backtest" in content.lower():
                # 从回复中提取策略名（简单启发式）
                import re
                strategy_match = re.search(r'strategy["\']?\s*[:=]\s*["\']?([\w_]+)', content, re.I)
                if strategy_match:
                    strategy_name = strategy_match.group(1)
                    self.memory.add(MemoryEntry(
                        memory_type="progress",
                        content=f"Backtest completed for {strategy_name}",
                        source="session_summary",
                        tags=["backtest", strategy_name],
                        expires_at=(datetime.now() + timedelta(days=7)).strftime("%Y-%m-%d"),
                    ))
                    learnings += 1

        stats = self.memory.cleanup()
        lines.append(f"  {learnings} learnings stored.")
        lines.append(f"  Cleanup: {stats['removed']} removed, {stats['deduplicated']} deduplicated.")
        return "\n".join(lines)
