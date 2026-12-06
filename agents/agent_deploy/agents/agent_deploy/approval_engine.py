"""
参数热更审批引擎

实现 SPEC FR-021 ~ FR-023 的审批规则：
- 自动审批：仓位变动 < 2%、止损变动 < 0.5%、仅启停开关
- 人工审批：任何字段变动 > 10%、策略逻辑变更（字段增删）
- 禁止修改：API密钥、账户ID、最大杠杆、broker_code
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass
class ApprovalResult:
    """审批结果"""

    decision: str  # auto_approve | manual_approve | forbidden
    reason: str
    changed_fields: list[str]
    requires_human: bool = False


class ParameterUpdatePolicy:
    """参数更新审批策略"""

    FORBIDDEN_KEYS = {"api_key", "account_id", "max_leverage", "broker_code"}

    def __init__(self):
        self.auto_rules: list[Callable[[dict, dict], bool]] = [
            self._position_pct_change_small,
            self._stop_loss_change_small,
            self._only_enabled_toggle,
        ]
        self.manual_rules: list[Callable[[dict, dict], bool]] = [
            self._any_field_change_large,
            self._keys_changed,
        ]

    def evaluate(self, old: dict[str, Any], new: dict[str, Any]) -> ApprovalResult:
        """评估参数更新请求"""
        # 1. 检查禁止修改字段
        changed_forbidden = [k for k in self.FORBIDDEN_KEYS if k in new and old.get(k) != new.get(k)]
        if changed_forbidden:
            return ApprovalResult(
                decision="forbidden",
                reason=f"禁止修改字段: {changed_forbidden}",
                changed_fields=changed_forbidden,
            )

        changed_fields = self._changed_fields(old, new)

        # 2. 检查是否需要人工审批
        for rule in self.manual_rules:
            if rule(old, new):
                return ApprovalResult(
                    decision="manual_approve",
                    reason="参数变动超过阈值或策略逻辑变更",
                    changed_fields=changed_fields,
                    requires_human=True,
                )

        # 3. 检查是否可自动审批
        for rule in self.auto_rules:
            if rule(old, new):
                return ApprovalResult(
                    decision="auto_approve",
                    reason="符合自动审批规则",
                    changed_fields=changed_fields,
                )

        # 默认需要人工审批
        return ApprovalResult(
            decision="manual_approve",
            reason="未命中任何自动审批规则",
            changed_fields=changed_fields,
            requires_human=True,
        )

    @staticmethod
    def _changed_fields(old: dict, new: dict) -> list[str]:
        keys = set(old.keys()) | set(new.keys())
        return [k for k in keys if old.get(k) != new.get(k)]

    @staticmethod
    def _position_pct_change_small(old: dict, new: dict) -> bool:
        if "position_pct" not in new:
            return False
        old_val = old.get("position_pct", 0)
        new_val = new.get("position_pct", 0)
        return abs(new_val - old_val) < 0.02

    @staticmethod
    def _stop_loss_change_small(old: dict, new: dict) -> bool:
        if "stop_loss_pct" not in new:
            return False
        old_val = old.get("stop_loss_pct", 0)
        new_val = new.get("stop_loss_pct", 0)
        return abs(new_val - old_val) < 0.005

    @staticmethod
    def _only_enabled_toggle(old: dict, new: dict) -> bool:
        changed = ParameterUpdatePolicy._changed_fields(old, new)
        return len(changed) == 1 and "enabled" in changed

    @staticmethod
    def _any_field_change_large(old: dict, new: dict) -> bool:
        for key in set(old.keys()) & set(new.keys()):
            old_val = old.get(key, 0)
            new_val = new.get(key, 0)
            if isinstance(old_val, bool) or isinstance(new_val, bool):
                continue
            if isinstance(old_val, (int, float)) and isinstance(new_val, (int, float)):
                denom = abs(old_val) if old_val != 0 else 1
                if abs(new_val - old_val) / denom > 0.10:
                    return True
        return False

    @staticmethod
    def _keys_changed(old: dict, new: dict) -> bool:
        return set(old.keys()) != set(new.keys())
