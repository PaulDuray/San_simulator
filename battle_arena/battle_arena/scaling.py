# -*- coding:utf-8 -*-
"""scaling - 属性对战法数值的影响。

配置示例::

    "damage": {
      "coefficient": 1.0,
      "scaling": {"attribute": "INTELLIGENCE", "a": 50, "b": 50, "c": 1}
    }

倍率公式为 ``((属性值 + a) / b) × c``；配置 scaling 时 ``a`` / ``b`` 必填，
``b`` 必须大于 0，``c`` 省略时默认 1；``c=0`` 表示该 scaling 不生效
（不缩放直接读原始值，该项倍率按恒等 1 处理，2026-12-20 用户口径）。
``a`` 可以为负数；支持小数、直接参与计算（2026-11-17 起不再向上取整）。
最终倍率最低为 0；概率类结果再 clamp 到 [0, 1]。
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


# 枭姬（v5.35）的战前随机比例区间与全场缓存键。
RANDOM_RATIO_MIN = 0.10
RANDOM_RATIO_MAX = 0.50
_RANDOM_RATIO_CACHE_KEY = "arena_random_ratio_roll_10_50"


def _random_ratio_value(context) -> float:
    """枭姬的战前随机比例（10%-50%，每场战斗共用一次掷点）。

    掷点结果缓存在 ``context.metadata``（键 ``arena_random_ratio_roll_10_50``），
    同一场战斗里统率、速度等所有消费点取同一个值；缓存可用的掷点走
    ``context.random``（战斗唯一随机源）。context 无 metadata（引擎直连
    用例）时现场掷、不缓存；无随机源时返回区间下限。
    """

    metadata = getattr(context, "metadata", None)
    if isinstance(metadata, dict):
        cached = metadata.get(_RANDOM_RATIO_CACHE_KEY)
        if isinstance(cached, (int, float)) and not isinstance(cached, bool):
            return float(cached)
    random_service = getattr(context, "random", None)
    if random_service is None:
        return RANDOM_RATIO_MIN
    value = RANDOM_RATIO_MIN + (RANDOM_RATIO_MAX - RANDOM_RATIO_MIN) * float(
        random_service.random()
    )
    if isinstance(metadata, dict):
        metadata[_RANDOM_RATIO_CACHE_KEY] = value
    return value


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
    if key in (
        "ATTACK",
        "DEFENSE",
        "SPEED",
        "INTELLIGENCE",
        # v5.35（装备阶段返工）：政治 / 魅力实时值也经 AttributeSystem
        # 拉取（基值在 UnitRuntime 字段 + 生效中的属性状态合计，破坏封印
        # 自动回退）；引擎 unit.py 起字段后 get_attribute 才有值。
        "CHARISMA",
        "POLITICS",
    ):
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

    v4.87 起实时属性明文存储在 ``UnitRuntime.realtime_attributes``（状态
    变化即时重算），本函数经 ``AttributeSystem._get`` 直读存储（O(1)）；
    存储未初始化（引擎直连用例）回落现算。第一层世代读缓存已退役。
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
        live = _live_attribute(
            context_attribute_system(context), context, unit, key
        )
        if live is None:
            live = unit_base_attribute_value(context, unit, attribute)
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
    if attribute == "TROOPS_LOST":
        # v5.35（集智「受已损失兵力影响」）：已损失兵力占最大兵力的比例
        #（0-1）。因子写 a=1 / b=1 时倍率 = 1 + 比例——满员 1.0、
        # 已损失 100% 时 2.0（翻倍），中间线性内插。
        max_troops = getattr(unit, "max_troops", 0) or 0
        if max_troops <= 0:
            return 0.0
        lost = max_troops - float(unit.troops)
        return max(0.0, min(1.0, lost / float(max_troops)))
    if attribute == "RANDOM_RATIO":
        # v5.35（枭姬「魅力的 10%-50% 转为统率和速度」）：战前随机比例。
        # 每场战斗掷一次（缓存于 context.metadata），同场所有消费点
        #（统率、速度两个动作）共用同一掷点；元数据缺失（引擎直连）
        # 时现场掷、不缓存。
        return _random_ratio_value(context)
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

    每个 factor 仍是 ``((属性值 + a) / b) × c``（下限 0）；``c=0`` 的
    factor 表示该 scaling 不生效——不缩放直接读原始值，该项倍率按恒等
    1.0 处理（2026-12-20 用户口径；multiply 组里 disabled = 1.0，与
    0.0 完全不同）。本函数只把各 factor 合成倍率，``原值 × 倍率 + 加成``
    再夹 cap / floor 的顺序由各消费点负责。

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
        return _factor_multiplier(scaling, unit, value_of)
    if isinstance(scaling, ScalingGroup):
        group = scaling
    elif isinstance(scaling, (tuple, list)):
        if not scaling:
            return 1.0
        group = ScalingGroup(factors=tuple(scaling), combine="add")
    elif hasattr(scaling, "factor") and hasattr(scaling, "attribute"):
        # 鸭子类型：带 .attribute / .factor(value) 的单个 factor（测试与
        # 部分调用点直接构造的轻量对象），按单 factor 处理。
        return _factor_multiplier(scaling, unit, value_of)
    else:
        raise TypeError(f"unsupported scaling declaration: {type(scaling)!r}")
    return group.combine_factors(
        _factor_multiplier(factor, unit, value_of)
        for factor in group.factors
    )


def _factor_multiplier(scaling, unit, value_of) -> float:
    """单 factor 倍率；``c=0`` 视为该 scaling 不生效（恒等倍率 1.0）。

    AttributeScaling 是 frozen slots dataclass，``c`` 可直接读；鸭子类型
    路径用 ``getattr``（无 ``c`` 字段时按缺省 1 处理，行为不变）。
    """

    if getattr(scaling, "c", 1) == 0:
        return 1.0
    return scaling.factor(value_of(unit, scaling.attribute))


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








