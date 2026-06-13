"""
记忆管理系统 — 持久化跨会话的知识与学习

融合 Claude Code（索引+主题文件）与 Hermes（密集声明式事实）设计：
- MEMORY.md 作为索引（≤200 行），每会话加载
- 类型化 .md 文件存储详细记忆
- 简单关键词搜索，无向量嵌入依赖
"""

import hashlib
import re
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional


@dataclass
class MemoryEntry:
    """单条记忆事实 — Hermes-style 密集声明式条目"""

    content: str
    memory_type: str  # user | strategy | anomaly | decision | lesson | progress
    created_at: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d"))
    updated_at: Optional[str] = None
    resolved_at: Optional[str] = None
    expires_at: Optional[str] = None
    source: str = ""
    tags: list = field(default_factory=list)

    @property
    def fingerprint(self) -> str:
        """稳定哈希，用于去重和索引"""
        normalized = self.content.lower().strip().rstrip(".")
        return hashlib.md5(f"{self.memory_type}:{normalized}".encode()).hexdigest()[:12]

    @property
    def is_expired(self) -> bool:
        if not self.expires_at:
            return False
        return datetime.now().strftime("%Y-%m-%d") > self.expires_at

    @property
    def is_resolved(self) -> bool:
        return self.resolved_at is not None

    def to_dict(self) -> dict:
        d = asdict(self)
        # 过滤空值，保持文件简洁
        return {k: v for k, v in d.items() if v}

    @classmethod
    def from_dict(cls, d: dict) -> "MemoryEntry":
        # 兼容旧数据：忽略未知字段
        known = set(cls.__dataclass_fields__.keys())
        return cls(**{k: v for k, v in d.items() if k in known})


