"""
记忆系统工具 — 暴露给 LLM 的读写查接口

Manager + Tool 模式：MemoryManager 处理业务逻辑，
MemoryReadTool / MemoryWriteTool / MemorySearchTool 提供 LLM 接口。
"""

from typing import Optional

from ..core.memory_manager import MemoryEntry, MemoryManager
from ..core.tool_base import BaseTool, ToolDefinition, ToolResult


class MemoryReadTool(BaseTool):
    """读取记忆文件"""

    def __init__(self, memory_manager: MemoryManager):
        self.mm = memory_manager

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="memory_read",
            description=(
                "Read memories from the persistent memory store. "
                "Use type='index' to get the MEMORY.md overview, "
                "or type='user'/'anomaly'/'strategy'/'decision'/'lesson' "
                "to read a specific memory file. "
                "Optionally filter by keyword search within the selected type."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "type": {
                        "type": "string",
                        "enum": ["index", "user", "anomaly", "strategy", "decision", "lesson"],
                        "description": "Which memory file to read. 'index' returns MEMORY.md summary.",
                    },
                    "search": {
                        "type": "string",
                        "description": "Optional keyword filter within the selected type.",
                    },
                    "limit": {
                        "type": "integer",
                        "default": 50,
                        "description": "Max entries to return.",
                    },
                },
                "required": ["type"],
            },
        )

    def execute(self, type: str, search: Optional[str] = None, limit: int = 50) -> ToolResult:
        if type == "index":
            return ToolResult(self.mm.get_index_summary())

        text = self.mm.get_type_summary(type)
        if search:
            lines = text.split("\n")
            filtered = [l for l in lines if search.lower() in l.lower() or l.startswith("#")]
            text = "\n".join(filtered[: limit + 5])  # +5 for headers

        return ToolResult(text)


class MemoryWriteTool(BaseTool):
    """写入或更新记忆"""

    def __init__(self, memory_manager: MemoryManager):
        self.mm = memory_manager

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="memory_write",
            description=(
                "Write a new memory fact or update an existing one. "
                "Use for recording user preferences, strategy learnings, "
                "detected anomalies, deployment decisions, or general lessons. "
                "Keep entries dense and declarative (under 150 chars for index). "
                "Set resolve=true with fingerprint to mark an anomaly as resolved."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "memory_type": {
                        "type": "string",
                        "enum": ["user", "anomaly", "strategy", "decision", "lesson", "progress"],
                        "description": "Category of memory.",
                    },
                    "content": {
                        "type": "string",
                        "description": "The fact to remember. Dense, declarative, no narrative prose.",
                    },
                    "tags": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Optional tags for categorization.",
                    },
                    "resolve": {
                        "type": "boolean",
                        "default": False,
                        "description": "If true and memory_type=anomaly, mark matching entry as resolved.",
                    },
                    "fingerprint": {
                        "type": "string",
                        "description": "Required when resolve=true. The fingerprint of the anomaly to resolve.",
                    },
                },
                "required": ["memory_type", "content"],
            },
        )

    def execute(
        self,
        memory_type: str,
        content: str,
        tags: Optional[list] = None,
        resolve: bool = False,
        fingerprint: Optional[str] = None,
    ) -> ToolResult:
        if resolve:
            if not fingerprint:
                return ToolResult("Error: fingerprint is required when resolve=true", is_error=True)
            ok = self.mm.mark_resolved(memory_type, fingerprint)
            if ok:
                return ToolResult(f"Marked {memory_type}/{fingerprint} as resolved.")
            return ToolResult(f"Entry {memory_type}/{fingerprint} not found.", is_error=True)

        entry = MemoryEntry(
            content=content,
            memory_type=memory_type,
            tags=tags or [],
            source="memory_write",
        )
        added = self.mm.add(entry)
        if added:
            return ToolResult(f"Memory saved: [{memory_type}] {content}")
        return ToolResult(f"Memory updated (deduplicated): [{memory_type}] {content}")


class MemorySearchTool(BaseTool):
    """搜索记忆"""

    def __init__(self, memory_manager: MemoryManager):
        self.mm = memory_manager

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="memory_search",
            description=(
                "Search across all memory files for entries matching keywords. "
                "Returns ranked results from most relevant to least."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Search keywords.",
                    },
                    "memory_type": {
                        "type": "string",
                        "enum": ["user", "anomaly", "strategy", "decision", "lesson", "progress"],
                        "description": "Optional: restrict to a specific type.",
                    },
                    "limit": {
                        "type": "integer",
                        "default": 10,
                        "description": "Max results.",
                    },
                },
                "required": ["query"],
            },
        )

    def execute(
        self,
        query: str,
        memory_type: Optional[str] = None,
        limit: int = 10,
    ) -> ToolResult:
        results = self.mm.search(query, memory_type=memory_type, limit=limit)
        if not results:
            return ToolResult(f"No memories found for: '{query}'")

        lines = [f"Found {len(results)} memories for '{query}':", ""]
        for e in results:
            status = ""
            if e.memory_type == "anomaly":
                status = " [RESOLVED]" if e.is_resolved else " [OPEN]"
            tag_str = f" (tags: {', '.join(e.tags)})" if e.tags else ""
            lines.append(f"  [{e.memory_type}]{status} {e.content}{tag_str}")

        return ToolResult("\n".join(lines))
