# -*- coding:utf-8 -*-
"""scaling - 属性对战法数值的影响。

配置示例::

    "damage": {
      "coefficient": 1.0,
      "scaling": {"attribute": "INTELLIGENCE", "a": 50, "b": 50, "c": 1}
    }

倍率公式为 ``((属性值 + a) / b) × c``；配置 scaling 时 ``a`` / ``b`` 必填，
``b`` 必须大于 0，``c`` 省略时默认 1 且不能为 0。``a`` 可以为负数；为小数时
按 ``ceil(a)`` 向上取整。最终倍率最低为 0；概率类结果再 clamp 到 [0, 1]。
不写 scaling 时倍率恒为 1。状态相关数值在施加时计算，因此状态触发概率、
持续伤害系数不会在后续触发时随施法者属性变化（施加时冻结）。

PASSIVE / COMMAND 等战前战法的伤害在战前准备时缩放；如果它们施加状态，
状态效果则在状态施加时（解析并立即执行的那一刻）缩放。
"""

from __future__ import annotations

from dataclasses import replace

from .bootstrap import ensure_engine_on_path

ensure_engine_on_path()

from sgs_v2.battle_core.skill_definition import (  # noqa: E402
    ApplyStateSkillEffectSpec,
    DamageSkillEffectSpec,
)

from .activation_rules import ArenaActivationRateParams  # noqa: E402
from .action_specs import sum_bonuses  # noqa: E402
from .config import (  # noqa: E402
    ARENA_MODIFIER_STATE_IDS,
    STATE_EFFECT_CHANCE_FIELDS,
    AttributeScaling,
)
from .targeting import UNIT_STATS_KEY  # noqa: E402


