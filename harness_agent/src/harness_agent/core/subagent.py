"""
子代理系统
基于 learn-claude-code s04_subagent 设计

将复杂任务隔离到独立的 LLM 调用中，避免污染主上下文
支持 Explore（只读）和 general-purpose（读写）两种模式
"""

from collections.abc import Callable

from anthropic import Anthropic


class SubagentRunner:
    """
    子代理运行器
    创建独立的 LLM 会话上下文，执行特定任务
    """

    # Explore 模式只读工具
    EXPLORE_TOOLS = [
        {
            "name": "bash",
            "description": "Run a shell command (read-only operations preferred).",
            "input_schema": {
                "type": "object",
                "properties": {"command": {"type": "string"}},
                "required": ["command"],
            },
        },
        {
            "name": "read_file",
            "description": "Read file contents.",
            "input_schema": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    ]

    # 通用模式读写工具
    GENERAL_TOOLS = EXPLORE_TOOLS + [
        {
            "name": "write_file",
            "description": "Write content to a file.",
            "input_schema": {
                "type": "object",
                "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                "required": ["path", "content"],
            },
        },
        {
            "name": "edit_file",
            "description": "Replace exact text in a file.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "old_text": {"type": "string"},
                    "new_text": {"type": "string"},
                },
                "required": ["path", "old_text", "new_text"],
            },
        },
    ]

    MAX_ROUNDS = 30
    MAX_OUTPUT = 50000

    def __init__(self, client: Anthropic, model: str, tool_handlers: dict[str, Callable]):
        self.client = client
        self.model = model
        self.tool_handlers = tool_handlers

    def run(
        self,
        prompt: str,
        agent_type: str = "Explore",
        max_rounds: int = None,
        system_prompt: str = None,
    ) -> str:
        """
        运行子代理

        Args:
            prompt: 任务提示词
            agent_type: 'Explore' | 'general-purpose'
            max_rounds: 最大轮数
            system_prompt: 可选的系统提示词

        Returns:
            子代理的总结文本
        """
        tools = self.EXPLORE_TOOLS if agent_type == "Explore" else self.GENERAL_TOOLS
        rounds = max_rounds or self.MAX_ROUNDS

        messages = [{"role": "user", "content": prompt}]
        final_response = None

        for _ in range(rounds):
            try:
                response = self.client.messages.create(
                    model=self.model,
                    system=system_prompt
                    or f"You are a {agent_type} subagent. Be thorough but concise in your summary.",
                    messages=messages,
                    tools=tools,
                    max_tokens=8000,
                )
            except Exception as e:
                return f"[Subagent error: {e}]"

            messages.append({"role": "assistant", "content": response.content})

            if response.stop_reason != "tool_use":
                final_response = response
                break

            # 执行工具
            results = []
            for block in response.content:
                if block.type == "tool_use":
                    handler = self.tool_handlers.get(block.name)
                    if handler:
                        try:
                            output = handler(**block.input)
                            output = str(output)[: self.MAX_OUTPUT]
                        except Exception as e:
                            output = f"Error: {e}"
                    else:
                        output = f"Unknown tool: {block.name}"
                    results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": output,
                        }
                    )

            messages.append({"role": "user", "content": results})

        # 提取最终文本
        if final_response:
            texts = [b.text for b in final_response.content if hasattr(b, "text")]
            return "\n".join(texts) or "(no summary)"

        return "[Subagent reached max rounds without finishing]"
