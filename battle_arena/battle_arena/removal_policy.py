# -*- coding:utf-8 -*-
"""removal_policy - 把框架层的四种状态动作接入引擎的移除策略。

``StateRemovalPolicy`` 的判定顺序是"第一个返回非 None 的 adapter 生效"，
因此本模块的 adapter 必须**最后注册**，让俘虏 / 破坏等保护类规则优先。
"""

from __future__ import annotations

from sgs_v2.battle_core.state_removal import (
    RemovalDecision,
    RemovalDecisionStatus,
    RemovalOperation,
)

from .state_mutation import (
    MUTATION_REQUEST_KEY,
    MutationKind,
    permission_granted,
)

_OPERATIONS = {
    MutationKind.DISPEL: RemovalOperation.DISPEL,
    MutationKind.CLEANSE: RemovalOperation.CLEANSE,
    MutationKind.TRANSITION: RemovalOperation.SELF_TRANSITION,
    MutationKind.MOVE: RemovalOperation.STATE_MOVE,
}

_RULE_ALLOW = "ARENA_MUTATION_ALLOW"
_RULE_REJECT = "ARENA_MUTATION_REJECTED"
_RULE_MISSING = "ARENA_MUTATION_MISSING_REQUEST"


def arena_removal_adapter(context, operation, state_instance):
    """对四种玩法动作做最终判定（兜底，最后注册）。"""

    if operation not in _OPERATIONS.values():
        return None

    request = context.metadata.get(MUTATION_REQUEST_KEY)
    if request is None or _OPERATIONS.get(request.kind) is not operation:
        return RemovalDecision(
            RemovalDecisionStatus.REJECT_INVALID_OPERATION,
            operation,
            _RULE_MISSING,
        )

    if permission_granted(context, state_instance, request):
        return RemovalDecision(
            RemovalDecisionStatus.ALLOW,
            operation,
            _RULE_ALLOW,
        )
    return RemovalDecision(
        RemovalDecisionStatus.REJECT_CONTRACT_PROTECTED,
        operation,
        _RULE_REJECT,
    )
