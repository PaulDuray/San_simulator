# -*- coding:utf-8 -*-
"""state_scaling - 战前战法（PASSIVE/COMMAND 等）的状态属性缩放。

需求语义：

- PASSIVE/COMMAND 的**非状态效果**（例如伤害）在战前准备阶段按当时属性缩放；
- 如果它们施加状态，状态效果按**状态施加时**的属性缩放，包括施加概率、
  触发概率、持续伤害系数和状态幅度。

引擎在战前阶段直接调用 ``SkillResolver.resolve``，紧接着执行返回的 Effect。
本模块包装 resolver：对非 ACTIVE/ASSAULT 战法，在每次解析时用施法者当前属性
缩放伤害与状态 spec，并把缩放后的状态概率写入框架概率表。这样战前战法的伤害
使用战前准备时属性，状态参数在解析/施加瞬间冻结，后续属性变化不会影响已经
生成的状态。
"""

from __future__ import annotations

from dataclasses import replace

from .bootstrap import ensure_engine_on_path

ensure_engine_on_path()

from sgs_v2.battle_core.skill_definition import (  # noqa: E402
    ApplyStateSkillEffectSpec,
    SkillType,
)

from .activation_rules import (  # noqa: E402
    ACTIVATION_CHANCE_MODIFIERS_KEY,
)
from .chance import unit_chance  # noqa: E402
from .config import STATE_EFFECT_CHANCE_FIELDS  # noqa: E402
from .scaling import (  # noqa: E402
    scale_effect_chances,
    scale_effect_specs,
    scale_state_chances,
)
from .state_chance import (  # noqa: E402
    CONFIGURED_EFFECT_CHANCES_KEY,
    ENGINE_STATE_CHANCES_KEY,
)

EFFECT_PLANS_KEY = "arena_effect_plans"


def _set_chance(
    context,
    metadata_key: str,
    *,
    unit_id: str,
    slot,
    skill_id: str,
    state_id: str,
    chance: float,
) -> None:
    table = context.metadata.setdefault(metadata_key, {})
    slot_value = int(slot) if slot is not None else None
    table[(unit_id, slot_value, skill_id, state_id)] = chance
    table[(unit_id, None, skill_id, state_id)] = chance


def _scale_runtime_definition(
    context,
    runtime,
    plan,
    unit,
):
    """按当前属性缩放战前战法的效果，并更新状态概率表。"""

    effect_specs = runtime.definition.effect_specs
    scaled_specs: list[object] = []
    offset = 0
    for group in plan.groups:
        group_size = len(group.effect_specs)
        group_specs = effect_specs[offset:offset + group_size]
        if len(group_specs) != group_size:
            # 运行时定义与计划不一致时保持原样，避免误缩放。
            return None

        scaled_specs.extend(
            scale_effect_specs(
                group_specs,
                group,
                context=context,
                unit=unit,
                scale_damage=True,
                scale_states=True,
            )
        )
        chances = scale_state_chances(group, context=context, unit=unit)
        effect_chances = scale_effect_chances(
            group, context=context, unit=unit
        )
        slot = runtime.skill_slot
        for index, spec in enumerate(group.effect_specs):
            if not isinstance(spec, ApplyStateSkillEffectSpec):
                continue
            _set_chance(
                context,
                ENGINE_STATE_CHANCES_KEY,
                unit_id=runtime.owner_id,
                slot=slot,
                skill_id=runtime.definition.skill_id,
                state_id=spec.state_id,
                chance=chances[index],
            )
            effect_chance = effect_chances[index]
            if (
                effect_chance is not None
                and spec.state_id not in STATE_EFFECT_CHANCE_FIELDS
            ):
                _set_chance(
                    context,
                    CONFIGURED_EFFECT_CHANCES_KEY,
                    unit_id=runtime.owner_id,
                    slot=slot,
                    skill_id=runtime.definition.skill_id,
                    state_id=spec.state_id,
                    chance=effect_chance,
                )
        offset += group_size

    return replace(runtime.definition, effect_specs=tuple(scaled_specs))


def install_state_scaling_gate(systems, context) -> None:
    """包装 SkillResolver，让战前战法的状态效果按施放时属性缩放。

    只处理非 ACTIVE/ASSAULT 的自定义战法；主动/突击的缩放由
    ``ActiveSkillScheduler`` 在施放时完成。
    """

    resolver = systems.skill_resolver
    if getattr(resolver, "_arena_state_scaling_gate", False):
        return

    original_resolve = resolver.resolve

    def gated_resolve(*args, **kwargs):
        if len(args) < 2:
            return original_resolve(*args, **kwargs)
        ctx, runtime = args[0], args[1]
        definition = runtime.definition
        if definition.skill_type in (SkillType.ACTIVE, SkillType.ASSAULT):
            return original_resolve(*args, **kwargs)
        if runtime.skill_slot is None:
            return original_resolve(*args, **kwargs)

        key = (
            f"{runtime.owner_id}:{int(runtime.skill_slot)}:"
            f"{definition.skill_id}"
        )
        plan = (ctx.metadata.get(EFFECT_PLANS_KEY) or {}).get(key)
        unit = ctx.get_unit(runtime.owner_id)
        if plan is None or unit is None:
            return original_resolve(*args, **kwargs)

        scaled_definition = _scale_runtime_definition(
            ctx, runtime, plan, unit
        )
        if scaled_definition is None:
            return original_resolve(*args, **kwargs)
        # 战法自身发动率的 scaling / cap / floor（v4.61）：战前 / 指挥 / 被动
        # 的发动判定在引擎 SkillResolver 内按 definition.activation_chance
        # 掷骰，这里按持有者实时属性改写（主动 / 突击见
        # activation_rules.effective_activation_chance）。
        modifiers = (ctx.metadata.get(ACTIVATION_CHANCE_MODIFIERS_KEY) or {}).get(
            definition.skill_id
        )
        if modifiers is not None and (
            modifiers.get("scaling") is not None
            or modifiers.get("cap") is not None
            or modifiers.get("floor") is not None
        ):
            scaled_definition = replace(
                scaled_definition,
                activation_chance=unit_chance(
                    ctx,
                    unit,
                    scaled_definition.activation_chance,
                    modifiers.get("scaling"),
                    floor=modifiers.get("floor"),
                    cap=modifiers.get("cap"),
                ),
            )

        scaled_runtime = replace(runtime, definition=scaled_definition)
        return original_resolve(
            ctx, scaled_runtime, *args[2:], **kwargs
        )

    resolver.resolve = gated_resolve  # type: ignore[method-assign]
    resolver._arena_state_scaling_gate = True
