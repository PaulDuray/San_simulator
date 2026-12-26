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

from sgs_v2.battle_core.skill_runtime import is_equipment_slot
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
    - 装备特技施加、且对该持有者是**增益**的状态 → 永远不可移除
      （v5.34 用户裁决：装备的加成不能被驱散，只能被破坏禁用；与缘分
      同待遇，不看定义里的 ``removable``。施加到敌军身上的负面状态不受
      此限，仍按显式 ``removable`` 走）。v5.35（装备阶段）起，装备自身
      的属性包（装备阶段施加给持有者本人、来源 skill_id 带
      ``equipment:`` 前缀的状态，含负项如「沉重」速度 -5）同样不可移除；
    - 显式 ``removable`` → 一票否决 / 一票允许；
    - 省略时按来源战法类型推导（``include_source_default=False`` 时跳过，
      用于“转移”这类不按来源推导的内部机制）。
    """

    if (instance.source_skill_id or "").startswith(BOND_SOURCE_PREFIX):
        return False

    if is_equipment_slot(getattr(instance, "source_skill_slot", None)):
        if (
            state_side(instance.state_id, getattr(instance, "runtime_params", None))
            == "buff"
        ):
            return False
        # v5.35（装备阶段）：装备自身的属性包（builder 装备处理器施加给
        # 持有者本人，来源 skill_id 带 "equipment:" 前缀）含负项（如
        # 「沉重」速度 -5），同样不可驱散——装备的加成只能被破坏禁用；
        # 装备特技施加到敌军身上的负面状态不受此限（来源 ≠ 持有者）。
        if (
            getattr(instance, "owner_id", None) is not None
            and instance.owner_id == instance.source_id
        ):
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


def state_unit_key(instance):
    """状态单元键（2026-11-26 施加组）：同标签 + 同批次 = 同一个状态。

    未分组（无标签或无批次）的实例各算一个单元。净化 / 驱散的名额、
    转移的"种数"都按单元计：命中一个单元即整组移除 / 转移。
    """

    if instance.admission_group is None or instance.admission_batch is None:
        return ("__solo__", instance.instance_id)
    return (instance.admission_group, instance.admission_batch)


def select_states(
    context,
    owner_id: str,
    *,
    side: str | None = None,
    state_ids=(),
    max_count: int | None = None,
):
    """在持有者身上挑候选实例（纯查询，不做许可判定）。

    ``max_count`` 按**状态单元**计（同标签同批次的实例是一个状态、占一个
    名额），返回该单元的全部成员。
    """

    wanted = set(state_ids)
    units: dict[tuple, list] = {}
    order: list[tuple] = []
    for instance in sorted(
        context.states.find(owner_id=owner_id),
        key=lambda item: item.instance_id,
    ):
        if wanted and instance.state_id not in wanted:
            continue
        if side is not None and state_side(instance.state_id, instance.runtime_params) != side:
            continue
        key = state_unit_key(instance)
        if key not in units:
            units[key] = []
            order.append(key)
        units[key].append(instance)
    if max_count is not None:
        order = order[:max_count]
    candidates = []
    for key in order:
        candidates.extend(units[key])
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
        # 按状态单元（标签 + 批次）处理：一个单元占一个名额，命中则整组
        # 移除；组内任一成员许可不通过则整组保留（不拆散同一个状态）。
        units: dict[tuple, list] = {}
        for instance in select_states(
            context,
            owner_id,
            side=side,
            state_ids=state_ids,
        ):
            units.setdefault(state_unit_key(instance), []).append(instance)
        for members in units.values():
            if max_count is not None and removed_for_owner >= max_count:
                break
            if not all(
                permission_granted(context, member, request)
                for member in members
            ):
                continue
            removed_any = False
            for member in members:
                if remove_instance(context, systems, member, request) is not None:
                    removed.append(member.instance_id)
                    removed_any = True
            if removed_any:
                removed_for_owner += 1
    return removed
