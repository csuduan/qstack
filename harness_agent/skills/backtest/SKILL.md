---
name: backtest
description: Guidelines for running backtests and evaluating strategy performance
triggers: backtest, strategy, performance, metrics
---

# 回测规范

## 回测参数配置

```yaml
backtest:
  period: "2020-01-01 ~ 2025-01-01"
  initial_capital: 1000000
  commission: 0.0001        # 万分之一
  slippage: 0.0002          # 万分之二
  matching_mode: "bar"      # bar | tick
```

## 核心评估指标

| 指标 | 计算方式 | 通过标准 |
|------|---------|---------|
| 夏普比率 | mean(returns)/std(returns) * sqrt(252) | > 1.0 |
| 最大回撤 | max((peak - equity)/peak) | < 15% |
| 胜率 | wins / total_trades | > 50% |
| 盈亏比 | avg_win / avg_loss | > 1.2 |

## 执行流程

1. 检查数据完整性（是否有缺失交易日）
2. 设置手续费和滑点模型
3. 运行回测，记录每笔交易
4. 计算风险指标
5. 生成可视化报告（资金曲线、回撤图、月度收益）

## 常见陷阱

- **前视偏差**：使用未来数据计算信号
- **幸存者偏差**：只回测存活至今的品种
- **过拟合**：参数过多、样本内表现过好
- **流动性假设**：回测成交 vs 实盘成交差异
