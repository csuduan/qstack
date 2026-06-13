# 量栈 (QuantStack)

**QuantStack** — 基于 [learn-claude-code](https://github.com/shareAI-lab/learn-claude-code) 架构的全栈量化交易平台 Agent。

## 架构设计

| 模块 | 来源 | 功能 |
|------|------|------|
| `agent_loop.py` | s01 + s02 | 核心循环：LLM → 工具执行 → 反馈 |
| `context_manager.py` | s06 | 上下文压缩（microcompact + auto_compact）|
| `skill_loader.py` | s05 | 专业知识库动态加载 |
| `background_manager.py` | s08 | 后台线程任务管理 |
| `subagent.py` | s04 | 子代理隔离复杂任务 |
| `message_bus.py` / `team_manager.py` | s09/s10/s11 | 多 Agent 协作与消息传递 |
| `backtest_client.py` | — | 回测引擎 HTTP 客户端 |
| `todo_tool.py` | s03 | 轻量待办追踪 |
| `task_tools.py` | s07 | 持久化任务系统，支持依赖关系 |
| `exceptions.py` | s11 | 错误恢复与降级策略 |

## 快速开始

```bash
# 安装依赖
uv sync

# 开发模式（含测试、lint 工具）
uv sync --extra dev

# 配置环境变量
cp .env.example .env
# 编辑 .env 填入 ANTHROPIC_API_KEY

# 运行
uv run python -m harness_agent.main
# 或使用入口脚本
uv run qstack
```

## REPL 命令

| 命令 | 说明 |
|------|------|
| `/compact` | 手动压缩上下文 |
| `/tasks` | 查看所有任务 |
| `/skills` | 查看已加载技能 |
| `/bg` | 查看后台任务 |
| `/team` | 查看团队状态 |
| `/inbox` | 查看收件箱 |
| `/summary` | 会话统计 |
| `/clear` | 清空对话 |
| `q` | 退出 |

## 项目结构

```
├── src/harness_agent/
│   ├── main.py              # 入口
│   ├── core/                # 核心框架
│   │   ├── agent_loop.py    # Agent 循环
│   │   ├── tool_base.py     # 工具基类 + 注册表
│   │   ├── context_manager.py
│   │   ├── skill_loader.py
│   │   ├── background_manager.py
│   │   ├── subagent.py
│   │   ├── message_bus.py
│   │   ├── team_manager.py
│   │   ├── backtest_client.py
│   │   ├── config.py
│   │   └── exceptions.py
│   ├── tools/               # 工具实现
│   │   ├── bash_tool.py
│   │   ├── file_tools.py
│   │   ├── todo_tool.py
│   │   ├── task_tools.py
│   │   ├── skill_tool.py
│   │   ├── background_tools.py
│   │   ├── subagent_tool.py
│   │   ├── message_tools.py
│   │   └── quant_tools.py
│   └── utils/
│       └── path_utils.py
├── skills/                  # 知识库
│   ├── backtest/SKILL.md
│   └── risk_management/SKILL.md
├── pyproject.toml           # uv 项目配置
├── uv.lock                  # 锁定依赖版本
└── .env.example
```

## 参考资料
* [HKUDS/OpenHarness](https://github.com/HKUDS/OpenHarness/blob/main/src/openharness/utils/shell.py)