.PHONY: help sync sync-dev test test-be test-ha test-research test-monitor lint lint-be lint-ha lint-research lint-monitor format start-be start-ha start-research start-monitor research monitor clean

PROJECT_ROOT := $(shell pwd)
BE_DIR := $(PROJECT_ROOT)/backtest_engine
HA_DIR := $(PROJECT_ROOT)/harness_agent
RESEARCH_DIR := $(PROJECT_ROOT)/agents/agent_research
MONITOR_DIR := $(PROJECT_ROOT)/agents/agent_monitor

help: ## 显示可用命令
	@echo "qstack 工程命令:"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

sync: ## 安装生产依赖
	cd $(BE_DIR) && uv sync
	cd $(HA_DIR) && uv sync
	cd $(RESEARCH_DIR) && uv sync
	cd $(MONITOR_DIR) && uv sync

sync-dev: ## 安装开发依赖（含测试、lint 工具）
	cd $(BE_DIR) && uv sync --extra dev
	cd $(HA_DIR) && uv sync --extra dev
	cd $(RESEARCH_DIR) && uv sync --extra dev
	cd $(MONITOR_DIR) && uv sync --extra dev

test: test-be test-ha test-research test-monitor ## 运行所有测试

test-be: ## 运行回测引擎测试
	cd $(BE_DIR) && uv run pytest tests/ -v

test-ha: ## 运行 Agent 框架测试
	cd $(HA_DIR) && uv run pytest tests/ -v

test-research: ## 运行研究 Agent 测试
	cd $(RESEARCH_DIR) && uv run pytest tests/ -v

test-monitor: ## 运行监控 Agent 测试
	cd $(MONITOR_DIR) && uv run pytest tests/ -v

lint: lint-be lint-ha lint-research lint-monitor ## 运行所有 lint

lint-be: ## 格式化并检查回测引擎
	cd $(BE_DIR) && uv run ruff check . && uv run ruff format --check .

lint-ha: ## 格式化并检查 Agent 框架
	cd $(HA_DIR) && uv run ruff check . && uv run ruff format --check .

lint-research: ## 格式化并检查研究 Agent
	cd $(RESEARCH_DIR) && uv run ruff check . && uv run ruff format --check .

lint-monitor: ## 格式化并检查监控 Agent
	cd $(MONITOR_DIR) && uv run ruff check . && uv run ruff format --check .

format: ## 自动格式化所有代码
	cd $(BE_DIR) && uv run ruff format .
	cd $(HA_DIR) && uv run ruff format .
	cd $(RESEARCH_DIR) && uv run ruff format .
	cd $(MONITOR_DIR) && uv run ruff format .

start-be: ## 启动回测引擎服务（端口 8080）
	cd $(BE_DIR) && uv run python -m backtest_engine.api.service

start-ha: ## 启动 Agent REPL
	cd $(HA_DIR) && uv run qstack

start-research: ## 启动研究 Agent 工作流（示例任务）
	cd $(RESEARCH_DIR) && uv run python -m agents.agent_research.workflow "研究螺纹钢季节性规律，开发一条策略" --mock-data

start-monitor: ## 启动监控 Agent 单次运行（mock 模式）
	cd $(MONITOR_DIR) && uv run python -m agents.agent_monitor.workflow --run-once --mock

research: ## 启动研究 Agent CLI（需传入任务描述：make research TASK=\"...\")
	cd $(RESEARCH_DIR) && uv run python -m agents.agent_research.workflow "$(TASK)" --mock-data

monitor: ## 启动监控 Agent CLI（可传参数：make monitor ARGS="--run-once --mock"）
	cd $(MONITOR_DIR) && uv run python -m agents.agent_monitor.workflow $(ARGS)

clean: ## 清理产物、缓存与虚拟环境
	rm -rf $(PROJECT_ROOT)/artifacts
	rm -rf $(BE_DIR)/.pytest_cache $(HA_DIR)/.pytest_cache $(RESEARCH_DIR)/.pytest_cache $(MONITOR_DIR)/.pytest_cache
	find $(PROJECT_ROOT) -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find $(PROJECT_ROOT) -type d -name .ruff_cache -exec rm -rf {} + 2>/dev/null || true
	find $(PROJECT_ROOT) -type f -name '*.pyc' -delete 2>/dev/null || true
