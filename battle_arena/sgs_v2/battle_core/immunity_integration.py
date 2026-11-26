# -*- coding:utf-8 -*-
"""immunity_integration - 通用免疫状态（方案A中央查询）。

持有 ``immunity`` 状态（或携带 ``immunity`` 效果原语的通用特殊状态）的
单位，在目标状态**新施加**时被拦截（模仿刚毅/洞察的施加拦截模式；
不做已有状态净化——"免疫"语义只阻止新的落地）。

鸭子类型约定（与 special_state_query 一致）：
- 独立状态：``runtime_params.immune_states`` 为状态 ID 元组；
- 特殊状态效果：``special_effects`` 中 ``kind == "immunity"`` 的条目，
  ``immune_states`` 元组。
"""

from __future__ import annotations

from typing import Iterable

EFFECT_KIND_IMMUNITY = "immunity"

IMMUNITY_PROTECTION_RULE_ID = "ARENA_IMMUNITY_PROTECTION"


def _iter_immune_state_lists(context, policy, owner_id: str) -> Iterable[tuple]:
    """遍历持有者生效中的免疫清单（独立状态参数 + 特殊状态效果）。"""

    if policy is None:
        return
    for instance in context.states.states_of(owner_id):
        params = instance.runtime_params
        # 独立免疫状态（ImmunityStateParams）。
        immune_states = getattr(params, "immune_states", None)
        if immune_states:
            checker = getattr(policy, "is_effective", None)
            if checker is not None:
                if not checker(context, instance):
                    continue
            elif not policy.evaluate_state(context, instance).effective:
                continue
            yield tuple(immune_states)
        # 通用特殊状态效果原语。
        effects = getattr(params, "special_effects", None)
        if not effects:
            continue
        checker = getattr(policy, "is_effective", None)
        if checker is not None:
            if not checker(context, instance):
                continue
        elif not policy.evaluate_state(context, instance).effective:
            continue
        for effect in effects:
            if getattr(effect, "kind", None) != EFFECT_KIND_IMMUNITY:
                continue
            effect_states = getattr(effect, "immune_states", None)
            if effect_states:
                yield tuple(effect_states)


def immunity_blocks_application(
    context,
    state_effectiveness_policy,
    owner_id: str,
    state_id: str,
) -> bool:
    """持有者是否免疫该状态（新施加拦截判定）。"""

    if not state_id:
        return False
    normalized = str(state_id).strip().lower()
    for immune_states in _iter_immune_state_lists(
        context, state_effectiveness_policy, owner_id
    ):
        if normalized in tuple(str(item).lower() for item in immune_states):
            return True
    return False
