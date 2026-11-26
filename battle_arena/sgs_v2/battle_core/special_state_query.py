# -*- coding:utf-8 -*-
"""special_state_query - 通用特殊状态的能力查询（方案A中央查询）。

功能性禁用（缴械/震慑/禁疗/技穷）不再要求引擎消费点只认官方状态：
消费点通过本模块查询 ``持有者是否被某类禁用生效``，官方状态与携带
``control`` 原语的特殊状态（鸭子类型 ``special_effects``）统一裁决。

控制语义：
- 官方状态沿用各自时钟（如震慑的 remaining_blocks 机会消耗、缴械的
  block_probability 掷骰）；
- 特殊状态的控制原语无独立时钟：生效即禁用（概率已在施加时结算）。
"""

from __future__ import annotations

from typing import Iterable

EFFECT_KIND_CONTROL = "control"


def iter_effective_special_effects(context, policy, owner_id) -> Iterable:
    """遍历持有者生效中的特殊状态效果项。"""

    if policy is None:
        return
    for instance in context.states.states_of(owner_id):
        effects = getattr(instance.runtime_params, "special_effects", None)
        if not effects:
            continue
        checker = getattr(policy, "is_effective", None)
        if checker is not None:
            if not checker(context, instance):
                continue
        elif not policy.evaluate_state(context, instance).effective:
            continue
        for effect in effects:
            yield effect


def special_control_blocks(
    context, policy, owner_id: str, control_type: str
) -> bool:
    """持有者身上是否有生效中的 ``control`` 原语匹配该禁用类型。"""

    for effect in iter_effective_special_effects(context, policy, owner_id):
        if (
            getattr(effect, "kind", None) == EFFECT_KIND_CONTROL
            and getattr(effect, "control_type", None) == control_type
        ):
            return True
    return False


def params_control_types(params) -> frozenset[str]:
    """读取单条状态参数携带的禁用类型集合（用于转换/激活映射）。"""

    effects = getattr(params, "special_effects", None)
    if not effects:
        return frozenset()
    return frozenset(
        getattr(effect, "control_type", None)
        for effect in effects
        if getattr(effect, "kind", None) == EFFECT_KIND_CONTROL
        and getattr(effect, "control_type", None)
    )
