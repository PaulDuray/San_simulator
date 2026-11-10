from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable, TypeAlias

from .dependency_evaluation import StateNode
from .state_instance import StateInstance


class RemovalOperation(str, Enum):
    # 框架层（battle_arena）的四种玩法动作。
    DISPEL = "DISPEL"                  # 驱散：只作用于增益
    CLEANSE = "CLEANSE"                # 净化：只作用于减益
    SELF_TRANSITION = "SELF_TRANSITION"  # 转换：本战法自己施加的前置形态
    STATE_MOVE = "STATE_MOVE"          # 转移：把状态移动到另一名持有者
    # 引擎既有边界（俘虏 / 破坏 / 转移 / 脚本）。
    ORDINARY_CLEANSE = "ORDINARY_CLEANSE"        # 旧版普通净化（兼容入口）
    SPECIALIZED_CLEANSE = "SPECIALIZED_CLEANSE"  # 特殊净化（引擎边界）
    SCRIPTED_GAMEPLAY_REMOVE = "SCRIPTED_GAMEPLAY_REMOVE"  # 脚本/转移移除
    NATURAL_EXPIRY = "NATURAL_EXPIRY"
    OWNER_DEFEAT_CLEANUP = "OWNER_DEFEAT_CLEANUP"
    BATTLE_TEARDOWN = "BATTLE_TEARDOWN"


# “净化类”玩法移除：旧普通净化 + 框架的驱散/净化。
# 状态适配器用同一集合判定，避免旧入口与新入口的保护规则漂移。
CLEANSE_OPERATIONS = frozenset(
    {
        RemovalOperation.ORDINARY_CLEANSE,
        RemovalOperation.DISPEL,
        RemovalOperation.CLEANSE,
    }
)


_INFRASTRUCTURE_REMOVALS = frozenset(
    {
        RemovalOperation.NATURAL_EXPIRY,
        RemovalOperation.OWNER_DEFEAT_CLEANUP,
        RemovalOperation.BATTLE_TEARDOWN,
    }
)


class RemovalDecisionStatus(str, Enum):
    ALLOW = "ALLOW"
    REJECT_CONTRACT_PROTECTED = "REJECT_CONTRACT_PROTECTED"
    REJECT_INVALID_OPERATION = "REJECT_INVALID_OPERATION"
    UNSUPPORTED_BOUNDARY = "UNSUPPORTED_BOUNDARY"


@dataclass(frozen=True, slots=True)
class RemovalDecision:
    status: RemovalDecisionStatus
    operation: RemovalOperation
    reason_rule_id: str

    def __post_init__(self) -> None:
        if not isinstance(self.status, RemovalDecisionStatus):
            raise TypeError("status must be RemovalDecisionStatus")
        if not isinstance(self.operation, RemovalOperation):
            raise TypeError("operation must be RemovalOperation")
        if not isinstance(self.reason_rule_id, str) or not self.reason_rule_id.strip():
            raise ValueError("reason_rule_id cannot be empty or whitespace")

    @property
    def allowed(self) -> bool:
        return self.status is RemovalDecisionStatus.ALLOW


RemovalRuleAdapter: TypeAlias = Callable[
    [object, RemovalOperation, StateInstance],
    RemovalDecision | None,
]


