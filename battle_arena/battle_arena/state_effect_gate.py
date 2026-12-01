# -*- coding:utf-8 -*-
"""state_effect_gate - 所有状态的“触发时生效概率”统一闸门。

引擎通过 ``StateEffectivenessPolicy.evaluate_state`` 判断一个状态当前是否
生效；控制、闪避、持续伤害、恢复、伤害修正等检查都会走这里。框架在该方法
外层增加一次独立的概率判定：

- 未配置 ``effect_chance`` 的状态完全按原逻辑生效（等价于 1.0）；
- 配置了 ``effect_chance < 1`` 的状态，每次生效检查独立掷骰；
- 同一状态在同一次事件窗口内只掷一次，避免一次行动内多个内部查询反复掷骰。

默认不启用；``build_battle`` 会为当前 BattleContext 打开开关。除
``StateEffectivenessPolicy`` 外，Stage9 中少数直接读状态表的方法也会补一层闸门。
"""

from __future__ import annotations

import dataclasses

from .bootstrap import ensure_engine_on_path

ensure_engine_on_path()

from sgs_v2.battle_core.state_effectiveness import (  # noqa: E402
    InactivityCause,
    LocalRuleCauseRef,
    StateEffectivenessDecision,
    StateEffectivenessPolicy,
    StateEffectivenessStatus,
)
from sgs_v2.battle_core.stage9_state_runtime import Stage9StateRuntime  # noqa: E402
from sgs_v2.battle_core.state_instance import StateInstance  # noqa: E402

# instance_id -> effect_chance
ARENA_EFFECT_CHANCES_KEY = "arena_state_effect_chances"
# instance_id -> (window_key, passed)
ARENA_EFFECT_ROLL_CACHE_KEY = "arena_state_effect_roll_cache"
ARENA_EFFECT_GATE_ENABLED_KEY = "arena_state_effect_gate_enabled"

_GATE_CAUSE = InactivityCause(
    "arena_effect_chance", LocalRuleCauseRef("arena_effect_chance")
)

_ORIGINAL_EVALUATE_STATE = None
_ORIGINAL_STAGE9_METHODS: dict[str, object] = {}


def _gate_enabled(context) -> bool:
    metadata = getattr(context, "metadata", None)
    return bool(metadata and metadata.get(ARENA_EFFECT_GATE_ENABLED_KEY))


def _instance_is_effective(context, instance: StateInstance) -> bool:
    if not _gate_enabled(context):
        return True
    if instance.state_id == "chain_link":
        # 铁索连环（本地口径）：无原生触发概率（heal_ratio 是治疗比例而非
        # 概率，2026-11-23 起专用字段），实例查询不按触发概率过滤。
        return True
    chance = (context.metadata.get(ARENA_EFFECT_CHANCES_KEY) or {}).get(
        instance.instance_id
    )
    if chance is None or chance >= 1.0:
        return True
    return _passed_this_window(context, instance.instance_id, chance)


def _filter_instance_result(context, result):
    if isinstance(result, StateInstance):
        return result if _instance_is_effective(context, result) else None
    if isinstance(result, tuple):
        return tuple(
            item
            for item in result
            if not isinstance(item, StateInstance)
            or _instance_is_effective(context, item)
        )
    if isinstance(result, list):
        return [
            item
            for item in result
            if not isinstance(item, StateInstance)
            or _instance_is_effective(context, item)
        ]
    return result


def _gate_stage9_method(name: str) -> None:
    """Stage9 的部分方法直接读状态表，绕过有效性策略，这里统一补闸门。"""

    original = getattr(Stage9StateRuntime, name)
    _ORIGINAL_STAGE9_METHODS[name] = original

    def gated(self, context, *args, **kwargs):
        result = original(self, context, *args, **kwargs)
        return _filter_instance_result(context, result)

    gated.__name__ = name
    setattr(Stage9StateRuntime, name, gated)


