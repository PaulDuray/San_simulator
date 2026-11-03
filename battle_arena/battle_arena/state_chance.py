# -*- coding:utf-8 -*-
"""state_chance - 框架级状态概率。

两层概率：

- ``chance``：状态是否施加（本模块的 EffectExecutor 闸门 + 调度器的逐目标判定）；
- ``effect_chance``：状态触发时是否生效（原生概率状态直接写入引擎参数，
  其它状态登记到 ``state_effect_gate`` 的统一闸门）。
"""

from __future__ import annotations

from typing import Any

from sgs_v2.battle_core.effects import ApplyStateEffect

from .config import STATE_EFFECT_CHANCE_FIELDS
from .state_effect_gate import register_instance_effect_chance

# (unit_id, skill_slot|None, skill_id, state_id) -> chance
ENGINE_STATE_CHANCES_KEY = "arena_engine_state_chances"
CONFIGURED_EFFECT_CHANCES_KEY = "arena_configured_effect_chances"
# 主动战法施放时按属性缩放后的单次触发概率；只在一次 Effect 执行期间有效。
ACTIVE_EFFECT_CHANCE_OVERRIDE_KEY = "arena_active_effect_chance_override"


def _lookup_chance(
    context, effect: ApplyStateEffect, metadata_key: str
) -> float | None:
    chances = context.metadata.get(metadata_key) or {}
    if not chances:
        return None

    ref = effect.source_ref
    unit_id = (
        ref.source_unit_id
        if ref is not None and ref.source_unit_id
        else effect.source_id
    )
    slot = ref.source_skill_slot if ref is not None else None
    skill_id = effect.source_skill_id

    if slot is not None:
        value = chances.get((unit_id, int(slot), skill_id, effect.state_id))
        if value is not None:
            return value
    return chances.get((unit_id, None, skill_id, effect.state_id))


def _chance_of(context, effect: ApplyStateEffect) -> float | None:
    return _lookup_chance(context, effect, ENGINE_STATE_CHANCES_KEY)


def _configured_effect_chance_of(
    context, effect: ApplyStateEffect
) -> float | None:
    override = context.metadata.get(ACTIVE_EFFECT_CHANCE_OVERRIDE_KEY)
    if isinstance(override, dict):
        if (
            override.get("source_id") == effect.source_id
            and override.get("owner_id") == effect.owner_id
            and override.get("state_id") == effect.state_id
        ):
            return float(override.get("chance", 0.0))
    return _lookup_chance(context, effect, CONFIGURED_EFFECT_CHANCES_KEY)


def _skip_by_chance(context, effect: ApplyStateEffect) -> bool:
    chance = _chance_of(context, effect)
    if chance is None or chance >= 1.0:
        return False
    if chance <= 0.0:
        return True
    return not context.random.chance(chance)


def install_state_chance_gate(systems, context) -> None:
    """给当前战斗的 EffectExecutor 安装概率闸门（只安装一次）。"""

    executor = systems.effect_executor
    if getattr(executor, "_arena_chance_gate", False):
        return

    original_execute = executor.execute

    def gated_execute(ctx, effect):
        if not isinstance(effect, ApplyStateEffect):
            return original_execute(ctx, effect)
        if _skip_by_chance(ctx, effect):
            return None

        effect_chance = _configured_effect_chance_of(ctx, effect)
        try:
            result = original_execute(ctx, effect)
        except ValueError as exc:
            if effect_chance is not None and "already exists on unit" in str(exc):
                existing = ctx.states.find(
                    owner_id=effect.owner_id, state_id=effect.state_id
                )
                if existing:
                    register_instance_effect_chance(
                        ctx, existing[-1].instance_id, effect_chance
                    )
            raise

        if effect_chance is not None:
            instance = getattr(result, "state_instance", None)
            if instance is not None:
                register_instance_effect_chance(
                    ctx, instance.instance_id, effect_chance
                )
        return result

    executor.execute = gated_execute  # type: ignore[method-assign]
    executor._arena_chance_gate = True


def register_engine_state_chance(
    context,
    *,
    unit_id: str,
    skill_slot,
    skill_id: str,
    state_id: str,
    chance: float,
) -> None:
    """登记一个由引擎直接结算的状态施加概率。

    同一个战法内相同 state_id 必须使用同一个 chance，否则无法按
    ``ApplyStateEffect`` 的 source_ref 唯一匹配。
    """

    table: dict[tuple[Any, ...], float] = context.metadata.setdefault(
        ENGINE_STATE_CHANCES_KEY, {}
    )
    keys = (
        (unit_id, int(skill_slot), skill_id, state_id),
        (unit_id, None, skill_id, state_id),
    )
    for key in keys:
        existing = table.get(key)
        if existing is not None and abs(existing - chance) > 1e-9:
            raise ValueError(
                f"战法 {skill_id} 的同一个状态 {state_id} 使用了不同的 chance："
                f"{existing} / {chance}"
            )
        table[key] = chance


def register_configured_effect_chance(
    context,
    *,
    unit_id: str,
    skill_slot,
    skill_id: str,
    state_id: str,
    chance: float,
) -> None:
    """登记一个由框架状态生效闸门处理的状态触发概率。

    - 有引擎原生概率参数的状态（缴械/规避/急救/休整/会心/奇谋）跳过，
      它们的 ``effect_chance`` 已写入原生参数；
    - ``chance >= 1`` 等价于默认行为，不登记；
    - 同一战法内相同 state_id 必须使用相同的 effect_chance。
    """

    if state_id in STATE_EFFECT_CHANCE_FIELDS or chance >= 1.0:
        return
    if chance < 0.0:
        raise ValueError("effect_chance cannot be negative")

    table: dict[tuple[Any, ...], float] = context.metadata.setdefault(
        CONFIGURED_EFFECT_CHANCES_KEY, {}
    )
    slot_value = int(skill_slot) if skill_slot is not None else None
    keys = {
        (unit_id, slot_value, skill_id, state_id),
        (unit_id, None, skill_id, state_id),
    }
    for key in keys:
        existing = table.get(key)
        if existing is not None and abs(existing - chance) > 1e-9:
            raise ValueError(
                f"战法 {skill_id} 的同一个状态 {state_id} 使用了不同的 "
                f"effect_chance：{existing} / {chance}"
            )
        table[key] = chance