class StateRemovalPolicy:
    """Pure gameplay removal eligibility policy.

    Removal operations fall into three groups:

    - infrastructure (natural expiry / defeat cleanup / battle teardown):
      lifecycle facts, allowed before any gameplay adapter is consulted;
    - cleanse-like gameplay removal (``CLEANSE_OPERATIONS``: ordinary cleanse,
      dispel, cleanse): state adapters may protect or allow, and the last
      adapter (the framework's gameplay rule) supplies the fallback decision;
    - other gameplay removal (``SELF_TRANSITION`` / ``STATE_MOVE``): not a
      cleanse; state adapters leave them to the framework gameplay rule.

    Adapters are consulted in registration order and the first non-``None``
    decision wins.
    """

    __slots__ = ("_rule_adapters",)

    def __init__(self) -> None:
        self._rule_adapters: list[RemovalRuleAdapter] = []

    def register_rule_adapter(self, adapter: RemovalRuleAdapter) -> None:
        if not callable(adapter):
            raise TypeError("adapter must be callable")
        if adapter not in self._rule_adapters:
            self._rule_adapters.append(adapter)

    def evaluate_removal(
        self,
        context,
        operation: RemovalOperation,
        state_instance: StateInstance,
    ) -> RemovalDecision:
        if not isinstance(operation, RemovalOperation):
            return RemovalDecision(
                RemovalDecisionStatus.REJECT_INVALID_OPERATION,
                RemovalOperation.SCRIPTED_GAMEPLAY_REMOVE,
                "SF_REMOVAL_INVALID_OPERATION",
            )
        if not isinstance(state_instance, StateInstance):
            raise TypeError("state_instance must be StateInstance")

        if operation in _INFRASTRUCTURE_REMOVALS:
            return RemovalDecision(
                RemovalDecisionStatus.ALLOW,
                operation,
                "SF_REMOVAL_INFRASTRUCTURE_ALLOW",
            )

        for adapter in self._rule_adapters:
            decision = adapter(context, operation, state_instance)
            if decision is None:
                continue
            if not isinstance(decision, RemovalDecision):
                raise TypeError("removal adapter returned invalid decision")
            if decision.operation is not operation:
                raise ValueError("removal adapter changed operation identity")
            return decision

        return RemovalDecision(
            RemovalDecisionStatus.UNSUPPORTED_BOUNDARY,
            operation,
            "SF_REMOVAL_UNSUPPORTED_GAMEPLAY_BOUNDARY",
        )


class StateRemovalResultStatus(str, Enum):
    REMOVED = "REMOVED"
    REJECTED = "REJECTED"
    UNSUPPORTED_BOUNDARY = "UNSUPPORTED_BOUNDARY"


@dataclass(frozen=True, slots=True)
class StateRemovalResult:
    status: StateRemovalResultStatus
    decision: RemovalDecision
    removed_instance: StateInstance | None = None


class StateRemovalCoordinator:
    """Non-writing gameplay removal orchestrator."""

    __slots__ = ("_policy", "_lifecycle", "_transition_coordinator")

    def __init__(self, *, policy: StateRemovalPolicy, lifecycle, transition_coordinator) -> None:
        if not isinstance(policy, StateRemovalPolicy):
            raise TypeError("policy must be StateRemovalPolicy")
        self._policy = policy
        self._lifecycle = lifecycle
        self._transition_coordinator = transition_coordinator

    def remove(
        self,
        context,
        *,
        operation: RemovalOperation,
        instance_id: str,
    ) -> StateRemovalResult:
        instance = context.states.get(instance_id)
        decision = self._policy.evaluate_removal(context, operation, instance)
        if decision.status is RemovalDecisionStatus.UNSUPPORTED_BOUNDARY:
            return StateRemovalResult(
                StateRemovalResultStatus.UNSUPPORTED_BOUNDARY,
                decision,
            )
        if not decision.allowed:
            return StateRemovalResult(StateRemovalResultStatus.REJECTED, decision)

        expected_generation = instance.current_generation_id
        before = self._transition_coordinator.capture(
            context, (StateNode(instance.instance_id),)
        )
        current = context.states.get(instance.instance_id)
        if current.current_generation_id != expected_generation:
            raise RuntimeError("removal precondition generation changed before commit")

        removed = self._lifecycle.remove(
            context,
            instance.instance_id,
            reason=operation.value,
        )
        self._transition_coordinator.complete_removed_nodes(
            context,
            before,
            (StateNode(removed.instance_id),),
        )
        return StateRemovalResult(
            StateRemovalResultStatus.REMOVED,
            decision,
            removed_instance=removed,
        )
