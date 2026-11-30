# -*- coding:utf-8 -*-
"""chance - 概率类字段的统一求值（v4.61，2026-11-28 用户口径）。

所有概率类基键 ``X``（chance / chance_all / effect_chance / iteration_chance /
trigger_chance_odd / skip_prepare_chance / dispel_chance / activation_chance /
prepare_hasten.chance / removable_roll.chance / pierce_on_damage.chance）
统一支持三个兄弟键：

- ``X_scaling``：``{"attribute", "a", "b", "c"}`` 或其数组——倍率 =
  ((属性 + a) / b) × c；数组时各倍率**相加**（与触发器 chance_scaling
  同口径）；
- ``X_cap``：上限；``X_floor``：下限（均在 [0, 1] 内，floor ≤ cap）。

最终概率 = clamp(min(cap, max(floor, X × Σ倍率 + 加成)), 0, 1)：先缩放、
再加来源加成（进阶 / 典藏 / 动态），然后 floor、cap，最后截到 [0, 1]。
缩放读执行者的**实时属性**。

掷骰由各调用点自行完成（沿用"概率 < 1 才掷"的既有随机数序列）。
"""

from __future__ import annotations

from .scaling import unit_attribute_value


def chance_factor_sum(context, unit, scaling, *, value_of=None) -> float:
    """``scaling`` 为 None / 单个 AttributeScaling / 其数组（倍率相加）。

    ``value_of(unit, attribute)`` 可覆盖属性取值函数（缺省读实时属性
    ``scaling.unit_attribute_value``），用于需要 HIGHEST / COMBAT_TOTAL 等
    复合属性的场合。
    """

    if scaling is None:
        return 1.0
    if value_of is None:
        def value_of(unit_, attribute_):
            return unit_attribute_value(context, unit_, attribute_)
    if isinstance(scaling, (tuple, list)):
        if not scaling:
            return 1.0
        return sum(
            item.factor(value_of(unit, item.attribute)) for item in scaling
        )
    return scaling.factor(value_of(unit, scaling.attribute))


def resolve_chance(
    value, factor_sum: float = 1.0, *bonuses, floor=None, cap=None
) -> float:
    """``value × factor_sum`` 后按声明顺序逐个加 ``bonuses``，再 floor / cap。"""

    chance = float(value) * factor_sum
    for bonus in bonuses:
        chance += bonus
    if floor is not None:
        chance = max(float(floor), chance)
    if cap is not None:
        chance = min(float(cap), chance)
    return max(0.0, min(1.0, chance))


def unit_chance(
    context, unit, value, scaling=None, *bonuses, floor=None, cap=None
) -> float:
    """按 ``unit`` 的实时属性求最终概率（各概率判定点的统一入口）。"""

    return resolve_chance(
        value,
        chance_factor_sum(context, unit, scaling),
        *bonuses,
        floor=floor,
        cap=cap,
    )
