---
name: risk_management
description: Risk management rules and position sizing guidelines for quantitative trading
triggers: risk, position, sizing, drawdown, VaR, stop-loss
---

# 风险管理规范

## 仓位控制

| 层级 | 规则 | 阈值 |
|------|------|------|
| 账户级 | 保证金占用率 | < 60% |
| 策略级 | 单策略最大仓位 | < 20% 账户资金 |
| 品种级 | 单品种最大仓位 | < 10% 账户资金 |
| 方向级 | 净敞口 | < 30% 账户资金 |

## 止损规则

1. **硬止损**：单笔亏损 > 2% 账户资金 → 强制平仓
2. **移动止损**：盈利后回撤 > 50% 浮盈 → 移动止损触发
3. **时间止损**：持仓超过预设时间无盈利 → 评估是否出场

## VaR 计算

```python
def calc_var(returns, confidence=0.95, method='historical'):
    if method == 'historical':
        return np.percentile(returns, (1 - confidence) * 100)
    elif method == 'parametric':
        mu, sigma = returns.mean(), returns.std()
        return mu + sigma * norm.ppf(1 - confidence)
```

## 应急流程

1. 日亏损 > 5% → 暂停开新仓，评估策略
2. 连续 3 日亏损 → 降仓至 50%
3. 回撤 > 15% → 启动紧急研究任务，可能暂停策略
