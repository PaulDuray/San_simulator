# -*- coding:utf-8 -*-
"""状态分类与来源类型解析（状态说明 2026-10）。"""

from __future__ import annotations

from .skill_runtime import SkillSlot


# 硬控制类状态（用于状态信息与战报/接口的“是否控制”）。
CONTROL_STATE_IDS = frozenset(
    {
        "stun",
        "disarm",
        "silence",
        "confusion",
        "taunt",
        "provoke",
        "capture",
        "intimidation",
        "ambush",
        "chain_link",
        # 恐惧（v4.92，本地扩展）：压制初始概率<1.0 的主动效果。
        "fear",
    }
)


def is_control_state(state_id: str) -> bool:
    return state_id in CONTROL_STATE_IDS


def resolve_source_skill_type(
    context,
    *,
    source_id: str | None,
    source_skill_id: str | None,
    source_skill_slot: SkillSlot | None,
) -> str | None:
    """解析状态来源类型：被动/指挥/装备/主动/突击/兵种/阵法等。"""

    if source_id is not None and isinstance(source_skill_slot, SkillSlot):
        runtime = context.skill_runtimes.get(source_id, source_skill_slot)
        if runtime is not None:
            return runtime.definition.skill_type.value
    if source_skill_id:
        if source_skill_id.startswith("bond:"):
            return "BOND"
        if source_skill_id.startswith("equipment"):
            return "EQUIPMENT"
    return None
