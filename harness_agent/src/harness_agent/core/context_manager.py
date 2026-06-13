"""
上下文压缩管理器
基于 learn-claude-code s06_context_compact 设计

策略：
1. Micro-compact: 每次 LLM 调用前，清理过旧的 tool_result
2. Auto-compact: 当 token 数超过阈值时，调用 LLM 生成摘要替换历史消息
"""

import json
import time
from pathlib import Path
from typing import List, Dict, Any


class ContextManager:
    """管理对话上下文，防止溢出"""

    def __init__(self, client, model: str, token_threshold: int = 100000,
                 keep_recent_results: int = 3):
        self.client = client
        self.model = model
        self.token_threshold = token_threshold
        self.keep_recent = keep_recent_results

    def estimate_tokens(self, messages: List[Dict[str, Any]]) -> int:
        """粗略估算消息列表的 token 数（字符数 / 4）"""
        return len(json.dumps(messages, default=str)) // 4

    def microcompact(self, messages: List[Dict[str, Any]]) -> None:
        """
        微观压缩：清理过旧的 tool_result，只保留最近的 N 个
        在每次 LLM 调用前执行，O(n) 复杂度
        """
        # 收集所有 tool_result 的引用
        tool_results = []
        for msg in messages:
            if msg.get("role") == "user" and isinstance(msg.get("content"), list):
                for part in msg["content"]:
                    if isinstance(part, dict) and part.get("type") == "tool_result":
                        tool_results.append(part)

        if len(tool_results) <= self.keep_recent:
            return

        # 清理旧的 tool_result，替换为 [cleared] 标记
        for part in tool_results[:-self.keep_recent]:
            if isinstance(part.get("content"), str) and len(part["content"]) > 100:
                part["content"] = "[cleared]"

    def auto_compact(self, messages: List[Dict[str, Any]], transcript_dir: Path = None) -> List[Dict[str, Any]]:
        """
        自动压缩：当上下文过大时，生成摘要替换历史消息

        Args:
            messages: 当前消息列表
            transcript_dir: 转录文件保存目录

        Returns:
            压缩后的消息列表（通常只剩 2-3 条：system + summary + recent）
        """
        if transcript_dir:
            transcript_dir.mkdir(exist_ok=True)
            path = transcript_dir / f"transcript_{int(time.time())}.jsonl"
            with open(path, "w") as f:
                for msg in messages:
                    f.write(json.dumps(msg, default=str) + "\n")
        else:
            path = None

        # 取最近 80000 字符的对话文本用于摘要
        conv_text = json.dumps(messages, default=str)[-80000:]

        summary = self._generate_summary(conv_text)

        # 构建压缩后的消息列表
        compressed = []
        if path:
            compressed.append({
                "role": "user",
                "content": f"[Compressed. Transcript: {path}]\n{summary}"
            })
        else:
            compressed.append({
                "role": "user",
                "content": f"[Context compressed]\n{summary}"
            })

        return compressed

    def _generate_summary(self, conv_text: str) -> str:
        """调用 LLM 生成对话摘要"""
        prompt = (
            "Summarize the following conversation for continuity. "
            "Preserve: key decisions, task progress, open items, and any errors. "
            "Be concise but complete.\n\n"
            f"{conv_text}"
        )
        try:
            resp = self.client.messages.create(
                model=self.model,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=2000,
            )
            return resp.content[0].text
        except Exception as e:
            return f"[Summary generation failed: {e}]"