class MemoryManager:
    """文件型记忆管理器"""

    # 类型 -> 文件名映射
    MEMORY_FILES = {
        "user": "user.md",
        "anomaly": "anomalies.md",
        "strategy": "strategies.md",
        "decision": "deployments.md",
        "lesson": "lessons.md",
        "progress": "progress.md",
    }

    INDEX_FILE = "MEMORY.md"

    def __init__(self, memory_dir: Path, max_index_lines: int = 200):
        self.memory_dir = memory_dir
        self.memory_dir.mkdir(parents=True, exist_ok=True)
        self.max_index_lines = max_index_lines
        self._type_cache_data: Dict[str, List[MemoryEntry]] = {}

    # ── 核心 CRUD ─────────────────────────────────────────

    def add(self, entry: MemoryEntry) -> bool:
        """
        添加记忆条目。自动去重。
        返回 True 表示新增，False 表示重复/合并。
        """
        existing = self.get(entry.memory_type, entry.fingerprint)
        if existing:
            # 内容相似度 > 80% 视为重复
            if self._similarity(existing.content, entry.content) > 0.8:
                # 合并 tags
                merged_tags = list(set(existing.tags + entry.tags))
                if merged_tags != existing.tags:
                    existing.tags = merged_tags
                    existing.updated_at = datetime.now().strftime("%Y-%m-%d")
                    self._save_type(entry.memory_type)
                return False

        entries = self._load_type(entry.memory_type)
        entries.append(entry)
        self._save_type(entry.memory_type)
        self._rebuild_index()
        return True

    def get(self, memory_type: str, fingerprint: str) -> Optional[MemoryEntry]:
        """通过类型和指纹精确查找"""
        entries = self._load_type(memory_type)
        for e in entries:
            if e.fingerprint == fingerprint:
                return e
        return None

    def update(self, memory_type: str, fingerprint: str, **kwargs) -> bool:
        """更新现有记忆字段"""
        entry = self.get(memory_type, fingerprint)
        if not entry:
            return False
        for k, v in kwargs.items():
            if hasattr(entry, k):
                setattr(entry, k, v)
        entry.updated_at = datetime.now().strftime("%Y-%m-%d")
        self._save_type(memory_type)
        self._rebuild_index()
        return True

    def delete(self, memory_type: str, fingerprint: str) -> bool:
        """删除记忆条目"""
        entries = self._load_type(memory_type)
        original_len = len(entries)
        entries[:] = [e for e in entries if e.fingerprint != fingerprint]
        if len(entries) < original_len:
            self._save_type(memory_type)
            self._rebuild_index()
            return True
        return False

    def mark_resolved(self, memory_type: str, fingerprint: str) -> bool:
        """标记异常已解决"""
        return self.update(
            memory_type,
            fingerprint,
            resolved_at=datetime.now().strftime("%Y-%m-%d"),
        )

    # ── 检索 ──────────────────────────────────────────────

    def search(self, query: str, memory_type: Optional[str] = None, limit: int = 10) -> List[MemoryEntry]:
        """关键词搜索，返回按相关性排序的结果"""
        query_terms = set(query.lower().split())
        scored = []

        types_to_search = [memory_type] if memory_type else list(self.MEMORY_FILES.keys())

        for mtype in types_to_search:
            entries = self._load_type(mtype)
            for entry in entries:
                if entry.is_expired:
                    continue
                score = self._score_entry(entry, query_terms)
                if score > 0:
                    scored.append((score, entry))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [e for _, e in scored[:limit]]

    def get_relevant_for_context(self, user_input: str, max_entries: int = 15) -> List[MemoryEntry]:
        """
        选择应注入 LLM 上下文的记忆。
        优先：user > 未解决 anomaly > strategy > 其他
        """
        query_terms = set(user_input.lower().split())
        scored = []

        priority_order = ["user", "anomaly", "strategy", "decision", "lesson"]

        for mtype in priority_order:
            entries = self._load_type(mtype)
            for entry in entries:
                if entry.is_expired:
                    continue
                if mtype == "anomaly" and entry.is_resolved:
                    continue  # 已解决的异常不自动注入

                score = self._score_entry(entry, query_terms)

                # 优先级加成
                if mtype == "user":
                    score += 3
                elif mtype == "anomaly" and not entry.is_resolved:
                    score += 5
                elif mtype == "strategy":
                    score += 2
                elif mtype == "decision":
                    score += 1

                scored.append((score, entry))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [e for _, e in scored[:max_entries]]

    def get_index_summary(self) -> str:
        """返回 MEMORY.md 全文"""
        index_path = self.memory_dir / self.INDEX_FILE
        if index_path.exists():
            return index_path.read_text(encoding="utf-8")
        return "# qstack Memory\n\n(No memories yet)\n"

    def get_type_summary(self, memory_type: str) -> str:
        """返回特定类型记忆文件的内容"""
        filename = self.MEMORY_FILES.get(memory_type)
        if not filename:
            return f"Unknown memory type: {memory_type}"
        path = self.memory_dir / filename
        if path.exists():
            return path.read_text(encoding="utf-8")
        return f"# {memory_type.capitalize()}\n\n(No entries)\n"

    # ── 维护 ──────────────────────────────────────────────

    def cleanup(self) -> Dict[str, int]:
        """
        清理：过期条目、去重、修剪索引。
        返回统计 {"removed": N, "deduplicated": M}
        """
        removed = 0
        deduplicated = 0

        for mtype in list(self.MEMORY_FILES.keys()):
            entries = self._load_type(mtype)
            original_len = len(entries)

            # 1. 过滤过期
            entries[:] = [e for e in entries if not e.is_expired]
            removed += original_len - len(entries)

            # 2. 去重：同一 fingerprint 保留最新的
            seen = {}
            unique = []
            for e in entries:
                fp = e.fingerprint
                if fp in seen:
                    # 保留更新的（有 updated_at 或更新的 created_at）
                    existing = seen[fp]
                    if (e.updated_at or e.created_at) >= (existing.updated_at or existing.created_at):
                        seen[fp] = e
                        unique = [x for x in unique if x.fingerprint != fp]
                        unique.append(e)
                        deduplicated += 1
                else:
                    seen[fp] = e
                    unique.append(e)
            entries[:] = unique

            # 3. 已解决异常：超过 30 天移除
            if mtype == "anomaly":
                cutoff = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")
                entries[:] = [
                    e for e in entries
                    if not (e.is_resolved and e.resolved_at and e.resolved_at < cutoff)
                ]
                removed += original_len - len(entries)

            self._save_type(mtype)

        self._rebuild_index()

        return {"removed": removed, "deduplicated": deduplicated}

    # ── 内部：文件读写 ────────────────────────────────────

    def _load_type(self, memory_type: str) -> List[MemoryEntry]:
        """从缓存或文件加载某类型的全部记忆"""
        if memory_type in self._type_cache_data:
            return self._type_cache_data[memory_type]

        filename = self.MEMORY_FILES.get(memory_type)
        if not filename:
            self._type_cache_data[memory_type] = []
            return self._type_cache_data[memory_type]
        path = self.memory_dir / filename
        if not path.exists():
            self._type_cache_data[memory_type] = []
            return self._type_cache_data[memory_type]

        self._type_cache_data[memory_type] = self._parse_file(path, memory_type)
        return self._type_cache_data[memory_type]

    def _save_type(self, memory_type: str) -> None:
        """将某类型记忆写回 .md 文件"""
        filename = self.MEMORY_FILES.get(memory_type)
        if not filename:
            return
        entries = self._type_cache_data.get(memory_type, [])
        path = self.memory_dir / filename
        text = self._render_entries(entries, memory_type)
        path.write_text(text, encoding="utf-8")

    def _parse_file(self, path: Path, memory_type: str) -> List[MemoryEntry]:
        """解析 .md 文件为 MemoryEntry 列表"""
        text = path.read_text(encoding="utf-8")
        entries = []

        for line in text.split("\n"):
            line = line.strip()
            if not line.startswith("- "):
                continue

            content = line[2:].strip()
            if not content:
                continue

            # 解析 [YYYY-MM-DD] 前缀
            created_at = datetime.now().strftime("%Y-%m-%d")
            date_match = re.match(r"^\[(\d{4}-\d{2}-\d{2})\]\s*", content)
            if date_match:
                created_at = date_match.group(1)
                content = content[date_match.end():].strip()

            # 解析状态后缀 [OPEN] / [RESOLVED]
            resolved_at = None
            if "[RESOLVED]" in content:
                resolved_at = created_at  # 简化：使用创建日期作为解决日期
                content = content.replace("[RESOLVED]", "").strip()
            elif "[OPEN]" in content:
                content = content.replace("[OPEN]", "").strip()

            # 解析 # tags: tag1, tag2 后缀
            tags = []
            tag_match = re.search(r"#\s*tags:\s*([^#]+)$", content)
            if tag_match:
                tags = [t.strip() for t in tag_match.group(1).split(",") if t.strip()]
                content = content[:tag_match.start()].strip()

            entries.append(MemoryEntry(
                content=content,
                memory_type=memory_type,
                created_at=created_at,
                resolved_at=resolved_at,
                tags=tags,
            ))

        return entries

    def _render_entries(self, entries: List[MemoryEntry], memory_type: str) -> str:
        """将 MemoryEntry 列表渲染为 .md 文件"""
        lines = [f"# {memory_type.capitalize()}"]
        if not entries:
            lines.append("")
            lines.append("(No entries)")
            return "\n".join(lines) + "\n"

        lines.append("")
        for e in entries:
            prefix = f"[{e.created_at}] " if e.created_at else ""

            status = ""
            if memory_type == "anomaly":
                status = " [RESOLVED]" if e.is_resolved else " [OPEN]"

            tag_suffix = ""
            if e.tags:
                tag_suffix = f" # tags: {', '.join(e.tags)}"

            lines.append(f"- {prefix}{e.content}{status}{tag_suffix}")

        return "\n".join(lines) + "\n"

    def _rebuild_index(self) -> None:
        """从所有类型文件重建 MEMORY.md 索引"""
        lines = ["# qstack Memory", ""]
        total_entries = 0

        # 按优先级顺序排列
        priority_order = ["user", "strategy", "anomaly", "decision", "lesson"]

        for mtype in priority_order:
            entries = self._load_type(mtype)
            if not entries:
                continue

            lines.append(f"## {mtype.capitalize()}")
            lines.append("")

            for e in entries:
                prefix = f"[{e.created_at}] " if e.created_at else ""
                status = ""
                if mtype == "anomaly":
                    status = " [RESOLVED]" if e.is_resolved else " [OPEN]"
                lines.append(f"- {prefix}{e.content}{status}")
                total_entries += 1

            lines.append("")

        # 修剪到 max_index_lines（保留头部，去掉尾部）
        if len(lines) > self.max_index_lines:
            # 保留标题和前面的条目，截断后面的
            cutoff = self.max_index_lines - 3
            lines = lines[:cutoff]
            lines.append("")
            lines.append("_... (truncated, use memory_search or memory_read for full history)_")

        index_path = self.memory_dir / self.INDEX_FILE
        index_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # ── 内部：辅助方法 ────────────────────────────────────

    def _score_entry(self, entry: MemoryEntry, query_terms: set) -> int:
        """计算条目与查询词的相关性分数"""
        entry_text = f"{entry.content} {' '.join(entry.tags)}".lower()
        entry_terms = set(entry_text.split())
        return len(query_terms & entry_terms)

    def _similarity(self, a: str, b: str) -> float:
        """简单文本相似度：交集/并集"""
        a_set = set(a.lower().split())
        b_set = set(b.lower().split())
        if not a_set or not b_set:
            return 0.0
        return len(a_set & b_set) / len(a_set | b_set)