def _numeric(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0.0
    return float(value)


def unit_attribute_value(context, unit, attribute: str) -> float:
    """读取单位当前属性；魅力/政治来自 context.metadata 的属性表。"""

    if attribute == "LEVEL":
        return float(unit.level)
    if attribute == "TROOPS":
        return float(unit.troops)
    if attribute == "COMBAT_TOTAL":
        return sum(
            _numeric(getattr(unit, key, 0.0))
            for key in ("attack", "defense", "speed", "intelligence")
        )
    if attribute == "HIGHEST_ATTRIBUTE":
        return max(
            _numeric(getattr(unit, key, 0.0))
            for key in ("attack", "defense", "speed", "intelligence")
        )
    if attribute == "HIGHER_OF_ATTACK_AND_INTELLIGENCE":
        return max(
            _numeric(getattr(unit, "attack", 0.0)),
            _numeric(getattr(unit, "intelligence", 0.0)),
        )
    if attribute == "SPEED_DIFFERENCE":
        # 没有对照单位时退化为自身速度；触发器会显式传入双方速度差。
        return _numeric(getattr(unit, "speed", 0.0))
    if attribute == "INTELLIGENCE_DIFFERENCE":
        # 没有对照单位时退化为自身智力；具体伤害动作会在目标上计算差值。
        return _numeric(getattr(unit, "intelligence", 0.0))
    if attribute == "DEFENSE_DIFFERENCE":
        # 没有对照单位时退化为自身统率；具体伤害动作会在目标上计算差值。
        return _numeric(getattr(unit, "defense", 0.0))
    if attribute in ("CHARISMA", "POLITICS"):
        stats = (context.metadata.get(UNIT_STATS_KEY) or {}).get(
            unit.unit_id
        ) or {}
        return _numeric(stats.get(attribute.lower()))
    if attribute == "ATTACK":
        return _numeric(unit.attack)
    if attribute == "DEFENSE":
        return _numeric(unit.defense)
    if attribute == "SPEED":
        return _numeric(unit.speed)
    if attribute == "INTELLIGENCE":
        return _numeric(unit.intelligence)
    raise ValueError(f"unknown scaling attribute: {attribute}")


def effective_unit_attribute_value(
    context, unit, attribute: str, attribute_system=None
) -> float:
    """读取战斗中的当前有效属性；有 AttributeSystem 时包含状态与装备修正。"""

    if attribute_system is not None:
        key = str(attribute).upper()
        if key == "HIGHEST_ATTRIBUTE":
            values = [
                attribute_system.get_attribute(context, unit, name)
                for name in ("attack", "defense", "speed", "intelligence")
            ]
            return max(float(value or 0.0) for value in values)
        if key in ("ATTACK", "DEFENSE", "SPEED", "INTELLIGENCE"):
            value = attribute_system.get_attribute(context, unit, key.lower())
            if value is not None:
                return float(value)
    return unit_attribute_value(context, unit, attribute)


def scaling_factor(
    context, unit, scaling: AttributeScaling | None
) -> float:
    if scaling is None:
        return 1.0
    return scaling.factor(unit_attribute_value(context, unit, scaling.attribute))


def _factor_at(
    context,
    unit,
    scalings: tuple[AttributeScaling | None, ...],
    index: int,
) -> float:
    if not scalings:
        return 1.0
    return scaling_factor(context, unit, scalings[index % len(scalings)])


def _clamp_probability(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


# 与 builder.py 中的 metadata 键保持一致。
SKIN_FLAGS_KEY = "arena_skin_flags"


def _skin_flags(context, unit) -> tuple[bool, bool]:
    flags = (getattr(context, "metadata", None) or {}).get(SKIN_FLAGS_KEY)
    if not flags:
        return (False, False)
    return flags.get(getattr(unit, "unit_id", None), (False, False))


def _bonus_total(bonuses, context, unit) -> float:
    """求一个来源加成数组的总贡献（进阶 + 典藏 + 动态）。"""

    if not bonuses:
        return 0.0
    collection_skin, dynamic_skin = _skin_flags(context, unit)
    return sum_bonuses(
        bonuses,
        advancement_stars=float(
            getattr(unit, "advancement_stars", 0) or 0
        ),
        collection_skin=collection_skin,
        dynamic_skin=dynamic_skin,
    )


def _bonus_at(bonuses: tuple, index: int):
    return bonuses[index % len(bonuses)] if bonuses else ()


def scale_effect_specs(
    effect_specs,
    group,
    *,
    context,
    unit,
    scale_damage: bool = True,
    scale_states: bool = True,
):
    """按施法者当前属性缩放一组效果规格。

    - 伤害：缩放 ``coefficient``；
    - 状态：缩放持续伤害 ``continuous_damage_coefficient``、状态幅度与原生触发概率。

    战前战法可以只缩放伤害（``scale_states=False``），状态部分延迟到状态施加时
    再调用本函数。
    """

    result: list[object] = []
    for index, spec in enumerate(effect_specs):
        if isinstance(spec, DamageSkillEffectSpec):
            if not scale_damage:
                result.append(spec)
                continue
            factor = _factor_at(
                context, unit, group.damage_scalings, index
            )
            result.append(
                spec
                if factor == 1.0
                else replace(spec, coefficient=spec.coefficient * factor)
            )
            continue

        if isinstance(spec, ApplyStateSkillEffectSpec):
            if not scale_states:
                result.append(spec)
                continue
            output_factor = _factor_at(
                context, unit, group.output_scalings, index
            )
            effect_factor = _factor_at(
                context, unit, group.effect_chance_scalings, index
            )
            updates: dict[str, object] = {}
            params = spec.runtime_params
            param_updates: dict[str, object] = {}

            if (
                spec.continuous_damage_coefficient is not None
                and output_factor != 1.0
            ):
                updates["continuous_damage_coefficient"] = (
                    spec.continuous_damage_coefficient * output_factor
                )

            # 增减伤/发动率等状态的幅度也属于"状态输出"。
            rate_bonus = _bonus_at(group.rate_bonuses, index)
            if (
                params is not None
                and hasattr(params, "rate")
                and (output_factor != 1.0 or rate_bonus != 0.0)
            ):
                current_rate = _numeric(getattr(params, "rate", 0.0))
                scaled_rate = current_rate * output_factor
                if spec.state_id in ARENA_MODIFIER_STATE_IDS:
                    scaled_rate += _bonus_total(rate_bonus, context, unit)
                if isinstance(params, ArenaActivationRateParams):
                    scaled_rate = _clamp_probability(scaled_rate)
                param_updates["rate"] = scaled_rate

            base_effect_chance = (
                group.effect_chances[index % len(group.effect_chances)]
                if group.effect_chances
                else None
            )
            effect_chance_bonus = _bonus_at(
                group.effect_chance_bonuses, index
            )
            if (
                base_effect_chance is not None
                and (effect_factor != 1.0 or effect_chance_bonus != 0.0)
                and spec.state_id in STATE_EFFECT_CHANCE_FIELDS
                and params is not None
            ):
                field_name = STATE_EFFECT_CHANCE_FIELDS[spec.state_id]
                current = getattr(params, field_name, None)
                if current is not None:
                    scaled_effect_chance = (
                        float(current) * effect_factor
                        + _bonus_total(effect_chance_bonus, context, unit)
                    )
                    param_updates[field_name] = _clamp_probability(
                        scaled_effect_chance
                    )

            if spec.state_id == "chain_link" and params is not None:
                # 铁索连环（本地口径）：反馈/治疗比例的智力缩放因子在施加时
                # 冻结进状态参数（复用本效果已算好的 output/effect 缩放因子）。
                param_updates["ratio_factor"] = output_factor
                param_updates["heal_factor"] = effect_factor

            if spec.state_id == "guard" and params is not None:
                # 援护（本地口径）：净化概率的智力缩放因子在施加时冻结。
                param_updates["dispel_factor"] = output_factor

            if param_updates and params is not None:
                updates["runtime_params"] = replace(params, **param_updates)

            result.append(replace(spec, **updates) if updates else spec)
            continue

        result.append(spec)

    return tuple(result)


def scale_state_chances(group, *, context, unit) -> tuple[float, ...]:
    """返回本次施放的逐效果状态施加概率（已乘属性倍率）。"""

    values = []
    for index, chance in enumerate(group.chances):
        factor = _factor_at(context, unit, group.chance_scalings, index)
        bonus = _bonus_total(
            _bonus_at(group.chance_bonuses, index), context, unit
        )
        values.append(_clamp_probability(chance * factor + bonus))
    return tuple(values)


def scale_effect_chances(group, *, context, unit) -> tuple[float | None, ...]:
    """返回本次施放的逐效果触发概率（非原生状态由闸门使用）。

    原生概率状态（缴械/规避/急救/休整/会心/奇谋）已在上面的参数缩放中处理，
    这里也返回缩放值仅用于记录；调度器只会为非原生状态设置覆盖。
    """

    values: list[float | None] = []
    for index, chance in enumerate(group.effect_chances):
        if chance is None:
            values.append(None)
            continue
        factor = _factor_at(
            context, unit, group.effect_chance_scalings, index
        )
        bonus = _bonus_total(
            _bonus_at(group.effect_chance_bonuses, index), context, unit
        )
        values.append(_clamp_probability(chance * factor + bonus))
    return tuple(values)
