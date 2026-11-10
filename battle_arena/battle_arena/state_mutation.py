# -*- coding:utf-8 -*-
"""state_mutation - 状态变更的唯一出口。

四个动作语义互不重叠：

- ``DISPEL``（驱散）：只作用于**增益**（buff）；
- ``CLEANSE``（净化）：只作用于**减益**（debuff）；
- ``TRANSITION``（转换）：本战法结束**自己施加**的前置形态（如“水攻(预备)”）；
- ``MOVE``（转移）：把状态从一名持有者移动到另一名。

分层：

1. ``select_states``：只负责挑实例（作用面 / 指定 ID / 上限），纯查询；
2. ``intrinsic_removable``：状态**固有**属性（缘分、显式 ``removable``、按来源类型推导）；
3. ``permission_granted``：本次动作的**许可**（作用面、等级、同战法同施法者）；
4. ``remove_instance``：唯一的删除出口，统一写入 ``removal_reason``。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from sgs_v2.battle_core.state_removal import RemovalOperation

from .removability import (
    BOND_SOURCE_PREFIX,
    default_removable_for_source,
    dispeller_can_remove_source,
    state_side,
)

MUTATION_REQUEST_KEY = "arena_mutation_request"

# 动作 → 允许作用的状态正负。None 表示不限。
_SIDE_BY_KIND = {"DISPEL": "buff", "CLEANSE": "debuff"}

_OPERATION_BY_KIND = {
    "DISPEL": RemovalOperation.DISPEL,
    "CLEANSE": RemovalOperation.CLEANSE,
    "TRANSITION": RemovalOperation.SELF_TRANSITION,
    "MOVE": RemovalOperation.STATE_MOVE,
}


class MutationKind(str, Enum):
    """状态变更动作类型。"""

    DISPEL = "DISPEL"
    CLEANSE = "CLEANSE"
    TRANSITION = "TRANSITION"
    MOVE = "MOVE"


@dataclass(frozen=True, slots=True)
class MutationRequest:
    """一次状态变更请求：谁、用哪个战法、做什么。"""

    kind: MutationKind
    requester_unit_id: str | None = None
    requester_skill_id: str | None = None
    requester_skill_type: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, MutationKind):
            raise TypeError("kind must be MutationKind")
        if self.kind is not MutationKind.TRANSITION:
            return
        if not self.requester_skill_id:
            raise ValueError("TRANSITION 必须提供 requester_skill_id")


def _explicit_removable(instance) -> bool | None:
    value = getattr(instance, "removable", None)
    return value if isinstance(value, bool) else None


def intrinsic_removable(
    instance,
    *,
    include_source_default: bool = True,
) -> bool:
    """状态自身的固有可移除性（与谁在移除无关）。

    - 缘分施加 → 永远不可移除；
    - 显式 ``removable`` → 一票否决 / 一票允许；
    - 省略时按来源战法类型推导（``include_source_default=False`` 时跳过，
      用于“转移”这类不按来源推导的内部机制）。
    """

    if (instance.source_skill_id or "").startswith(BOND_SOURCE_PREFIX):
        return False

    explicit = _explicit_removable(instance)
    if explicit is not None:
        return explicit

    if not include_source_default:
        return True
    return default_removable_for_source(getattr(instance, "source_skill_type", None))


def permission_granted(context, instance, request: MutationRequest) -> bool:
    """本次动作能否移除该实例。"""

    kind = request.kind
    if kind is MutationKind.TRANSITION:
        if instance.source_skill_id != request.requester_skill_id:
            return False
        if (
            request.requester_unit_id is not None
            and instance.source_id != request.requester_unit_id
        ):
            return False
        return True

    side = _SIDE_BY_KIND.get(kind.value)
    if side is not None and state_side(instance.state_id, instance.runtime_params) != side:
        return False

    if not intrinsic_removable(
        instance,
        include_source_default=(kind is not MutationKind.MOVE),
    ):
        return False

    if kind in (MutationKind.DISPEL, MutationKind.CLEANSE):
        return dispeller_can_remove_source(
            request.requester_skill_type,
            getattr(instance, "source_skill_type", None),
        )
    return True


def select_states(
    context,
    owner_id: str,
    *,
    side: str | None = None,
    state_ids=(),
    max_count: int | None = None,
):
    """在持有者身上挑候选实例（纯查询，不做许可判定）。"""

    wanted = set(state_ids)
    candidates = []
    for instance in sorted(
        context.states.find(owner_id=owner_id),
        key=lambda item: item.instance_id,
    ):
        if wanted and instance.state_id not in wanted:
            continue
        if side is not None and state_side(instance.state_id, instance.runtime_params) != side:
            continue
        candidates.append(instance)
        if max_count is not None and len(candidates) >= max_count:
            break
    return candidates


def remove_instance(context, systems, instance, request: MutationRequest):
    """唯一删除出口：走引擎移除协调器，并让事件带上动作原因。"""

    if not context.states.has_instance(instance.instance_id):
        return None

    coordinator = getattr(systems, "state_removal_coordinator", None)
    if coordinator is None:
        # 兼容：没有协调器（最小化测试替身）时退回生命周期原语。
        return systems.state_lifecycle_system.remove(
            context,
            instance.instance_id,
            reason=request.kind.value,
        )

    context.metadata[MUTATION_REQUEST_KEY] = request
    try:
        result = coordinator.remove(
            context,
            operation=_OPERATION_BY_KIND[request.kind.value],
            instance_id=instance.instance_id,
        )
    finally:
        context.metadata.pop(MUTATION_REQUEST_KEY, None)

    return getattr(result, "removed_instance", None)


def mutate_matching(
    context,
    systems,
    owner_ids,
    *,
    request: MutationRequest,
    side: str | None = None,
    state_ids=(),
    max_count: int | None = None,
) -> list[str]:
    """对一批持有者执行“选择 → 许可 → 删除”，返回被删实例 ID。

    先完整选出候选并逐条判定许可，再按 ``max_count`` 截断删除。这样受保护
    的状态（如俘虏、缘分）不会占用本次动作的移除名额。
    """

    removed: list[str] = []
    for owner_id in owner_ids:
        owner = context.units.get(owner_id)
        if owner is not None and not owner.is_alive:
            continue
        removed_for_owner = 0
        for instance in select_states(
            context,
            owner_id,
            side=side,
            state_ids=state_ids,
        ):
            if max_count is not None and removed_for_owner >= max_count:
                break
            if not permission_granted(context, instance, request):
                continue
            if remove_instance(context, systems, instance, request) is not None:
                removed.append(instance.instance_id)
                removed_for_owner += 1
    return removed
