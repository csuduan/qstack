"""
Agent Bus 频道常量定义。

频道命名约定：
- qtrader_*: qtrader 发布的实时数据与事件
- monitor_*: monitor agent 发布的监控反馈与告警
- supervisor_task: supervisor 向 worker agent 下发的任务
- research_result: research agent 返回的研究结果
- deploy_status: deploy agent 返回的部署状态
"""

# qtrader 实时数据频道
QTRADER_POSITIONS = "qtrader_positions"
QTRADER_ORDERS = "qtrader_orders"
QTRADER_TRADES = "qtrader_trades"
QTRADER_RISK = "qtrader_risk"
QTRADER_HEARTBEAT = "qtrader_heartbeat"
QTRADER_EXCEPTIONS = "qtrader_exceptions"

# 配置热更频道
QTRADER_CONFIG_UPDATE = "qtrader_config_update"
QTRADER_CONFIG_ACK = "qtrader_config_ack"

# Agent 协调频道
MONITOR_FEEDBACK = "monitor_feedback"
MONITOR_ALERT = "monitor_alert"
SUPERVISOR_TASK = "supervisor_task"
RESEARCH_RESULT = "research_result"
DEPLOY_STATUS = "deploy_status"

# 所有频道
ALL_CHANNELS = [
    QTRADER_POSITIONS,
    QTRADER_ORDERS,
    QTRADER_TRADES,
    QTRADER_RISK,
    QTRADER_HEARTBEAT,
    QTRADER_EXCEPTIONS,
    QTRADER_CONFIG_UPDATE,
    QTRADER_CONFIG_ACK,
    MONITOR_FEEDBACK,
    MONITOR_ALERT,
    SUPERVISOR_TASK,
    RESEARCH_RESULT,
    DEPLOY_STATUS,
]

# 需要持久化的关键频道（写入 PostgreSQL/SQLite）
PERSISTED_CHANNELS = [
    QTRADER_POSITIONS,
    QTRADER_ORDERS,
    QTRADER_TRADES,
    QTRADER_RISK,
    QTRADER_EXCEPTIONS,
    QTRADER_CONFIG_UPDATE,
    QTRADER_CONFIG_ACK,
    MONITOR_FEEDBACK,
    MONITOR_ALERT,
    SUPERVISOR_TASK,
    RESEARCH_RESULT,
    DEPLOY_STATUS,
]
