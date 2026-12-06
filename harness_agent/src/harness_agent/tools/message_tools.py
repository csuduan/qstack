"""
消息/团队协作工具
"""

from ..core.message_bus import Message, MessageBus
from ..core.team_manager import TeamManager
from ..core.tool_base import BaseTool, ToolDefinition, ToolResult


class SendMessageTool(BaseTool):
    """发送消息给指定 Agent"""

    def __init__(self, bus: MessageBus, sender: str = "lead"):
        self.bus = bus
        self.sender = sender

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="send_message",
            description="Send a message to another agent by name.",
            input_schema={
                "type": "object",
                "properties": {
                    "to": {"type": "string", "description": "Recipient agent name"},
                    "content": {"type": "string", "description": "Message content"},
                    "msg_type": {"type": "string", "enum": ["message", "task_request"], "default": "message"},
                },
                "required": ["to", "content"],
            },
        )

    def execute(self, to: str, content: str, msg_type: str = "message", **kwargs) -> ToolResult:
        msg = Message.create(self.sender, to, content, msg_type)
        self.bus.send(msg)
        return ToolResult(content=f"Sent {msg_type} to {to}")


class ReadInboxTool(BaseTool):
    """读取收件箱"""

    def __init__(self, bus: MessageBus, name: str = "lead"):
        self.bus = bus
        self.name = name

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="read_inbox",
            description="Read and clear messages from your inbox.",
            input_schema={"type": "object", "properties": {}},
        )

    def execute(self, **kwargs) -> ToolResult:
        msgs = self.bus.read_inbox(self.name)
        if not msgs:
            return ToolResult(content="Inbox is empty.")
        lines = []
        for m in msgs:
            lines.append(f"[{m.msg_type}] from {m.sender}: {m.content}")
        return ToolResult(content="\n".join(lines))


class BroadcastTool(BaseTool):
    """广播消息给所有队友"""

    def __init__(self, bus: MessageBus, team: TeamManager, sender: str = "lead"):
        self.bus = bus
        self.team = team
        self.sender = sender

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="broadcast",
            description="Broadcast a message to all teammates.",
            input_schema={
                "type": "object",
                "properties": {"content": {"type": "string"}},
                "required": ["content"],
            },
        )

    def execute(self, content: str, **kwargs) -> ToolResult:
        members = [m.name for m in self.team.get_members()]
        count = self.bus.broadcast(self.sender, content, members)
        return ToolResult(content=f"Broadcast to {count} teammates")


class ListTeamTool(BaseTool):
    """列出团队状态"""

    def __init__(self, team: TeamManager):
        self.team = team

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="list_team",
            description="List all teammates and their status.",
            input_schema={"type": "object", "properties": {}},
        )

    def execute(self, **kwargs) -> ToolResult:
        return ToolResult(content=self.team.render_team())


class ShutdownRequestTool(BaseTool):
    """请求关闭队友"""

    def __init__(self, team: TeamManager):
        self.team = team

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="request_shutdown",
            description="Request a teammate to shut down gracefully.",
            input_schema={
                "type": "object",
                "properties": {"teammate": {"type": "string"}},
                "required": ["teammate"],
            },
        )

    def execute(self, teammate: str, **kwargs) -> ToolResult:
        req_id = self.team.request_shutdown(teammate)
        return ToolResult(content=f"Shutdown request {req_id} sent to {teammate}")


class PlanApprovalTool(BaseTool):
    """审批计划"""

    def __init__(self, team: TeamManager):
        self.team = team

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(
            name="plan_approval",
            description="Approve or reject a plan proposal from a teammate.",
            input_schema={
                "type": "object",
                "properties": {
                    "request_id": {"type": "string"},
                    "approve": {"type": "boolean"},
                    "feedback": {"type": "string"},
                },
                "required": ["request_id", "approve"],
            },
        )

    def execute(self, request_id: str, approve: bool, feedback: str = "", **kwargs) -> ToolResult:
        ok = self.team.review_plan(request_id, approve, feedback)
        if ok:
            return ToolResult(content=f"Plan {request_id}: {'approved' if approve else 'rejected'}")
        return ToolResult(content="", success=False, error=f"Unknown request_id: {request_id}")
