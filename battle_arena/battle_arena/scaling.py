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
    NATIVE_CHANCE_FIELDS,
    NATIVE_CHANCE_PARAM_FIELDS,
    STATE_EFFECT_CHANCE_FIELDS,
    AttributeScaling,
    ScalingGroup,
)
from .targeting import UNIT_STATS_KEY  # noqa: E402


def _numeric(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0.0
    return float(value)


# builder 构建战斗时把引擎 AttributeSystem 登记进 context.metadata
# （2026-11-28 实时属性口径）：unit_attribute_value 由此读到含属性
# 增减状态的实际值；未登记（部分引擎直连测试）时回退基础值，行为不变。
ATTRIBUTE_SYSTEM_KEY = "arena_attribute_system"
# 实时属性缓存（v4.58 性能）：按状态事件世代失效——任何状态施加/刷新/
# 到期/移除/转移/消耗/压制/恢复都会使缓存作废（builder 订阅失效钩子）。
# key = (unit_id, 属性大写名) → 实时值。
ATTRIBUTE_CACHE_KEY = "_attr_cache"
ATTRIBUTE_CACHE_GEN_KEY = "_attr_cache_gen"


def _attr_cache(context):
    """取当前世代的实时属性缓存 dict（世代不匹配时重置）。

    世代未登记（引擎直连测试）时返回 None——调用方跳过缓存。
    """

    metadata = context.metadata
    generation = metadata.get(ATTRIBUTE_CACHE_GEN_KEY)
    if generation is None:
        return None
    cache = metadata.get(ATTRIBUTE_CACHE_KEY)
    if not isinstance(cache, dict) or cache.get("_gen") != generation:
        cache = {"_gen": generation}
        metadata[ATTRIBUTE_CACHE_KEY] = cache
    return cache


def context_attribute_system(context):
    """从 context.metadata 取登记的引擎 AttributeSystem（可能为 None）。"""

    if context is None:
        return None
    metadata = getattr(context, "metadata", None)
    if not metadata:
        return None
    return metadata.get(ATTRIBUTE_SYSTEM_KEY)


def _live_attribute(attribute_system, context, unit, key: str) -> float | None:
    """经引擎 AttributeSystem 读实时属性；读不到返回 None。"""

    if attribute_system is None:
        return None
    if key == "HIGHEST_ATTRIBUTE":
        values = [
            attribute_system.get_attribute(context, unit, name)
            for name in ("attack", "defense", "speed", "intelligence")
        ]
        return max(float(value or 0.0) for value in values)
    if key == "COMBAT_TOTAL":
        return sum(
            float(attribute_system.get_attribute(context, unit, name) or 0.0)
            for name in ("attack", "defense", "speed", "intelligence")
        )
    if key == "HIGHER_OF_ATTACK_AND_INTELLIGENCE":
        return max(
            float(attribute_system.get_attribute(context, unit, "attack") or 0.0),
            float(attribute_system.get_attribute(context, unit, "intelligence") or 0.0),
        )
    if key in ("ATTACK", "DEFENSE", "SPEED", "INTELLIGENCE"):
        value = attribute_system.get_attribute(context, unit, key.lower())
        if value is not None:
            return float(value)
    if key in (
        "SPEED_DIFFERENCE",
        "INTELLIGENCE_DIFFERENCE",
        "DEFENSE_DIFFERENCE",
    ):
        # 没有对照单位时退化为自身实时值；具体动作会显式传入双方差值。
        name = {
            "SPEED_DIFFERENCE": "speed",
            "INTELLIGENCE_DIFFERENCE": "intelligence",
            "DEFENSE_DIFFERENCE": "defense",
        }[key]
        value = attribute_system.get_attribute(context, unit, name)
        if value is not None:
            return float(value)
    return None


def unit_attribute_value(context, unit, attribute: str) -> float:
    """读取单位**实时属性**（2026-11-28 口径：含属性增减状态的实际值）。

    计算伤害、概率等数值一律用本函数；只有"属性增减状态的增减数值"
    用 `unit_base_attribute_value`（见 CUSTOM_SKILLS 4.4.1）。
    魅力/政治来自 context.metadata 的属性表；LEVEL / TROOPS 本就是实时值。
    """

    key = str(attribute).upper()
    if key in (
        "ATTACK",
        "DEFENSE",
        "SPEED",
        "INTELLIGENCE",
        "HIGHEST_ATTRIBUTE",
        "COMBAT_TOTAL",
        "HIGHER_OF_ATTACK_AND_INTELLIGENCE",
    ):
        # 热点读取：走世代缓存（状态事件失效）。
        cache = _attr_cache(context)
        cache_key = (unit.unit_id, key)
        if cache is not None and cache_key in cache:
            return cache[cache_key]
        live = _live_attribute(
            context_attribute_system(context), context, unit, key
        )
        if live is None:
            live = unit_base_attribute_value(context, unit, attribute)
        if cache is not None:
            cache[cache_key] = live
        return live
    live = _live_attribute(
        context_attribute_system(context), context, unit, key
    )
    if live is not None:
        return live
    return unit_base_attribute_value(context, unit, attribute)


def unit_base_attribute_value(context, unit, attribute: str) -> float:
    """读取单位**基础属性**（不含属性增减状态修正）。

    仅用于计算属性增减/偷取状态的增减数值（国之桢干统率 20%、雁行阵
    偷取等）；其余数值计算请用 `unit_attribute_value`（实时）。
    """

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
    """读取战斗中的当前有效属性；有 AttributeSystem 时包含状态与装备修正。

    与 `unit_attribute_value` 同义（实时口径）；保留 attribute_system
    显式传参的旧签名，供 context 未登记 AttributeSystem 的场景使用。
    """

    system = attribute_system or context_attribute_system(context)
    if system is not None:
        live = _live_attribute(system, context, unit, str(attribute).upper())
        if live is not None:
            return live
    return unit_base_attribute_value(context, unit, attribute)


ScalingLike = "AttributeScaling | ScalingGroup | tuple | list | None"


def scaling_group_value(
    context,
    unit,
    scaling,
    *,
    value_of=None,
) -> float:
    """缩放声明的统一求值入口（v4.72）：返回**一个倍率**。

    接受 ``None``（恒 1.0）、单个 ``AttributeScaling``、``ScalingGroup``
    （``combine`` = add 相加 / multiply 相乘），以及裸 tuple / list
    （视为相加——兼容直接构造 tuple 传入的既有调用与测试）。

    每个 factor 仍是 ``((属性值 + a) / b) × c``（下限 0）；本函数只把各
    factor 合成倍率，``原值 × 倍率 + 加成`` 再夹 cap / floor 的顺序由各
    消费点负责。

    ``value_of(unit, attribute) -> float`` 决定属性怎么取（实时值 / 基础值 /
    差值特判等），缺省读实时属性 ``unit_attribute_value``。各消费点必须沿用
    自己原有的取值口径传入。
    """

    if scaling is None:
        return 1.0
    if value_of is None:
        def value_of(unit_, attribute_):
            return unit_attribute_value(context, unit_, attribute_)
    if isinstance(scaling, AttributeScaling):
        return scaling.factor(value_of(unit, scaling.attribute))
    if isinstance(scaling, ScalingGroup):
        group = scaling
    elif isinstance(scaling, (tuple, list)):
        if not scaling:
            return 1.0
        group = ScalingGroup(factors=tuple(scaling), combine="add")
    elif hasattr(scaling, "factor") and hasattr(scaling, "attribute"):
        # 鸭子类型：带 .attribute / .factor(value) 的单个 factor（测试与
        # 部分调用点直接构造的轻量对象），按单 factor 处理。
        return scaling.factor(value_of(unit, scaling.attribute))
    else:
        raise TypeError(f"unsupported scaling declaration: {type(scaling)!r}")
    return group.combine_factors(
        factor.factor(value_of(unit, factor.attribute))
        for factor in group.factors
    )


def scaling_factor(
    context, unit, scaling,
) -> float:
    if scaling is None:
        return 1.0
    return scaling_group_value(context, unit, scaling)


def _factor_at(
    context,
    unit,
    scalings,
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


def _bounded(value: float, floor, cap) -> float:
    """概率上下限（v4.61）：先 floor 再 cap。"""

    if floor is not None:
        value = max(float(floor), value)
    if cap is not None:
        value = min(float(cap), value)
    return value


def _state_spec_at(group, index: int):
    """取第 index 个效果对应的状态声明（非状态效果 / 未登记时为 None）。"""

    specs = getattr(group, "state_specs", ())
    if not specs:
        return None
    return specs[index % len(specs)]


def _chance_bounds(state_spec, field_name: str) -> tuple:
    """读取状态声明里某概率字段的 (floor, cap)（v4.61 统一写法）。"""

    if state_spec is None:
        return (None, None)
    return (
        getattr(state_spec, f"{field_name}_floor", None),
        getattr(state_spec, f"{field_name}_cap", None),
    )


def _chance_factor_at(context, unit, scalings, index: int) -> float:
    """概率缩放倍率：对象或数组（倍率相加，v4.61）。"""

    if not scalings:
        return 1.0
    from .chance import chance_factor_sum  # 延迟导入：chance 依赖本模块

    return chance_factor_sum(context, unit, scalings[index % len(scalings)])


def _apply_native_chance(
    param_updates: dict,
    params,
    state_spec,
    field_name: str,
    context,
    unit,
    *,
    extra_factor: float = 1.0,
    fallback_scaling=None,
) -> None:
    """状态原生概率字段的 scaling / cap / floor 按施加者属性求值并冻结。

    ``fallback_scaling``：该字段未写自身 ``_scaling`` 时沿用的缩放
    （金囊奇偶判定概率沿用状态声明的 ``chance_scaling``）。
    """

    from .chance import resolve_chance  # 延迟导入：chance 依赖本模块

    # 基础值：优先取状态声明（施加者写明的值），否则取参数类的缺省值。
    param_field = NATIVE_CHANCE_PARAM_FIELDS.get(field_name, field_name)
    current = getattr(state_spec, field_name, None)
    if current is None:
        current = getattr(params, param_field, None)
    if current is None:
        return
    scaling = getattr(state_spec, f"{field_name}_scaling", None)
    if scaling is None:
        scaling = fallback_scaling
    floor, cap = _chance_bounds(state_spec, field_name)
    if scaling is None and floor is None and cap is None and extra_factor == 1.0:
        return
    factor = _chance_factor_at(context, unit, (scaling,), 0) * extra_factor
    param_updates[param_field] = resolve_chance(
        current, factor, floor=floor, cap=cap
    )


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
            effect_factor = _chance_factor_at(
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
            # v4.61：状态声明里的 effect_chance_cap / effect_chance_floor 在
            # 此执行（此前原生路径只缩放不截取，cap 被静默丢弃）。
            state_spec = _state_spec_at(group, index)
            effect_floor, effect_cap = _chance_bounds(
                state_spec, "effect_chance"
            )
            if (
                base_effect_chance is not None
                and (
                    effect_factor != 1.0
                    or effect_chance_bonus != 0.0
                    or effect_floor is not None
                    or effect_cap is not None
                )
                and spec.state_id in STATE_EFFECT_CHANCE_FIELDS
                and params is not None
            ):
                field_name = STATE_EFFECT_CHANCE_FIELDS[spec.state_id]
                current = getattr(params, field_name, None)
                if current is not None:
                    scaled_effect_chance = _bounded(
                        float(current) * effect_factor
                        + _bonus_total(effect_chance_bonus, context, unit),
                        effect_floor,
                        effect_cap,
                    )
                    param_updates[field_name] = _clamp_probability(
                        scaled_effect_chance
                    )

            if spec.state_id == "chain_link" and params is not None:
                # 铁索连环（本地口径）：反馈/治疗比例的智力缩放因子在施加时
                # 冻结进状态参数。v4.71 起读各自的专用键 rate_scaling /
                # heal_ratio_scaling（此前误借 output / effect_chance 通道）。
                param_updates["ratio_factor"] = (
                    scaling_factor(context, unit, state_spec.rate_scaling)
                    if state_spec is not None
                    and state_spec.rate_scaling is not None
                    else 1.0
                )
                param_updates["heal_factor"] = (
                    scaling_factor(context, unit, state_spec.heal_ratio_scaling)
                    if state_spec is not None
                    and state_spec.heal_ratio_scaling is not None
                    else 1.0
                )

            if spec.state_id == "guard" and params is not None:
                # 援护（本地口径）：净化概率的智力缩放在施加时冻结。
                # v4.71 起只读专用键 dispel_chance_scaling（v4.61 引入）——
                # output_scaling 借用通道已废弃（解析期直接报错）。
                _apply_native_chance(
                    param_updates, params, state_spec, "dispel_chance",
                    context, unit,
                )
            if state_spec is not None and params is not None:
                # 原生概率参数（金囊奇偶判定 / 跳过准备）的 scaling / cap /
                # floor（v4.61），施加时冻结。金囊的奇偶判定概率未写自身缩放
                # 时沿用状态声明的 chance_scaling——与 JSON 动作路径同口径
                # （v4.61 修复：原生路径此前完全不缩放，锦囊妙计"奇数 32% /
                # 偶数 75%（受智力影响）"一直按裸数值结算）。
                for field_name in NATIVE_CHANCE_FIELDS.get(spec.state_id, ()):
                    if field_name == "dispel_chance":
                        continue
                    _apply_native_chance(
                        param_updates, params, state_spec, field_name,
                        context, unit,
                        fallback_scaling=(
                            getattr(state_spec, "chance_scaling", None)
                            if spec.state_id == "jin_nang"
                            and field_name in (
                                "trigger_chance_odd", "trigger_chance_even"
                            )
                            else None
                        ),
                    )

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
        factor = _chance_factor_at(
            context, unit, group.chance_scalings, index
        )
        bonus = _bonus_total(
            _bonus_at(group.chance_bonuses, index), context, unit
        )
        floor, cap = _chance_bounds(_state_spec_at(group, index), "chance")
        values.append(
            _clamp_probability(_bounded(chance * factor + bonus, floor, cap))
        )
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
        factor = _chance_factor_at(
            context, unit, group.effect_chance_scalings, index
        )
        bonus = _bonus_total(
            _bonus_at(group.effect_chance_bonuses, index), context, unit
        )
        floor, cap = _chance_bounds(
            _state_spec_at(group, index), "effect_chance"
        )
        values.append(
            _clamp_probability(_bounded(chance * factor + bonus, floor, cap))
        )
    return tuple(values)
