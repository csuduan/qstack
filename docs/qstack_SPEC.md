# 量化全栈平台 — 系统规格说明书

**文档编号**: AQ-SPEC-001  
**版本**: v1.1  
**日期**: 2026-06-15  
**状态**: 正式发布  
**编制**: 产品 & 架构团队  

---

## 修订记录

| 版本 | 日期 | 修订内容 | 作者 |
|------|------|---------|------|
| v1.0 | 2026-06-11 | 整合PRD与架构设计，发布正式SPEC | 产品/架构团队 |
| v1.1 | 2026-06-15 | 移除配置中心/消息总线/对象存储/时序数据库/K8s部署；补充Agent间进程通讯 | 产品/架构团队 |

---

## 目录

1. [引言](#1-引言)
2. [系统概述](#2-系统概述)
3. [系统架构](#3-系统架构)
4. [功能规格](#4-功能规格)
5. [Agent详细设计](#5-agent详细设计)
6. [接口规格](#6-接口规格)
7. [数据流设计](#7-数据流设计)
8. [非功能需求](#8-非功能需求)
9. [容错与熔断](#9-容错与熔断)
10. [审计与合规（二期）](#10-审计与合规二期)
11. [部署架构](#11-部署架构)
12. [Agent间进程通讯](#12-agent间进程通讯)
13. [附录](#13-附录)

---

## 1. 引言

### 1.1 文档目的

本文档是量化全栈平台（以下简称"平台"或"qstack"）的系统规格说明书（SPEC），整合产品需求定义（PRD）与上层架构设计，作为开发、测试、验收的统一依据。

### 1.2 适用范围

- **读者对象**: 开发工程师、测试工程师、DevOps、项目经理、量化研究员
- **覆盖范围**: 平台全部子系统（Agent层、服务层、基础设施层）及与外部系统（qtrader、行情网关）的集成

### 1.3 术语表

| 术语 | 定义 |
|------|------|
| Agent | 具备自主决策能力的AI智能体，负责特定领域的任务执行 |
| qtrader | 现有量化交易系统（C++/Rust/Java运行时） |
| Agent Bus | 基于ZeroMQ的Agent间消息总线，负责事件广播与任务分发，无需独立中间件进程 |

### 1.4 参考文档

- `qstqck_PRD.md` — 产品需求规格说明书 v1.0 (2026-05-14)
- qtrader 系统接口文档（外部系统）

---

## 2. 系统概述

### 2.1 项目背景

现有量化交易系统 `qtrader` 已稳定运行，核心流程为人工驱动：研究员研究并回测策略 → qtrader集成策略逻辑 → 每日盘前人工加载新参数 → 盘中执行交易 → 盘后人工导出记录 → 研究员分析迭代。

### 2.2 核心痛点

| 痛点 | 影响 | 根因 |
|------|------|------|
| 研究员每日重复工作 | 人力成本高，迭代周期长 | 策略研究、参数更新、盘后分析均依赖人工 |
| 盘中异常不能及时发现 | 风险暴露时间不可控 | 缺乏7×24自动化监控与告警 |
| 交易指令未能成交 | 策略行为与预期差异大 | 无成交监控与未成交原因分析反馈机制 |

### 2.3 项目目标

构建量化全栈平台，实现 **策略研究 → 自动部署 → 实盘执行 → 监控反馈 → 策略迭代** 的闭环飞轮，最大限度减少人工重复劳动，提升异常响应速度。

### 2.4 闭环飞轮

```
┌──────────────┐     Git PR      ┌──────────────┐
│  策略研究     │ ──────────────→ │  集成部署      │
│ (agent_      │                 │ (agent_      │
│  research)   │ ←──── 监控反馈 ────│  deploy)     │
└──────┬───────┘                 └──────┬───────┘
       ↑                                │
       │        异常触发研究任务         │
       │        (写入MEMORY.md)          │
       │                                │
┌──────┴───────┐                 ┌──────┴───────┐
│  监控反馈     │ ←─────────────│  参数存储      │
│ (agent_      │   参数/状态    │  (DB+NAS)     │
│  monitor)    │                │               │
└──────────────┘                └───────────────┘
```

### 2.5 设计原则

| 原则 | 说明 |
|------|------|
| **Agent决策，系统执行** | Agent只生成建议和代码，不直接操作交易接口 |
| **权限最小化** | 每个Agent只能访问其职责范围内的资源 |
| **产物化优先** | 所有输出写入文件系统/Git，不停留在对话上下文 |
| **闭环反馈** | 监控发现异常 → 写入记忆 → 触发研究 → 生成新策略 |
| **可审计** | 每个决策的完整思考链持久化存储（二期实现） |

---

## 3. 系统架构

### 3.1 系统分层

```
┌─────────────────────────────────────────────────────────────┐
│  Layer 4: 交互层                                              │
│  - Web UI / CLI / API                                       │
├─────────────────────────────────────────────────────────────┤
│  Layer 3: Agent层 (3+1架构)                                    │
│  ┌─────────────┐ ┌─────────────┐ ┌─────────────┐            │
│  │agent_research│ │ agent_deploy │ │ agent_monitor│            │
│  │   (按需)     │ │  (事件触发)   │ │   (常驻)      │            │
│  └─────────────┘ └─────────────┘ └─────────────┘            │
│  ┌─────────────────────────────────────────────┐            │
│  │         agent_supervisor (轻量常驻)            │            │
│  └─────────────────────────────────────────────┘            │
│                    ↕ Agent Bus (ZeroMQ)                   │
├─────────────────────────────────────────────────────────────┤
│  Layer 2: 服务层                                              │
│  - 数据服务 (行情/历史数据/基本面/宏观数据)                       │
│  - 回测引擎 (独立进程)                                         │
│  - 参数存储 (PostgreSQL + 共享NAS)                             │
├─────────────────────────────────────────────────────────────┤
│  Layer 1: 基础设施层                                          │
│  - 交易系统运行时 (qtrader C++/Rust/Java)                      │
│  - 行情网关 (CTP/易盛/飞马)                                    │
│  - 进程内缓存 (LRU Cache)                                    │
│  - 关系数据库 (PostgreSQL)                                    │
│  - 共享存储 (NAS)                                             │
└─────────────────────────────────────────────────────────────┘
```

### 3.2 Agent拓扑 (3+1架构)

```
                              用户 / 管理员
                          (Web UI / CLI / API)
                                   │
                                   ▼
                    ┌─────────────────────────────┐
                    │   agent_supervisor (轻量常驻) │
                    │  任务调度 │ 生命周期 │ 冲突仲裁 │
                    └───────────┬─────────┬─────────┘
                                │         │
              ┌─────────────────┘         └─────────────────┐
              ▼                     ▼                       ▼
    ┌────────────────┐    ┌────────────────┐    ┌────────────────┐
    │ agent_research │    │  agent_deploy  │    │ agent_monitor  │
    │   (按需启动)    │    │  (事件触发)     │    │  (7×24常驻)     │
    │ 输入: 研究任务  │    │ 输入: PR/MR    │    │ 输入: qtrader  │
    │ 输出: 策略代码  │    │ 输出: 部署配置  │    │ 输出: 告警/反馈 │
    │ 产物: Git PR   │    │ 产物: 配置下发  │    │ 产物: Memory   │
    └────────────────┘    └────────────────┘    └────────────────┘
                                │
                                ▼
                  ┌─────────────────────────┐
                  │      共享存储层          │
                  │  Git Repo / Memory /    │
                  │  PostgreSQL / NAS       │
                  └─────────────────────────┘
```

### 3.3 Agent状态机

#### 3.3.1 agent_research

```
    IDLE ──[收到研究任务]──► ANALYZING ──[数据就绪]──► BACKTESTING
     ▲                                                    │
     │                                                    ▼
  RETIRED ◄──[策略退役]── LIVE ◄──[PR合并]── REVIEWING ◄──┘
```

#### 3.3.2 agent_deploy

```
    IDLE ──[PR创建]──► REVIEWING ──[CI通过]──► PAPER_TRADING
                                             │
                                             ▼
    ROLLBACK ◄──[验证失败]── LIVE ◄──[模拟盘通过]──┘
```

#### 3.3.3 agent_monitor (常驻)

```
    MONITORING ──[异常检测]──► ANALYZING ──[确认异常]──► ALERTING
         ▲                                              │
         └────────────────[恢复]────────────────────────┘
```

---

## 4. 功能规格

### 4.1 策略研究与回测模块 (FR-001 ~ FR-020)

#### 4.1.1 研究任务输入 (FR-001)

| 输入类型 | 示例 | 触发方式 |
|---------|------|---------|
| 用户指令 | "研究螺纹钢季节性规律，结合宏观数据及行情数据，开发一条策略" | 人工输入 |
| 自动触发 | 监控Agent检测到实盘/回测偏差持续扩大 | 事件触发 |
| 定时任务 | 每月1日自动扫描全市场品种，寻找新机会 | Cron调度 |
| 资讯驱动 | 自动收集资讯、行情、研报，识别交易机会 | 事件驱动 |

#### 4.1.2 数据采集 (FR-002 ~ FR-006)

| ID | 数据类型 | 来源 | 频率 | 用途 |
|----|---------|------|------|------|
| FR-002 | 行情数据 | CTP/行情网关 | Tick/分钟/日 | 策略信号生成 |
| FR-003 | 历史数据 | 内部数据服务 | 日/周/月 | 回测、统计分析 |
| FR-004 | 基本面数据 | 交易所/第三方 | 日/周 | 策略因子 |
| FR-005 | 宏观数据 | Wind/Choice/爬虫 | 月/季 | 宏观策略 |
| FR-006 | 资讯/研报 | 财经网站/研报平台 | 实时/日 | 自动策略生成 |

#### 4.1.3 分析与策略开发 (FR-007 ~ FR-011)

| ID | 功能 | 描述 | 输出 |
|----|------|------|------|
| FR-007 | 季节性分析 | 计算品种月度收益率分布，检验统计显著性 | 热力图 + 统计报告 |
| FR-008 | 因子挖掘 | IC/IR分析、相关性矩阵、因子有效性检验 | 因子评分表 |
| FR-009 | 策略编写 | 生成Python策略代码（兼容qtrader接口） | strategy.py |
| FR-010 | 参数优化 | 网格搜索/遗传算法/贝叶斯优化寻优 | 最优参数 + 敏感性分析 |
| FR-011 | 回测验证 | 执行回测，计算夏普、回撤、胜率等指标 | 回测报告 |

#### 4.1.4 产物规范 (FR-012)

策略产物必须包含以下文件，结构如下：

```
strategies/{strategy_name}/
├── strategy.py          # 策略代码（兼容qtrader接口）
├── params.yaml          # 参数文件（见下方规范）
└── README.md            # 策略说明

artifacts/backtest/{name}/{timestamp}/
├── report.html          # 回测报告
├── equity_curve.csv     # 资金曲线
├── trades.csv           # 交易记录
└── plots/               # 图表目录
```

**params.yaml 规范**:

```yaml
strategy:
  name: "rb_seasonal_v1"
  version: "1.0.0"
  author: "agent_research"
  created_at: "2026-05-14T15:48:00+08:00"
  status: "research"  # research / review / live / retired

parameters:
  long_months: [4, 5, 6]
  short_months: [1, 2, 12]
  position_pct: 0.15
  stop_loss_pct: 0.03
  take_profit_pct: 0.05

backtest:
  period: "2020-01-01 ~ 2025-01-01"
  initial_capital: 1000000
  commission: 0.0001
  slippage: 0.0002
  metrics:
    sharpe: 1.24
    max_drawdown: 0.08
    win_rate: 0.58
    profit_factor: 1.35

risk_check:
  margin_usage_max: 0.45
  single_position_max: 0.15
  daily_loss_limit: 0.02
  passed: true
```

#### 4.1.5 产物提交流程 (FR-013 ~ FR-015)

| ID | 步骤 | 描述 |
|----|------|------|
| FR-013 | 代码提交 | 自动创建Git分支 `feat/{strategy_name}`，提交策略代码与参数 |
| FR-014 | PR创建 | 自动创建Pull Request，包含回测报告链接与关键指标摘要 |
| FR-015 | 状态通知 | 写入共享状态存储，通知supervisor有新策略待审查 |

---

### 4.2 策略集成与部署模块 (FR-016 ~ FR-030)

#### 4.2.1 代码审查 (FR-016)

| 检查项 | 工具 | 通过标准 |
|--------|------|---------|
| 静态分析 | bandit / semgrep | 无高危漏洞 |
| 安全扫描 | 自定义规则 | 无禁止导入、无网络请求 |
| 风格检查 | black / flake8 | 符合PEP8 |
| 接口兼容 | 单元测试 | 通过qtrader接口测试 |

#### 4.2.2 部署流程 (FR-017 ~ FR-020)

```
┌─────────┐    提交PR     ┌─────────┐   CI通过    ┌─────────┐
│ 代码审查 │ ────────────→ │ 模拟仓  │ ─────────→ │ 实盘    │
│ (review)│               │ (paper) │            │ (live)  │
└─────────┘               └────┬────┘            └────┬────┘
     ↑                         │                      │
     └──── 人工拒绝 ────────────┘                      │
                              │                      │
                              └──── 模拟失败 ────────┘
                                   (回退到review)
```

| ID | 阶段 | 说明 |
|----|------|------|
| FR-017 | CODE_REVIEW | 静态分析 + 安全扫描 + 单元测试 |
| FR-018 | PAPER_TRADE | 模拟盘验证（默认3个交易日） |
| FR-019 | LIVE | 实盘部署，启用参数热更 |
| FR-020 | ROLLBACK | 验证失败或人工拒绝时回退到REVIEW状态 |

#### 4.2.3 参数热更 (FR-021 ~ FR-023)

| 更新类型 | 审批规则 | 示例 |
|---------|---------|------|
| 自动审批 | 仓位变动 <2%，止损变动 <0.5%，仅启停开关 | position_pct 0.15→0.13 |
| 人工审批 | 任何字段变动 >10%，策略逻辑变更 | 修改交易规则 |
| 禁止修改 | API密钥、账户ID、最大杠杆 | — |

**参数热更审批规则引擎**:

```python
class ParameterUpdatePolicy:
    """参数更新审批策略"""

    AUTO_APPROVE_RULES = [
        # 仓位变动 < 2%
        lambda old, new: abs(new.get('position_pct', 0) - old.get('position_pct', 0)) < 0.02,
        # 止损变动 < 0.5%
        lambda old, new: abs(new.get('stop_loss_pct', 0) - old.get('stop_loss_pct', 0)) < 0.005,
        # 启停开关
        lambda old, new: set(new.keys()) == {'enabled'},
    ]

    MANUAL_APPROVE_RULES = [
        # 任何字段变动 > 10%
        lambda old, new: any(
            abs(new.get(k, 0) - old.get(k, 0)) / old.get(k, 1) > 0.10
            for k in set(old) & set(new)
        ),
        # 策略逻辑变更（新增/删除字段）
        lambda old, new: set(old.keys()) != set(new.keys()),
    ]

    FORBIDDEN_KEYS = ['api_key', 'account_id', 'max_leverage', 'broker_code']
```

#### 4.2.4 参数存储要求 (FR-024 ~ FR-026)

| ID | 要求 | 说明 |
|----|------|------|
| FR-024 | 原子切换 | 参数更新必须原子生效，不允许半中间状态 |
| FR-025 | 版本备份 | 每次变更保留旧版本，支持秒级回滚 |
| FR-026 | 变更日志 | 所有参数变更持久化记录，包含变更前后值、变更人、变更原因 |

> 参数当前存储于 PostgreSQL，策略代码与回测产物存储于共享 NAS。后续可按需迁移至专用配置中心。

---

### 4.3 监控与反馈模块 (FR-027 ~ FR-050)

#### 4.3.1 实时监控指标 (FR-027 ~ FR-031)

| ID | 指标类别 | 具体指标 | 采集周期 | 异常阈值 | 触发动作 |
|----|---------|---------|---------|---------|---------|
| FR-027 | 收益类 | 日收益、累计收益、年化收益 | 实时 | 日收益 < -2% | 告警 + 记录 |
| FR-028 | 风险类 | 最大回撤、VaR、保证金占用率 | 实时 | 回撤 > 15% 或 保证金 > 60% | 紧急告警 + 建议降仓 |
| FR-029 | 质量类 | 实盘/回测偏差、胜率、盈亏比 | 日终 | 偏差连续5日 > 1% | 触发研究任务 |
| FR-030 | 执行类 | 滑点、成交率、撤单率 | 日终 | 滑点 > 回测假设2倍 | 记录 + 提示优化 |
| FR-031 | 系统类 | 行情延迟、订单响应时间、内存使用 | 5分钟 | 行情延迟 > 500ms | 技术告警 |

#### 4.3.2 成交监控 (FR-032 ~ FR-036)

| ID | 功能 | 描述 |
|----|------|------|
| FR-032 | 指令追踪 | 记录每笔交易指令从生成到报单的全链路 |
| FR-033 | 成交状态监控 | 实时监控每笔指令的成交状态（全部成交/部分成交/未成交/已撤单） |
| FR-034 | 未成交分析 | 分析未成交原因：价格偏离、流动性不足、报单超时、系统异常 |
| FR-035 | 成交偏差报告 | 对比策略预期成交 vs 实际成交，计算偏差 |
| FR-036 | 自动重报建议 | 对未成交指令，生成调整建议（修改价格、拆分报单、延迟报单） |

#### 4.3.3 日终报告 (FR-037)

日终报告在收盘后30分钟内自动生成，包含以下章节：

1. **账户概览**: 总资产、当日盈亏、保证金占用、可用资金
2. **策略表现**: 各策略当日收益、累计收益、回撤、状态
3. **成交分析**: 总指令数、成交率、未成交原因分类与建议
4. **风险指标**: VaR、最大回撤(20日)、实盘回测偏差
5. **异常事件**: 当日异常汇总
6. **明日关注**: 基于宏观事件和持仓的策略风险提示
7. **反馈记录**: 写入MEMORY.md条目数、触发研究任务数

#### 4.3.4 反馈触发规则 (FR-038 ~ FR-042)

| ID | 规则名称 | 条件 | 动作 | 冷却期 |
|----|---------|------|------|--------|
| FR-038 | 实盘/回测偏差 | 偏差连续5日 > 1% | 更新记忆 + 创建研究任务 + 建议降仓30% | 7天 |
| FR-039 | 最大回撤突破 | 回撤 > 15% | 紧急告警 + 更新记忆 + 创建P0研究任务 | 无 |
| FR-040 | 胜率持续下降 | 10日胜率低于预期10% | 更新记忆 + 创建P2研究任务 | 7天 |
| FR-041 | 市场机制变化 | 趋势→震荡 或 震荡→趋势 | 更新记忆 + 创建P1研究任务 | 3天 |
| FR-042 | 成交率异常 | 成交率连续3日 < 80% | 记录 + 提示优化报单策略 | 3天 |

---

### 4.4 监管审计模块 (FR-043 ~ FR-050) **[二期]**

#### 4.4.1 审计职责 (FR-043)

- 只读访问所有Agent的状态、日志、决策记录
- 检测Agent间的异常协作模式
- 生成审计报告（周/月）
- 发现权限越界、安全漏洞
- **无权执行任何操作**

#### 4.4.2 审计维度 (FR-044 ~ FR-050)

| ID | 维度 | 检查内容 | 频率 |
|----|------|---------|------|
| FR-044 | 权限合规 | Agent是否越权访问？权限配置是否被篡改？ | 每日 |
| FR-045 | 决策质量 | research的sharpe预测 vs 实盘表现偏差 | 每周 |
| FR-046 | 部署安全 | deploy的参数更新是否经过审批？是否有绕过？ | 每日 |
| FR-047 | 监控有效性 | monitor的告警是否及时？误报率？漏报率？ | 每周 |
| FR-048 | 闭环完整性 | 监控反馈 → 研究任务的转化率？平均响应时间？ | 每月 |
| FR-049 | Token效率 | 各Agent的Token消耗趋势？是否存在浪费？ | 每周 |
| FR-050 | 数据完整性 | 审计日志是否完整？是否存在篡改痕迹？ | 每日 |

---

## 5. Agent详细设计

### 5.1 agent_research

#### 5.1.1 职责边界

| 范畴 | 负责 | 不负责 |
|------|------|--------|
| **数据** | 读取行情/基本面/宏观数据 | 修改原始数据 |
| **计算** | 调用回测引擎、因子分析 | 直接执行交易 |
| **产出** | 生成策略代码 + 参数文件 + 回测报告 | 修改生产配置 |
| **提交** | 创建Git PR | 合并到主分支 |

#### 5.1.2 内部工作流

```
┌─────────────┐    ┌─────────────┐    ┌─────────────┐    ┌─────────────┐
│  1.任务解析  │───►│  2.数据获取  │───►│  3.分析计算  │───►│  4.策略生成  │
└─────────────┘    └─────────────┘    └─────────────┘    └─────────────┘
      │                  │                  │                  │
      ▼                  ▼                  ▼                  ▼
  解析任务类型      调用数据服务        调用回测引擎       生成Python代码
  提取关键参数      校验数据完整性      执行参数优化       参数+回测报告
```

#### 5.1.3 与回测引擎的集成接口

```python
class ResearchToBacktestAPI:
    """Agent_research 通过此API与回测引擎交互"""

    # 数据准备阶段
    def request_data(
        self,
        symbols: list[str],
        start: datetime,
        end: datetime,
        freq: str,           # 'tick' | '1min' | '5min' | '1d'
        fields: list[str],   # ['open','high','low','close','volume']
        adjustments: bool = True
    ) -> DataRequestTicket:
        """请求历史数据，返回取数凭证"""

    def check_data_status(self, ticket: DataRequestTicket) -> DataStatus:
        """轮询数据准备状态"""

    # 回测执行阶段
    def submit_backtest(
        self,
        strategy_code: str,
        params: dict,
        data_ticket: DataRequestTicket,
        config: BacktestConfig
    ) -> BacktestJobID:
        """提交回测任务到引擎"""

    def get_backtest_result(self, job_id: BacktestJobID) -> BacktestResult:
        """获取回测结果，包含资金曲线、交易记录、指标等"""

    # 参数优化阶段
    def submit_optimization(
        self,
        strategy_code: str,
        param_space: dict,        # 参数搜索空间
        method: str,              # 'grid' | 'genetic' | 'bayesian'
        objective: str,           # 'sharpe' | 'calmar' | 'custom'
        constraints: dict
    ) -> OptimizeJobID:
        """提交参数优化任务"""

    def get_optimization_result(self, job_id: OptimizeJobID) -> OptimizeResult:
        """获取优化结果，包含最优参数+敏感性分析"""
```

---

### 5.2 agent_deploy

#### 5.2.1 职责边界

| 范畴 | 负责 | 不负责 |
|------|------|--------|
| **代码** | 审查策略代码安全性 | 修改策略逻辑 |
| **配置** | 管理参数热更通道 | 决定策略是否有效 |
| **部署** | 控制部署流程（review→paper→live） | 直接连接交易网关 |
| **回滚** | 执行配置回滚 | 修改交易记录 |

#### 5.2.2 部署流水线状态机

```
                           PR Created
                               │
                               ▼
                    ┌─────────────────┐
                    │  1. CODE_REVIEW  │
                    │  静态分析+安全扫描 │
                    └────────┬────────┘
                             │ 通过
                             ▼
                    ┌─────────────────┐
                    │  2. PAPER_TRADE  │
                    │  模拟盘验证(3日)  │
                    └────────┬────────┘
              ┌──────────────┼──────────────┐
              │ 验证通过      │ 验证失败      │ 人工拒绝
              ▼              ▼              ▼
        ┌─────────┐   ┌─────────┐    ┌─────────┐
        │  3.LIVE  │   │ 退回REVIEW│    │ 关闭PR  │
        │ 实盘部署  │   └─────────┘    └─────────┘
        └────┬────┘
             │
    ┌────────┼────────┐
    ▼        ▼        ▼
 热更参数   版本切换   紧急回滚
```

#### 5.2.3 与qtrader的集成接口

```python
class DeployToTraderAPI:
    """agent_deploy 通过参数存储(DB/NAS)与qtrader交互"""

    # 策略注册
    def register_strategy(
        self,
        strategy_id: str,
        strategy_code_path: str,
        params: dict,
        mode: str                   # 'paper' | 'live'
    ) -> RegistrationResult:
        """向qtrader注册新策略：写入DB + 通知qtrader加载"""

    # 参数热更
    def update_parameters(
        self,
        strategy_handle: str,
        params_delta: dict,
        update_type: str            # 'auto' | 'manual' | 'emergency'
    ) -> UpdateResult:
        """参数热更：校验 → 写入DB → 通过Agent Bus通知qtrader → 原子切换 → 记录日志"""

    # 策略启停
    def control_strategy(
        self,
        strategy_handle: str,
        action: str,                # 'start' | 'pause' | 'resume' | 'stop'
        reason: str
    ) -> ControlResult:
        """控制策略运行状态"""

    # 版本管理
    def rollback_parameters(
        self,
        strategy_handle: str,
        version: str
    ) -> RollbackResult:
        """紧急回滚到指定版本"""

    # 状态查询
    def get_strategy_status(self, strategy_handle: str) -> StrategyStatus:
        """查询策略实时状态：运行状态、当前参数、持仓、当日盈亏"""
```

---

### 5.3 agent_monitor

#### 5.3.1 职责边界

| 范畴 | 负责 | 不负责 |
|------|------|--------|
| **采集** | 收集qtrader上报的所有数据 | 修改qtrader配置 |
| **计算** | 实时计算风险指标、偏差检测 | 直接平仓或改单 |
| **告警** | 生成告警、建议、触发研究任务 | 跳过审批直接操作 |
| **记忆** | 写入异常记忆到MEMORY.md | 删除历史记录 |

#### 5.3.2 数据采集架构

```
qtrader 运行时
     │
     │ 上报通道（ZeroMQ PUB/SUB / REST）
     ▼
┌─────────────────────────────────────────────────────────────┐
│                    Agent Bus (ZeroMQ PUB/SUB)               │
│  channel: qtrader_positions     # 持仓实时上报               │
│  channel: qtrader_orders        # 订单全生命周期              │
│  channel: qtrader_trades        # 成交回报                    │
│  channel: qtrader_risk          # 风险指标（1秒级）            │
│  channel: qtrader_heartbeat     # 心跳（5秒）                 │
│  channel: qtrader_exceptions    # 异常事件                    │
└─────────────────────────────────────────────────────────────┘
     │
     ▼
┌─────────────────────────────────────────────────────────────┐
│                    agent_monitor                              │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐         │
│  │  实时计算层  │  │  批量计算层  │  │  报告生成层  │         │
│  │  (流处理)    │  │  (日终)      │  │  (定时)      │         │
│  │             │  │             │  │             │         │
│  │ 收益/回撤    │  │ 绩效归因     │  │ 日终报告     │         │
│  │ 保证金监控   │  │ 实盘回测偏差  │  │ 异常汇总     │         │
│  │ 行情延迟     │  │ 成交质量分析  │  │ 明日关注     │         │
│  └─────────────┘  └─────────────┘  └─────────────┘         │
└─────────────────────────────────────────────────────────────┘
```

#### 5.3.3 实时监控计算流

```python
class MonitoringEngine:
    """监控引擎：流式处理qtrader上报数据"""

    def __init__(self):
        self.state = GlobalState()
        self.rules = RuleEngine()
        self.alerter = AlertManager()
        self.memory = MemoryWriter()

    async def on_position_update(self, msg: PositionMessage):
        """持仓更新处理"""
        self.state.update_position(msg.strategy, msg.symbol, msg)
        alerts = self.rules.check_position_rules(self.state)
        for alert in alerts:
            if alert.severity == 'CRITICAL':
                await self.handle_critical_alert(alert)
            elif alert.severity == 'WARNING':
                await self.handle_warning_alert(alert)

    async def on_order_update(self, msg: OrderMessage):
        """订单状态更新处理"""
        self.state.track_order(msg)
        if msg.status == 'UNFILLED' and msg.elapsed_ms > 30000:
            alert = Alert(
                type='UNFILLED_ORDER',
                strategy=msg.strategy,
                symbol=msg.symbol,
                suggestion=generate_unfill_suggestion(msg)
            )
            await self.alerter.send(alert)

    async def on_risk_heartbeat(self, msg: RiskMessage):
        """风险指标心跳处理（1秒级）"""
        self.state.update_risk(msg)
        if msg.var_95 > self.state.daily_loss_limit:
            await self.handle_critical_alert(Alert(
                type='VAR_BREACH',
                message=f"VaR(95%) {msg.var_95:.2f} 超过日损限额",
                action='SUGGEST_REDUCE_POSITION'
            ))

    async def scheduled_checks(self):
        """定时检查（每5分钟）"""
        while True:
            await asyncio.sleep(300)
            # 行情延迟检查
            for gateway in self.state.gateways:
                latency = gateway.last_tick_latency_ms
                if latency > 500:
                    await self.alerter.send(Alert(
                        type='HIGH_LATENCY',
                        gateway=gateway.name,
                        latency_ms=latency
                    ))
            # 心跳超时检查
            for strategy in self.state.strategies:
                if strategy.heartbeat_age > 30:
                    await self.handle_critical_alert(Alert(
                        type='HEARTBEAT_TIMEOUT',
                        strategy=strategy.name
                    ))
```

#### 5.3.4 反馈触发规则引擎

```python
class FeedbackTriggerEngine:
    """监控反馈触发规则：输出Memory条目 + 研究任务 + 告警"""

    RULES = [
        FeedbackRule(
            name='live_vs_backtest_deviation',
            condition=lambda state: (
                state.live_bt_deviation_consecutive_days >= 5
                and abs(state.live_bt_deviation) > 0.01
            ),
            actions=[
                Action.WRITE_MEMORY(content="...", tags=['anomaly', 'model_decay']),
                Action.CREATE_RESEARCH_TASK(priority='P1', prompt="..."),
                Action.SUGGEST_POSITION_ADJUST(strategy='{strategy}', adjustment='reduce_30pct')
            ],
            cooldown_days=7
        ),
        FeedbackRule(
            name='max_drawdown_breach',
            condition=lambda state: state.current_drawdown > 0.15,
            actions=[
                Action.SEND_CRITICAL_ALERT(channels=['sms', 'phone', 'email']),
                Action.WRITE_MEMORY(content="...", tags=['risk', 'drawdown']),
                Action.CREATE_RESEARCH_TASK(priority='P0', prompt="..."),
                Action.SUGGEST_EMERGENCY_HALT(strategy='{strategy}')
            ],
            cooldown_days=0
        ),
        # ... 更多规则见FR-038 ~ FR-042
    ]
```

#### 5.3.5 日终报告生成流程

```
日终（收盘后15:30触发）
    │
    ▼
┌─────────────────────────────────────────────────────────────┐
│ 1. 数据汇总                                                  │
│    - 从状态存储拉取当日全部持仓、订单、成交、收益数据          │
│    - 按策略分组聚合                                           │
└─────────────────────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────────────────────┐
│ 2. 指标计算                                                  │
│    - 各策略日收益、累计收益、回撤                             │
│    - 账户总体：总资产、保证金占用、可用资金                    │
│    - 成交分析：总指令数、成交率、未成交原因分类                 │
│    - 风险指标：VaR、最大回撤(20日)、实盘回测偏差               │
│    - 执行质量：平均滑点、撤单率                                │
└─────────────────────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────────────────────┐
│ 3. 异常检测                                                  │
│    - 遍历所有FeedbackRule，检查触发条件                        │
│    - 生成异常事件列表                                         │
│    - 触发对应Action（写Memory、创建研究任务等）                │
└─────────────────────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────────────────────┐
│ 4. 报告渲染                                                  │
│    - Markdown模板填充                                         │
│    - 嵌入图表（收益曲线、回撤图、成交分布）                     │
│    - 输出：reports/daily/{date}_daily_report.md              │
│    - 同时推送：Web UI / 邮件 / 企业微信                       │
└─────────────────────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────────────────────┐
│ 5. 记忆写入                                                  │
│    - 将关键发现写入 MEMORY.md                                 │
│    - 格式：日期、策略、发现、建议、状态                        │
└─────────────────────────────────────────────────────────────┘
```

---

### 5.4 agent_supervisor

#### 5.4.1 核心职责

supervisor 是系统的"神经中枢"，但不参与具体业务计算：

1. **任务调度器**: 接收外部指令，决定由哪个Agent处理，管理任务队列和优先级
2. **生命周期管理**: 启动/停止其他Agent进程，监控Agent健康状态，崩溃时自动重启或熔断
3. **冲突仲裁**: 如 deploy agent 想降仓而 research agent 想加仓时裁决；多策略请求同一品种最大仓位时分配
4. **全局状态维护**: 维护系统级状态机，提供跨Agent状态查询接口
5. **人工审批路由**: 需要人工审批的事项推送给管理员，收集审批结果下发给对应Agent

#### 5.4.2 仲裁决策示例

```python
class SupervisorArbitration:
    """supervisor 仲裁逻辑"""

    def resolve_position_conflict(self, requests: list[PositionRequest]) -> Decision:
        """多个策略请求同一品种的仓位冲突"""
        symbol = requests[0].symbol
        total_requested = sum(r.position for r in requests)
        max_allowed = self.get_symbol_limit(symbol)

        if total_requested <= max_allowed:
            return Decision.APPROVE_ALL()

        # 超额分配：按策略优先级和最近表现加权
        weights = []
        for r in requests:
            strategy = self.get_strategy(r.strategy_id)
            weight = (
                strategy.priority * 0.4 +
                strategy.recent_sharpe * 0.3 +
                strategy.historical_trust * 0.3
            )
            weights.append(weight)

        allocations = proportional_allocate(requests, weights, max_allowed)
        return Decision.PARTIAL_APPROVE(allocations=allocations)

    def resolve_emergency_vs_research(self, emergency: Alert, research_task: Task) -> Decision:
        """紧急情况 vs 研究任务的资源竞争"""
        priority_map = {
            'EMERGENCY_HALT': 100,
            'MANUAL_COMMAND': 90,
            'MONITOR_FEEDBACK': 70,
            'SCHEDULED_RESEARCH': 50,
            'EXPLORATORY': 30,
        }
        # supervisor 暂停低优先级任务，释放资源给高优先级
```

---

## 6. 接口规格

### 6.1 内部接口 (Agent间)

| 接口 | 调用方 | 提供方 | 协议 | 用途 |
|------|--------|--------|------|------|
| `submit_research_task()` | supervisor | research | Agent Bus | 下发研究任务 |
| `submit_deploy_task()` | supervisor | deploy | Agent Bus | 下发部署任务 |
| `report_alert()` | monitor | supervisor | Agent Bus | 上报异常 |
| `request_arbitration()` | any Agent | supervisor | Agent Bus | 请求冲突仲裁 |
| `get_system_state()` | any Agent | supervisor | REST | 查询全局状态 |

### 6.2 回测引擎服务 API

回测引擎部署为独立微服务（FastAPI/gRPC），供 research agent 调用。

```python
class BacktestEngineService:

    @app.post("/api/v1/backtest/submit")
    async def submit_backtest(request: BacktestRequest) -> JobResponse:
        """
        Request:
        {
            "strategy_code": "base64编码的策略代码",
            "params": {"position_pct": 0.15, ...},
            "data_config": {
                "symbols": ["RB.SHF"],
                "start": "2020-01-01",
                "end": "2025-01-01",
                "freq": "1d"
            },
            "execution_config": {
                "initial_capital": 1000000,
                "commission": 0.0001,
                "slippage": 0.0002,
                "matching_mode": "bar"  # bar | tick
            }
        }
        Response: {"job_id": "bt_20260610_xxx", "status": "queued"}
        """

    @app.get("/api/v1/backtest/{job_id}/status")
    async def get_job_status(job_id: str) -> JobStatus:
        """状态：queued | running | completed | failed"""

    @app.get("/api/v1/backtest/{job_id}/result")
    async def get_job_result(job_id: str) -> BacktestResult:
        """返回metrics、equity_curve、trades、daily_pnl、report_url"""

    @app.post("/api/v1/optimize/submit")
    async def submit_optimization(request: OptimizeRequest) -> JobResponse:
        """提交参数优化任务"""

    @app.get("/api/v1/optimize/{job_id}/progress")
    async def get_optimization_progress(job_id: str) -> OptimizeProgress:
        """获取优化进度（长耗时任务）"""
```

### 6.3 策略接口 (回测/实盘共用)

**关键设计原则**: 回测和实盘共用同一套策略接口，确保"回测能跑通的代码，实盘直接可用"。

```python
class StrategyInterface(ABC):
    """qtrader 兼容的策略接口"""

    @abstractmethod
    def on_init(self, ctx: Context):
        """策略初始化：注册指标、设置参数"""
        pass

    @abstractmethod
    def on_bar(self, ctx: Context, bar: Bar):
        """K线更新回调"""
        pass

    @abstractmethod
    def on_tick(self, ctx: Context, tick: Tick):
        """Tick更新回调（可选）"""
        pass

    @abstractmethod
    def on_order(self, ctx: Context, order: Order):
        """订单状态更新回调"""
        pass

    @abstractmethod
    def on_trade(self, ctx: Context, trade: Trade):
        """成交回报回调"""
        pass

    @abstractmethod
    def on_timer(self, ctx: Context):
        """定时器回调"""
        pass

# Context 统一API：
# - ctx.buy/sell/short/cover    # 下单
# - ctx.get_position(symbol)    # 查询持仓
# - ctx.get_account()           # 查询账户
# - ctx.get_history_bars()      # 获取历史K线
# - ctx.set_timer()             # 设置定时器
# - ctx.log()                   # 日志记录
```

### 6.4 qtrader 集成接口

| 接口 | 调用方 | 协议 | 方向 | 说明 |
|------|--------|------|------|------|
| `PUT /params/strategies/{id}` | deploy | REST → DB | 平台→qtrader | 参数热更（写入DB + 通知加载） |
| `GET /status/strategies/{id}` | deploy | REST | 平台→qtrader | 状态查询 |
| `POST /control/{id}/{action}` | deploy | REST | 平台→qtrader | 策略启停控制 |
| `Agent Bus: qtrader.positions` | monitor | ZeroMQ PUB/SUB | qtrader→平台 | 持仓实时上报 |
| `Agent Bus: qtrader.orders` | monitor | ZeroMQ PUB/SUB | qtrader→平台 | 订单全生命周期 |
| `Agent Bus: qtrader.trades` | monitor | ZeroMQ PUB/SUB | qtrader→平台 | 成交回报 |
| `Agent Bus: qtrader.risk` | monitor | ZeroMQ PUB/SUB | qtrader→平台 | 风险指标（1秒级） |
| `POST /daily_summary` | monitor | REST | qtrader→平台 | 日终汇总 |

### 6.5 数据服务接口

| 接口 | 功能 |
|------|------|
| `get_futures_data()` | 获取期货历史数据 |
| `get_factor_data()` | 获取因子数据 |
| `get_contract_info()` | 查询合约规则 |
| `get_macro_data()` | 获取宏观数据 |
| `get_news_data()` | 获取资讯数据 |

---

## 7. 数据流设计

### 7.1 下行数据流（平台 → qtrader）

```
agent_deploy
     │
     │ 1. 写入策略代码到共享NAS
     │    NAS: /strategies/{name}/strategy.py
     │
     │ 2. 写入参数到PostgreSQL
     │    UPDATE strategy_params SET params=new WHERE id={name}
     │
     │ 3. 通过Agent Bus通知qtrader
     │    PUBLISH qtrader.config_update → {strategy_id, action: 'reload'}
     │
     ▼
qtrader 收到通知
     │
     │ 4. 从NAS加载策略代码
     │    importlib.load_module()
     │
     │ 5. 从DB读取新参数（原子切换）
     │    旧参数备份 → 新参数生效 → 旧参数保留（用于回滚）
     ▼
策略开始运行
```

### 7.2 上行数据流（qtrader → 平台）

**实时上报**（高频、低延迟）：

```
qtrader ──► ZeroMQ PUB socket (qtrader_raw)
     │
     │ 消息格式（JSON）：
     │ {
     │   "timestamp_ns": 1718000000000000000,  // 纳秒级时间戳
     │   "msg_type": "position|order|trade|risk|heartbeat",
     │   "strategy_id": "rb_seasonal_v1",
     │   "payload": {...}
     │ }
     ▼
Agent Bus (ZeroMQ SUB) → agent_monitor 监听
     │
     │ 实时处理：更新内存状态 → 触发规则检查 → 生成告警
     ▼
写入 PostgreSQL 用于历史查询
```

**日终汇总**（收盘后）：

```
qtrader ──► REST API POST /api/v1/daily_summary
     │
     │ 包含：当日所有成交明细、持仓快照、资金变动、手续费汇总
     ▼
平台存储到 PostgreSQL
```

### 7.3 参数热更的通知机制

```python
class ParamHotReload:
    """qtrader 内部的参数热更模块"""

    def __init__(self, db_client, agent_bus, strategy_manager):
        self.db = db_client
        self.bus = agent_bus
        self.manager = strategy_manager

    async def start_listening(self):
        """监听Agent Bus上的参数更新通知"""
        async for message in self.bus.subscribe('qtrader.config_update'):
            await self.handle_config_update(message)

    async def handle_config_update(self, message):
        strategy_id = message['strategy_id']
        new_params = await self.db.load_params(strategy_id)

        # 1. 校验新参数
        validation = self.validate_params(strategy_id, new_params)
        if not validation.ok:
            logger.error(f"参数校验失败: {validation.errors}")
            return

        # 2. 风险检查
        risk_check = self.risk_check_params(strategy_id, new_params)
        if not risk_check.ok:
            logger.warning(f"风险检查未通过: {risk_check.reason}")

        # 3. 原子切换
        old_params = self.manager.get_params(strategy_id)
        self.manager.backup_params(strategy_id, old_params)
        self.manager.update_params(strategy_id, new_params)

        # 4. 记录变更日志
        await self.log_parameter_change(
            strategy_id=strategy_id,
            old_params=old_params,
            new_params=new_params,
            source=message.get('source')
        )

        # 5. 通过Agent Bus上报变更确认
        await self.bus.publish('qtrader.config_ack', {
            'strategy_id': strategy_id,
            'status': 'applied',
            'params_version': new_params.get('version')
        })
```

---

## 8. 非功能需求

### 8.1 性能需求

| 指标 | 要求 | 优先级 |
|------|------|--------|
| 行情延迟 | < 100ms（从网关到策略） | P0 |
| 监控采集周期 | 5分钟 | P0 |
| 异常告警延迟 | < 1分钟 | P0 |
| 日终报告生成 | 收盘后30分钟内 | P1 |
| 策略研究任务 | 30分钟内完成 | P1 |
| 参数热更生效 | < 1秒 | P0 |

### 8.2 可用性需求

| 指标 | 要求 | 优先级 |
|------|------|--------|
| 交易系统可用性 | 99.9%（交易时段） | P0 |
| 监控系统可用性 | 99.5%（7×24） | P0 |
| 数据服务可用性 | 99.9% | P0 |
| 回测引擎可用性 | 99.0% | P1 |

### 8.3 安全需求

| 需求 | 措施 | 优先级 |
|------|------|--------|
| Agent权限隔离 | 每个Agent独立权限矩阵，最小权限原则 | P0 |
| 代码安全 | 静态分析(bandit/semgrep) + 沙箱执行 + 禁止网络请求 | P0 |
| 交易隔离 | Agent不直接操作交易接口，通过参数存储(DB)传递参数 | P0 |
| 审计追踪 | 所有决策完整思考链持久化，WAL + 数字签名 | P1（二期） |
| 参数变更审批 | 自动/人工/禁止三级审批策略 | P0 |
| 数据加密 | 敏感配置 PostgreSQL 加密存储 + NAS 权限控制 | P1 |

---

## 9. 容错与熔断

### 9.1 Agent级容错

#### 9.1.1 心跳超时检测

| Agent类型 | 超时阈值 | 处理方式 |
|-----------|---------|---------|
| agent_monitor | 30秒 | 系统盲飞，降级为人工监控，尝试重启 |
| agent_deploy | 30秒 | 暂停所有部署操作，进入maintenance模式，尝试重启 |
| agent_research | 30秒 | 取消当前任务，释放资源，尝试重启 |
| agent_supervisor | 30秒 | 所有Agent自主运行，等待supervisor恢复 |

#### 9.1.2 任务重试机制

```python
MAX_RETRIES = 3
RETRY_BACKOFF = [1, 5, 15]  # 秒，指数退避
```

#### 9.1.3 熔断器 (Circuit Breaker)

```python
class CircuitBreaker:
    """防止故障级联"""
    FAILURE_THRESHOLD = 5      # 5次失败触发熔断
    RECOVERY_TIMEOUT = 60      # 60秒后尝试恢复
    HALF_OPEN_MAX_CALLS = 3    # 半开状态最多3次试探

    # 状态: CLOSED(正常) → OPEN(熔断) → HALF_OPEN(试探) → CLOSED
```

### 9.2 qtrader联动容错

| 异常场景 | 处理流程 |
|---------|---------|
| qtrader连接断开 | 记录断开时间 → 启动应急监控模式 → 通知supervisor(CRITICAL) → 指数退避重连(最多10次) → 人工介入 |
| 订单被拒绝 | 记录 + 通知monitor分析原因 |
| 网关断开 | 切换备用网关 |
| 保证金不足 | 紧急告警 + 建议平仓 |

---

## 10. 审计与合规（二期）

> **说明**：本章内容为二期规划，本期不实现。本期仅保留基础日志写入，不做审计维度查询、数字签名、篡改检测等高级功能。

### 10.1 审计日志规范

所有Agent操作必须记录审计日志，存储采用 WAL（Write-Ahead Log）+ 定期归档到 PostgreSQL。

```python
class AuditLogger:
    async def log(self, event: AuditEvent):
        record = {
            "timestamp_ns": time.time_ns(),       # 纳秒级时间戳
            "event_id": generate_uuid(),
            "event_type": event.type,             # AGENT_ACTION | SYSTEM_EVENT | MANUAL_INTERVENTION
            "actor": event.actor,                 # agent_research_01 | user:tsing | system
            "action": event.action,               # 具体动作
            "resource": event.resource,           # 受影响的资源
            "before_state": event.before,         # 变更前状态
            "after_state": event.after,           # 变更后状态
            "reasoning": event.reasoning,         # 决策理由（Agent的思考链）
            "input_hash": hash(event.input),      # 输入数据哈希（防篡改）
            "signature": sign(event)              # 数字签名
        }
        await self.db.insert('audit_log', record)
```

### 10.2 审计维度查询

| 维度 | 检查内容 | 频率 | 典型查询 |
|------|---------|------|---------|
| 权限合规 | Agent是否越权？ | 每日 | `SELECT actor, action, resource FROM audit WHERE action NOT IN (allowed_actions)` |
| 决策质量 | sharpe预测 vs 实盘偏差 | 每周 | JOIN backtest_results ON strategy_id |
| 部署安全 | 参数更新是否经过审批？ | 每日 | `SELECT * FROM audit WHERE action = 'PARAM_UPDATE' AND approval IS NULL` |
| 监控有效性 | 告警及时性、误报率、漏报率 | 每周 | 统计alert触发到ack的时间分布 |
| 闭环完整性 | 反馈→研究任务转化率 | 每月 | 统计任务创建来源与响应时间 |

---

## 11. 部署架构

### 11.1 进程直部署

当前阶段采用进程直部署模式，各Agent以独立Python进程运行于单机或少量服务器上，由supervisor管理生命周期。

```
┌───────────────────────────────────────────────────────────────┐
│                      主机 (qstack-server)                      │
│                                                                │
│  ┌────────────────────────────────────────────────────────┐   │
│  │  supervisor 进程 (常驻)                                  │   │
│  │  - 管理其他Agent进程的启动/停止/重启                       │   │
│  │  - 监听Agent Bus，调度任务                                │   │
│  └────────────────────────────────────────────────────────┘   │
│                                                                │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐         │
│  │ research进程  │  │ deploy进程    │  │ monitor进程   │         │
│  │ (按需启停)    │  │ (事件触发)    │  │ (常驻)        │         │
│  └──────────────┘  └──────────────┘  └──────────────┘         │
│                                                                │
│  ┌────────────────────────────────────────────────────────┐   │
│  │  backtest_engine 进程 (按需启停)                          │   │
│  └────────────────────────────────────────────────────────┘   │
│                                                                │
│  ┌────────────────────────────────────────────────────────┐   │
│  │  基础设施                                                │   │
│  │  - PostgreSQL (参数/状态/审计日志)                         │   │
│  │  - 进程内缓存 (LRU Cache)                                 │   │
│  │  - 共享NAS (策略代码/回测产物)                             │   │
│  └────────────────────────────────────────────────────────┘   │
└───────────────────────────────────────────────────────────────┘

外部系统：
  - qtrader: 部署在交易机房（物理机/私有云），通过专线连接
  - Git仓库: GitHub/GitLab（云端）
  - 行情网关: 交易所托管机房
```

### 11.2 进程管理规范

| 组件 | 启动方式 | 常驻 | 重启策略 |
|------|---------|------|---------|
| supervisor | `python -m agents.agent_supervisor` | 是 | 自动重启（systemd守护） |
| monitor | `python -m agents.agent_monitor` | 是 | supervisor管理，崩溃后自动重启 |
| deploy | `python -m agents.agent_deploy` | 否 | supervisor按需启停 |
| research | `python -m agents.agent_research` | 否 | supervisor按需启停，支持多实例 |
| backtest_engine | `python -m backtest_engine` | 否 | research调用时由supervisor启动 |

### 11.3 资源需求预估

| 组件 | CPU | 内存 | 存储 | 备注 |
|------|-----|------|------|------|
| supervisor | 0.5核 | 512MB | 10GB | 轻量常驻 |
| monitor | 2核 | 4GB | 100GB | 流处理内存状态 |
| deploy | 1核 | 2GB | 10GB | 事件触发 |
| research | 4核 | 8GB | 50GB | 按需伸缩 |
| backtest_engine | 8核 | 16GB | 500GB | 有状态，本地缓存 |
| PostgreSQL | 4核 | 16GB | 2TB | 参数/状态/审计 |
| 进程内缓存 | — | — | — | 各进程自行管理，无需独立资源 |
| NAS | — | — | 5TB | 共享存储（策略/产物） |

---

## 12. Agent间进程通讯

### 12.1 通讯架构

Agent间通讯基于 **Agent Bus**（ZeroMQ 实现），提供零中间件的进程间消息传递。ZeroMQ 是无代理（brokerless）的嵌入式消息库，各Agent进程直接通过TCP/unix套接字通讯，无需独立的消息中间件进程。关键消息同时写入PostgreSQL表保证持久化。

```
┌─────────────┐   ZMQ    ┌──────────────────────┐   ZMQ    ┌─────────────┐
│   Producer   │ ────────→│   Agent Bus          │ ────────→│  Consumer   │
│   (任意Agent) │         │ (ZeroMQ, brokerless) │         │  (任意Agent) │
└─────────────┘         └──────────────────────┘         └─────────────┘

套接字模式:
  PUB/SUB    — 事件广播（告警、状态变更、数据上报）
  PUSH/PULL  — 任务分发（supervisor → worker，负载均衡）
  REQ/REP    — 同步请求（状态查询、仲裁）
  ROUTER/DEALER — 高级路由（多对多，带身份标识）

传输协议:
  tcp://host:port       — 跨主机
  ipc:///tmp/qstack.xxx — 本机unix套接字（更低延迟）
```

### 12.2 频道定义

| 频道 | 发布方 | 订阅方 | 消息类型 | 说明 |
|------|--------|--------|---------|------|
| `qtrader_positions` | qtrader | monitor | 实时持仓 | 每次持仓变更推送 |
| `qtrader_orders` | qtrader | monitor | 订单状态 | 订单全生命周期 |
| `qtrader_trades` | qtrader | monitor | 成交回报 | 每笔成交通知 |
| `qtrader_risk` | qtrader | monitor | 风险指标 | 1秒级心跳 |
| `qtrader_heartbeat` | qtrader | monitor, supervisor | 心跳 | 5秒级 |
| `qtrader_exceptions` | qtrader | monitor | 异常事件 | 异常时推送 |
| `qtrader_config_update` | deploy | qtrader | 参数更新通知 | 热更时推送 |
| `qtrader_config_ack` | qtrader | deploy | 参数更新确认 | 加载结果反馈 |
| `monitor_feedback` | monitor | supervisor | 异常反馈 | 异常检测时推送 |
| `monitor_alert` | monitor | supervisor, 人工 | 告警 | 告警触发时推送 |
| `supervisor_task` | supervisor | research, deploy | 任务下发 | 调度时推送 |
| `research_result` | research | supervisor | 研究结果 | 任务完成时推送 |
| `deploy_status` | deploy | supervisor | 部署状态 | 状态变更时推送 |

### 12.3 消息格式

所有消息采用统一的信封格式：

```json
{
  "msg_id": "uuid-v4",
  "timestamp": "2026-06-15T14:30:00.000000+08:00",
  "source": "agent_monitor",
  "channel": "monitor.feedback",
  "payload": {
    // 业务数据
  },
  "correlation_id": "uuid-v4",  // 可选，用于请求-响应关联
  "priority": "P1"              // 可选，P0/P1/P2/P3
}
```

### 12.4 通讯模式

| 模式 | 实现方式 | 适用场景 | 示例 |
|------|---------|---------|------|
| **广播通知** | ZeroMQ PUB/SUB | 一对多、无需确认 | 告警广播、状态变更通知 |
| **任务派发** | 消息表写入 + ZeroMQ PUSH/PULL | 需要持久化、可追踪 | supervisor下发研究/部署任务 |
| **请求-响应** | ZeroMQ REQ/REP | 需要同步确认 | 仲裁请求、参数更新确认 |
| **状态查询** | REST API (HTTP) | 同步查询、低频 | 查询策略状态、全局状态 |
| **产物传递** | Git + 通知 | 大体积文件 | 策略代码、回测报告 |

### 12.5 可靠性保障

| 机制 | 说明 |
|------|------|
| 消息持久化 | 关键消息（任务派发、参数更新）写入 `agent_messages` 表，ZeroMQ 仅做实时通知 |
| 重试机制 | 发送方对未收到确认的关键消息进行重试，最多3次，指数退避 |
| 幂等处理 | 所有消息处理方必须保证幂等，通过 `msg_id` 去重 |
| 死信处理 | 重试耗尽的消息写入 `dead_letter` 表，供后续人工排查 |
| 断线重连 | ZeroMQ 自动重连，通过配置 ZMQ_RECONNECT_IVL 控制重连间隔 |
| 载荷限制 | ZeroMQ 无载荷限制，但建议单消息 < 1MB，超大文件走 NAS + 通知 |

---

## 13. 附录

### 附录A: 共享状态存储 schema

```python
# 1. 策略状态表
KEY: state:strategy:{strategy_id}
VALUE: {
    "name": "rb_seasonal_v1",
    "status": "live",           # research | review | paper | live | paused | retired
    "version": "1.0.0",
    "deploy_time": "2026-06-01T09:00:00Z",
    "params_version": "v3",
    "current_params": {...},
    "position": {"RB.SHF": {"long": 5, "short": 0, "avg_price": 3500}},
    "today_pnl": 5432.10,
    "cum_pnl": 32000.00,
    "current_drawdown": 0.05,
    "last_heartbeat": "2026-06-10T14:32:15Z"
}

# 2. 任务状态表
KEY: state:task:{task_id}
VALUE: {
    "type": "research|deploy|monitor|manual",
    "status": "pending|running|completed|failed",
    "assigned_agent": "agent_research_01",
    "priority": "P0|P1|P2|P3",
    "created_by": "agent_monitor",
    "created_at": "2026-06-10T10:00:00Z",
    "started_at": "2026-06-10T10:01:00Z",
    "completed_at": null,
    "input": {...},
    "output": {...},
    "error": null
}

# 3. 告警状态表
KEY: state:alert:{alert_id}
VALUE: {
    "type": "MAX_DRAWDOWN_BREACH",
    "severity": "CRITICAL|WARNING|INFO",
    "strategy_id": "rb_seasonal_v1",
    "message": "...",
    "triggered_at": "2026-06-10T14:30:00Z",
    "acknowledged_by": null,
    "resolved_at": null,
    "actions_taken": []
}

# 4. 全局系统状态
KEY: state:system
VALUE: {
    "mode": "normal|emergency|maintenance",
    "active_strategies": 5,
    "total_capital": 10000000,
    "total_margin_used": 4500000,
    "overall_drawdown": 0.03,
    "last_daily_report": "2026-06-09T15:45:00Z",
    "agent_status": {
        "agent_supervisor": "healthy",
        "agent_monitor": "healthy",
        "agent_deploy": "idle",
        "agent_research": "idle"
    }
}
```

### 附录B: Agent间通信矩阵

| 通信方向 | 方式 | 媒介 | 数据格式 | 频率 |
|---------|------|------|---------|------|
| supervisor → 其他Agent | 命令(消息) | Agent Bus (ZeroMQ PUSH/PULL) | JSON | 按需 |
| research → deploy | 产物提交(异步) | Git + Agent Bus通知 | 代码+YAML+HTML | 任务完成时 |
| monitor → research | 事件触发(Pub/Sub) | Agent Bus | JSON | 异常检测时 |
| monitor → supervisor | 状态查询(同步) | REST | JSON | 5分钟/按需 |
| deploy → qtrader | 参数更新(通知) | DB写入 + Agent Bus | JSON | 部署/热更时 |
| qtrader → monitor | 数据上报(流式) | Agent Bus (ZeroMQ PUB/SUB) + REST | JSON | 实时(秒级)+日终汇总 |

### 附录C: 任务流转示例

**场景**: 监控发现异常 → 触发研究 → 部署新参数

```
T+0  14:30:05
     agent_monitor 检测到 rb_seasonal_v1 实盘/回测偏差连续5日 > 1%
     → 写入 state:alert:alert_001
     → 通过Agent Bus发送消息 channel: monitor.feedback
     → 写入 MEMORY.md

T+0  14:30:06
     agent_supervisor 收到 monitor.feedback 消息
     → 创建任务 state:task:task_001 (优先级P1)
     → 通过Agent Bus向research下发任务

T+0  14:30:10
     agent_research 接收任务 → 分析问题 → 调整参数 → 提交回测

T+30 15:00:00
     回测完成，新参数通过
     → 生成 params.yaml → git commit + push → 创建PR
     → 通过Agent Bus通知 supervisor

T+30 15:00:05
     agent_supervisor 感知PR → 通过Agent Bus触发 agent_deploy 待命

T+35 15:05:00
     CI通过 → agent_deploy 评估变更 → 触发人工审批

T+40 15:10:00
     管理员审批通过
     → 写入PostgreSQL → 通过Agent Bus通知qtrader → 原子切换 → 记录日志

T+41 15:11:00
     agent_monitor 继续监控新参数效果
```

### 附录D: 回测引擎架构

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                          回测引擎 (Backtest Engine)                          │
│                                                                              │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │                         数据层 (Data Layer)                          │   │
│  │  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐           │   │
│  │  │ Tick数据  │  │ K线数据   │  │ 基本面   │  │ 因子数据  │           │   │
│  │  │ (内存缓存)│  │ (按品种)  │  │ (按需载) │  │ (预计算)  │           │   │
│  │  └──────────┘  └──────────┘  └──────────┘  └──────────┘           │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│                                    │                                         │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │                      事件驱动引擎 (Event Engine)                      │   │
│  │   事件队列 ──► 时间排序 ──► 逐事件处理 ──► 状态更新 ──► 策略回调      │   │
│  │   事件类型：TICK │ BAR │ ORDER │ FILL │ TIMER │ SIGNAL              │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│                                    │                                         │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │                      撮合引擎 (Matching Engine)                       │   │
│  │   模式：tick级撮合（订单簿模拟）│ bar级撮合（OHLC假设成交）            │   │
│  │   滑点：固定滑点 │ 百分比滑点 │ 流动性加权滑点                         │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│                                    │                                         │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │                      绩效分析器 (Performance Analyzer)                 │   │
│  │   输出：资金曲线、交易记录、风险指标、收益归因、可视化图表              │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

*本文档由 PRD (2026-05-14) 与 Architecture Design (2026-06-10) 整合生成，v1.1 根据当前阶段简化基础设施。如有冲突，以本文档最新版本为准。*
