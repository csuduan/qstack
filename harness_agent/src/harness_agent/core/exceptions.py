"""
Harness Agent 异常处理模块
基于 learn-claude-code s11_error_recovery 设计
"""


class AgentError(Exception):
    """Agent 基础异常"""

    pass


class ToolError(AgentError):
    """工具执行异常"""

    pass


class ToolNotFoundError(ToolError):
    """工具未找到"""

    pass


class ToolExecutionError(ToolError):
    """工具执行失败"""

    pass


class RetryableError(AgentError):
    """可重试的异常（网络超时等）"""

    pass


class PermanentError(AgentError):
    """不可恢复的异常"""

    pass


class ContextOverflowError(AgentError):
    """上下文超限"""

    pass


class SkillNotFoundError(AgentError):
    """Skill 未找到"""

    pass


class ValidationError(AgentError):
    """参数校验失败"""

    pass