def register_instance_effect_chance(
    context, instance_id: str, chance: float | None
) -> None:
    """登记一个已施加状态实例的触发时生效概率。"""

    if chance is None or chance >= 1.0:
        table = context.metadata.get(ARENA_EFFECT_CHANCES_KEY)
        if isinstance(table, dict):
            table.pop(instance_id, None)
        instance = context.states.get(instance_id) if instance_id in context.states else None
        if instance is not None and instance.trigger_chance is not None:
            context.states.replace(
                dataclasses.replace(instance, trigger_chance=None)
            )
        return
    value = float(chance)
    if value < 0.0:
        raise ValueError("effect_chance cannot be negative")
    context.metadata.setdefault(ARENA_EFFECT_CHANCES_KEY, {})[
        instance_id
    ] = value
    instance = context.states.get(instance_id) if instance_id in context.states else None
    if instance is not None:
        context.states.replace(
            dataclasses.replace(instance, trigger_chance=value)
        )


def _inactive_decision(decision: StateEffectivenessDecision):
    return StateEffectivenessDecision(
        state_instance_id=decision.state_instance_id,
        application_generation_id=decision.application_generation_id,
        status=StateEffectivenessStatus.INACTIVE,
        suppression_causes=decision.suppression_causes,
        inactivity_causes=decision.inactivity_causes + (_GATE_CAUSE,),
    )


def _passed_this_window(context, instance_id: str, chance: float) -> bool:
    """同一状态在同一事件窗口内只掷一次，避免内部多次查询不一致。"""

    if chance <= 0.0:
        return False
    if chance >= 1.0:
        return True

    event_bus = getattr(context, "event_bus", None)
    history = getattr(event_bus, "history", ())
    sequence = history[-1].sequence if history else 0
    window = (
        getattr(context, "current_round", 0),
        getattr(context, "current_phase", ""),
        sequence,
    )
    cache = context.metadata.setdefault(ARENA_EFFECT_ROLL_CACHE_KEY, {})
    entry = cache.get(instance_id)
    if entry is None or entry[0] != window or entry[1] != chance:
        passed = bool(context.random.chance(chance))
        cache[instance_id] = (window, chance, passed)
        return passed
    return bool(entry[2])


_EVAL_CACHE_KEY = "_attr_se_eval_cache"


def _generation_of(context):
    metadata = getattr(context, "metadata", None)
    if not isinstance(metadata, dict):
        return None
    return metadata.get("_attr_cache_gen")


def _gated_evaluate_state(self, context, state_instance):
    # 同世代评估缓存（v4.58 性能）：状态有效性在同一次状态变更波内是
    # 确定的，而依赖图评估每次都新建会话、开销极大（热场景 6 万+次/场）。
    # 世代计数器由 builder 的状态事件失效钩子维护；未登记（引擎直连
    # 测试）时不缓存，行为与旧版一致。
    generation = _generation_of(context)
    decision = None
    if generation is not None:
        cache = context.metadata.get(_EVAL_CACHE_KEY)
        if not isinstance(cache, dict) or cache.get("_gen") != generation:
            cache = {"_gen": generation}
            context.metadata[_EVAL_CACHE_KEY] = cache
        decision = cache.get(state_instance.instance_id)
        if decision is None:
            decision = _ORIGINAL_EVALUATE_STATE(self, context, state_instance)
            cache[state_instance.instance_id] = decision
    else:
        decision = _ORIGINAL_EVALUATE_STATE(self, context, state_instance)
    if not decision.effective:
        return decision

    if not _gate_enabled(context):
        return decision
    if _instance_is_effective(context, state_instance):
        return decision
    return _inactive_decision(decision)


def install_state_effect_gate() -> None:
    """全局安装一次状态生效闸门（对未开启的 BattleContext 无影响）。"""

    global _ORIGINAL_EVALUATE_STATE
    if _ORIGINAL_EVALUATE_STATE is not None:
        return
    _ORIGINAL_EVALUATE_STATE = StateEffectivenessPolicy.evaluate_state
    StateEffectivenessPolicy.evaluate_state = _gated_evaluate_state

    # 这些 Stage9 方法直接 context.states.find，不经过有效性策略。
    for method_name in (
        "get_operational_damage_share",
        "get_cleave_effects",
        "get_operational_chain",
        "get_counter_effects",
        "get_operational_distribution",
        "get_operational_combo",
    ):
        _gate_stage9_method(method_name)
