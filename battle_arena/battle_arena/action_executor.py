# -*- coding:utf-8 -*-
"""action_executor - 执行 JSON 扩展动作与触发器效果。

支持旧模型 ``DamageSpec`` / ``StateSpec`` / ``RecoverySpec``，以及属性修改、
偷取、目标组、随机重复、条件分支、驱散与状态复制。所有写入都经过引擎的
``effect_executor``，不绕过伤害公式、伤兵池与状态生命周期。
"""

from __future__ import annotations

from dataclasses import replace

from sgs_v2.battle_core.effects import (
    ApplyStateEffect,
    DamageEffect,
    EffectSourceRef,
    RecoverEffect,
)
from sgs_v2.battle_core.enums import BattlePhase, DamageSourceType, DamageType
from sgs_v2.battle_core.operation_identity import SourceType
from sgs_v2.battle_core.skill_runtime import SkillSlot
from sgs_v2.battle_core.stage9_integerization import ExactRatio
from sgs_v2.battle_core.stage11_state_params import AlertStateParams, LifeStealStateParams
from sgs_v2.battle_core.state_modifiers import (
    ATTRIBUTE_BONUS_STATE_ID,
    AttributeBonusParams,
    BoundedAttributeBonusParams,
)

from .action_specs import (
    AdvantageStateActionSpec,
    AttributeActionSpec,
    CancelActiveSkillActionSpec,
    CleanseActionSpec,
    ConditionalActionSpec,
    CopyStateActionSpec,
    DispelActionSpec,
    GroupActionSpec,
    NormalAttackActionSpec,
    RepeatActionSpec,
    RepeatPerDotTypeActionSpec,
    StealActionSpec,
    TransferActionSpec,
)
from .config import (
    ARENA_MODIFIER_STATE_IDS,
    CleanseSpec,
    DamageSpec,
    DispelSpec,
    RecoverySpec,
    StateSpec,
)
from .removability import state_side
from .state_mutation import (
    MutationKind,
    MutationRequest,
    permission_granted,
    remove_instance,
)
from .scaling import effective_unit_attribute_value, unit_attribute_value
from .targeting import parse_arena_target, select_targets

# 持续伤害状态类别（与引擎持续伤害结算通道的口径一致）。
_DOT_TYPE_STATE_IDS = frozenset(
    {"burn", "flood", "poison", "rout", "sandstorm", "rebellion"}
)


_ATTRIBUTE_ALIASES = {
    "attack": "ATTACK",
    "defense": "DEFENSE",
    "speed": "SPEED",
    "intelligence": "INTELLIGENCE",
    "charisma": "CHARISMA",
    "politics": "POLITICS",
}


def _alive(unit) -> bool:
    return bool(getattr(unit, "is_alive", False))


def _advancement_bonus(unit, coefficient: float | None) -> float:
    if coefficient is None:
        return 0.0
    return float(coefficient) * float(getattr(unit, "advancement_stars", 0) or 0)


def _arena_params_type():
    """延迟导入，避免 action_executor ↔ damage_rules 的循环依赖。"""

    from .damage_rules import ArenaModifierParams

    return ArenaModifierParams


def _side_units(context, actor, side: str) -> list:
    if side == "ENEMY":
        values = [u for u in context.units.values() if u.team_id != actor.team_id]
    elif side == "ALLY":
        values = [
            u
            for u in context.units.values()
            if u.team_id == actor.team_id and u.unit_id != actor.unit_id
        ]
    elif side == "TEAM":
        values = [u for u in context.units.values() if u.team_id == actor.team_id]
    elif side == "OTHER":
        values = [u for u in context.units.values() if u.unit_id != actor.unit_id]
    else:
        values = []
    return [u for u in values if _alive(u)]


def _select_action_targets(
    context,
    actor,
    target_mode: str | None,
    *,
    count_min: int = 1,
    count_max: int = 1,
    forced_targets=None,
    trigger_target=None,
):
    if forced_targets is not None:
        return list(forced_targets)
    if trigger_target is not None and (target_mode or "").upper() == "TRIGGER_TARGET":
        return [trigger_target] if _alive(trigger_target) else []
    if not target_mode:
        return [actor]

    mode = target_mode.upper()
    if mode == "TRIGGER_TARGET":
        return []
    if mode in (
        "SINGLE_ENEMY_SPEED_BELOW_SELF",
        "ALL_ENEMIES_SPEED_BELOW_SELF",
    ):
        candidates = [
            unit
            for unit in _side_units(context, actor, "ENEMY")
            if float(unit.speed) < float(actor.speed)
        ]
        candidates.sort(
            key=lambda unit: (
                int(unit.lineup_position) if unit.lineup_position is not None else 9,
                unit.unit_id,
            )
        )
        if mode == "SINGLE_ENEMY_SPEED_BELOW_SELF":
            return [context.random.choice(candidates)] if candidates else []
        return candidates
    if mode in ("SELF", "TEAM_SELF"):
        return [actor]
    if mode in ("ALL_OTHER_UNITS", "OTHER_UNITS", "ALL_OTHERS"):
        return [
            u
            for u in context.units.values()
            if u.unit_id != actor.unit_id and _alive(u)
        ]
    if mode in ("ALL_ENEMIES", "FIXED_ALL_ENEMIES"):
        return _side_units(context, actor, "ENEMY")
    if mode in ("ALL_ALLIES", "FIXED_ALL_ALLIES"):
        return _side_units(context, actor, "ALLY")
    if mode in ("ALL_TEAM", "FIXED_ALL_TEAM"):
        return _side_units(context, actor, "TEAM")
    if mode == "TEAM_COMMANDER":
        return [
            u
            for u in _side_units(context, actor, "TEAM")
            if getattr(u, "lineup_position", None) is not None
            and int(u.lineup_position) == 0
        ]
    if mode == "TEAM_NON_COMMANDERS":
        return [
            u
            for u in _side_units(context, actor, "TEAM")
            if getattr(u, "lineup_position", None) is not None
            and int(u.lineup_position) != 0
        ]
    if mode == "SINGLE_ALLY_PRIORITY_COMMANDER":
        allies = _side_units(context, actor, "ALLY")
        if not allies:
            return []
        commanders = [
            u
            for u in allies
            if getattr(u, "lineup_position", None) is not None
            and int(u.lineup_position) == 0
        ]
        return commanders[:1] or [context.random.choice(allies)]

    if mode.startswith("CHOOSE_N_"):
        if "ENEMY" in mode:
            side = "ENEMY"
        elif "ALLY" in mode:
            side = "ALLY"
        else:
            side = "TEAM"
        candidates = _side_units(context, actor, side)
        count = (
            context.random.randint(count_min, count_max)
            if count_max > count_min
            else count_min
        )
        count = min(max(1, count), len(candidates))
        if not candidates:
            return []
        return context.random.sample(candidates, count)

    if mode.startswith("SINGLE_RANDOM_"):
        side = "ENEMY" if "ENEMY" in mode else ("ALLY" if "ALLY" in mode else "TEAM")
        candidates = _side_units(context, actor, side)
        return [context.random.choice(candidates)] if candidates else []
    if mode.startswith("SINGLE_DETERMINISTIC_"):
        side = "ENEMY" if "ENEMY" in mode else ("ALLY" if "ALLY" in mode else "TEAM")
        candidates = _side_units(context, actor, side)
        return candidates[:1]

    spec = parse_arena_target(mode)
    if spec is not None:
        return select_targets(context, actor, spec)
    return []


class ActionExecutor:
    """把扩展动作翻译成引擎 Effect 并执行。"""

    def __init__(self, context, systems) -> None:
        self._context = context
        self._systems = systems
        self._stack_serial = 0

    def _next_stack_key(self) -> str:
        self._stack_serial += 1
        return f"arena_stack_{self._stack_serial}"

    def execute(
        self,
        actions,
        *,
        actor,
        source_skill_id: str,
        source_skill_slot: SkillSlot | None = None,
        source_skill_type: str | None = None,
        trigger_state=None,
        trigger_source_owner: str | None = None,
        trigger_source_slot: SkillSlot | None = None,
        trigger_target=None,
        forced_targets=None,
    ) -> None:
        previous_type = getattr(self, "_source_skill_type", None)
        if source_skill_type is not None:
            self._source_skill_type = source_skill_type
        try:
            for action in actions:
                if not actor.is_alive or self._is_finalized():
                    return
                self._execute_one(
                    action,
                    actor=actor,
                    source_skill_id=source_skill_id,
                    source_skill_slot=source_skill_slot,
                    trigger_state=trigger_state,
                    trigger_source_owner=trigger_source_owner,
                    trigger_source_slot=trigger_source_slot,
                    trigger_target=trigger_target,
                    forced_targets=forced_targets,
                )
        finally:
            self._source_skill_type = previous_type

    def _is_finalized(self) -> bool:
        coordinator = getattr(self._systems, "finalization_coordinator", None)
        return bool(
            coordinator is not None
            and coordinator.is_latched_or_finalized
        )
    def _execute_one(
        self, action, *, actor, source_skill_id, source_skill_slot,
        trigger_state, trigger_source_owner, trigger_source_slot,
        trigger_target, forced_targets,
    ) -> None:
        if isinstance(action, DamageSpec):
            self._execute_damage(action, actor, source_skill_id, source_skill_slot, forced_targets, trigger_target)
        elif isinstance(action, StateSpec):
            self._execute_state(action, actor, source_skill_id, source_skill_slot, forced_targets, trigger_target)
        elif isinstance(action, RecoverySpec):
            self._execute_recovery(action, actor, source_skill_id, source_skill_slot, forced_targets, trigger_target)
        elif isinstance(action, AttributeActionSpec):
            self._execute_attribute(action, actor, source_skill_id, source_skill_slot, forced_targets, trigger_target)
        elif isinstance(action, StealActionSpec):
            self._execute_steal(action, actor, source_skill_id, source_skill_slot, forced_targets, trigger_target)
        elif isinstance(action, TransferActionSpec):
            self._execute_transfer(action, actor, source_skill_id, source_skill_slot, forced_targets, trigger_target)
        elif isinstance(action, GroupActionSpec):
            self._execute_group(action, actor, source_skill_id, source_skill_slot,
                trigger_state, trigger_source_owner, trigger_source_slot,
                trigger_target, forced_targets)
        elif isinstance(action, RepeatActionSpec):
            self._execute_repeat(action, actor, source_skill_id, source_skill_slot,
                trigger_state, trigger_source_owner, trigger_source_slot,
                trigger_target)
        elif isinstance(action, RepeatPerDotTypeActionSpec):
            self._execute_repeat_per_dot_type(action, actor, source_skill_id,
                source_skill_slot, trigger_state, trigger_source_owner,
                trigger_source_slot, trigger_target)
        elif isinstance(action, ConditionalActionSpec):
            self._execute_conditional(action, actor, source_skill_id, source_skill_slot,
                trigger_state, trigger_source_owner, trigger_source_slot,
                trigger_target)
        elif isinstance(action, AdvantageStateActionSpec):
            self._execute_advantage_state(
                action, actor, source_skill_id, source_skill_slot
            )
        elif isinstance(action, DispelActionSpec):
            self._execute_dispel(action, actor, forced_targets)
        elif isinstance(action, CleanseActionSpec):
            self._execute_cleanse(action, actor, forced_targets)
        elif isinstance(action, CopyStateActionSpec):
            self._execute_copy_state(action, actor, source_skill_id, source_skill_slot,
                trigger_state, forced_targets)
        elif isinstance(action, NormalAttackActionSpec):
            self._execute_normal_attack(
                action, actor, trigger_target, forced_targets
            )
        elif isinstance(action, CancelActiveSkillActionSpec):
            self._execute_cancel_active_skill(action, trigger_source_owner)

    def _execute_cancel_active_skill(self, spec, trigger_source_owner) -> None:
        if spec.chance < 1.0 and not self._context.random.chance(spec.chance):
            return
        cast = self._context.metadata.get("arena_active_cast")
        if not isinstance(cast, tuple) or len(cast) != 2:
            return
        if trigger_source_owner is not None and cast[0] != trigger_source_owner:
            return
        self._context.metadata["arena_cancel_active_cast"] = cast

    def _effect_source(self, actor, source_skill_id, source_skill_slot):
        return EffectSourceRef(
            stage9_source_type=SourceType.ACTIVE_SKILL,
            source_unit_id=actor.unit_id,
            source_skill_id=source_skill_id,
            source_skill_slot=source_skill_slot,
        )

    def _scaled_amount(self, base, scaling, actor, cap=None, other=None):
        value = float(base)
        if scaling is not None:
            if scaling.attribute == "SPEED_DIFFERENCE":
                other_speed = (
                    float(getattr(other, "speed", 0.0) or 0.0)
                    if other is not None
                    else 0.0
                )
                attribute_value = max(
                    0.0,
                    float(getattr(actor, "speed", 0.0) or 0.0) - other_speed,
                )
            else:
                attribute_value = unit_attribute_value(
                    self._context, actor, scaling.attribute
                )
            value *= scaling.factor(attribute_value)
        if cap is not None:
            value = min(float(cap), value)
        return value

    def _execute_damage(self, spec, actor, source_skill_id, source_skill_slot, forced_targets, trigger_target=None):
        targets = _select_action_targets(
            self._context, actor, spec.target_mode,
            forced_targets=forced_targets, trigger_target=trigger_target,
        )
        base_coefficient = float(spec.coefficient)
        additive_damage = float(spec.additive_damage)
        if spec.additive_attribute is not None:
            additive_damage += float(spec.additive_ratio) * unit_attribute_value(
                self._context, actor, spec.additive_attribute
            )
        source_ref = self._effect_source(actor, source_skill_id, source_skill_slot)
        damage_type = DamageType[spec.damage_type.upper()]
        for target in targets:
            if self._is_finalized():
                return
            coefficient = base_coefficient
            if spec.scaling is not None:
                if spec.scaling.attribute.upper() == "INTELLIGENCE_DIFFERENCE":
                    value = max(
                        0.0,
                        float(getattr(actor, "intelligence", 0.0) or 0.0)
                        - float(getattr(target, "intelligence", 0.0) or 0.0),
                    )
                else:
                    value = unit_attribute_value(
                        self._context, actor, spec.scaling.attribute
                    )
                coefficient *= spec.scaling.factor(value)
            self._systems.effect_executor.execute(
                self._context,
                DamageEffect(
                    source_id=actor.unit_id,
                    target_id=target.unit_id,
                    damage_type=damage_type,
                    source_type=DamageSourceType.SKILL,
                    coefficient=coefficient,
                    additive_damage=additive_damage,
                    source_skill_id=source_skill_id,
                    source_ref=source_ref,
                ),
            )

    def _execute_state(self, spec, actor, source_skill_id, source_skill_slot, forced_targets, trigger_target=None):
        targets = _select_action_targets(
            self._context, actor, spec.target_mode,
            forced_targets=forced_targets, trigger_target=trigger_target,
        )
        if not targets:
            return
        effective_spec = spec
        rate_bonus = (
            _advancement_bonus(actor, spec.rate_bonus)
            if spec.state_id in ARENA_MODIFIER_STATE_IDS
            else 0.0
        )
        if spec.rate is not None and (
            spec.rate_scaling is not None or rate_bonus != 0.0
        ):
            scaled = float(spec.rate)
            if spec.rate_scaling is not None:
                scaled *= spec.rate_scaling.factor(
                    unit_attribute_value(
                        self._context, actor, spec.rate_scaling.attribute
                    )
                )
            scaled += rate_bonus
            if spec.rate_cap is not None:
                scaled = min(float(spec.rate_cap), scaled)
            effective_spec = replace(spec, rate=max(0.0, min(1.0, scaled)))

        effect_chance_bonus = _advancement_bonus(
            actor, spec.effect_chance_bonus
        )
        if spec.effect_chance is not None and (
            spec.effect_chance_scaling is not None
            or effect_chance_bonus != 0.0
        ):
            scaled_chance = float(spec.effect_chance)
            if spec.effect_chance_scaling is not None:
                scaled_chance *= spec.effect_chance_scaling.factor(
                    unit_attribute_value(
                        self._context, actor, spec.effect_chance_scaling.attribute
                    )
                )
            scaled_chance += effect_chance_bonus
            if spec.effect_chance_cap is not None:
                scaled_chance = min(float(spec.effect_chance_cap), scaled_chance)
            effective_spec = replace(
                effective_spec,
                effect_chance=max(0.0, min(1.0, scaled_chance)),
            )
        if (
            spec.scaling is not None
            and spec.continuous_damage_coefficient is not None
        ):
            factor = spec.scaling.factor(
                unit_attribute_value(
                    self._context, actor, spec.scaling.attribute
                )
            )
            effective_spec = replace(
                effective_spec,
                continuous_damage_coefficient=(
                    spec.continuous_damage_coefficient * factor
                ),
            )
        from .custom_skills import build_apply_state_effect

        for target in targets:
            # TARGET_STATE bonus 依赖每个目标当前持有的状态，必须在目标循环内
            # 单独计算施加概率，不能复用施法前算好的全局 chance。
            apply_chance = self._state_apply_chance(spec, actor, target)
            if apply_chance < 1.0 and not self._context.random.chance(
                apply_chance
            ):
                continue
            if not self._state_condition_matches(spec, actor, target):
                continue
            effect = build_apply_state_effect(
                effective_spec,
                owner_id=target.unit_id,
                source_id=actor.unit_id,
                source_skill_id=source_skill_id,
            )
            duration = effective_spec.expires_round
            effect = replace(
                effect,
                expires_round=(
                    self._context.current_round + duration
                    if duration is not None
                    and self._context.current_round > 0
                    and not effective_spec.prepared
                    else duration
                ),
                source_ref=self._effect_source(
                    actor, source_skill_id, source_skill_slot
                ),
            )
            if effective_spec.removable is not None:
                effect = replace(effect, removable=effective_spec.removable)
            existing = self._context.states.find(
                owner_id=target.unit_id, state_id=effect.state_id
            )
            same_source = [
                item
                for item in existing
                if item.source_id == actor.unit_id
                and item.source_skill_id == source_skill_id
            ]

            # 警戒：单实例多层（remaining_uses 累加），每次触发只消耗一层。
            if effect.state_id == "vigilance":
                if (
                    existing
                    and isinstance(existing[-1].runtime_params, AlertStateParams)
                    and isinstance(effect.runtime_params, AlertStateParams)
                ):
                    current = existing[-1].runtime_params
                    merged = replace(
                        effect.runtime_params,
                        remaining_uses=(
                            current.remaining_uses
                            + effect.runtime_params.remaining_uses
                        ),
                    )
                    self._refresh_state(
                        actor,
                        source_skill_id,
                        source_skill_slot,
                        existing[-1].instance_id,
                        effective_spec.expires_round,
                        merged,
                    )
                    continue

            stack_mode = spec.stack_mode or "refresh"
            if stack_mode == "accumulate" and same_source:
                current_params = same_source[-1].runtime_params
                arena_params = _arena_params_type()
                if isinstance(current_params, arena_params) and isinstance(
                    effect.runtime_params, arena_params
                ):
                    stacks = int(getattr(current_params, "stacks", 1)) + 1
                    if spec.max_stacks is not None and stacks > spec.max_stacks:
                        continue
                    merged = replace(
                        effect.runtime_params,
                        rate=current_params.rate + effect.runtime_params.rate,
                        stacks=stacks,
                    )
                    self._refresh_state(
                        actor,
                        source_skill_id,
                        source_skill_slot,
                        same_source[-1].instance_id,
                        effective_spec.expires_round,
                        merged,
                    )
                    continue

            if stack_mode == "instance":
                if (
                    spec.max_stacks is not None
                    and len(same_source) >= spec.max_stacks
                ):
                    continue
            elif same_source:
                # refresh（默认）：同来源同战法 → 刷新，不叠加。
                self._refresh_state(
                    actor,
                    source_skill_id,
                    source_skill_slot,
                    same_source[-1].instance_id,
                    effective_spec.expires_round,
                    effect.runtime_params,
                )
                continue
            if (
                spec.max_stacks is not None
                and spec.state_id in ("weapon_lifesteal", "strategy_lifesteal")
            ):
                existing_lifesteal = [
                    item
                    for item in self._context.states.find(
                        owner_id=target.unit_id, state_id=spec.state_id
                    )
                    if item.source_id == actor.unit_id
                    and item.source_skill_id == source_skill_id
                ]
                if len(existing_lifesteal) >= spec.max_stacks:
                    continue
            try:
                self._systems.effect_executor.execute(self._context, effect)
            except ValueError as exc:
                if "already exists on unit" not in str(exc):
                    raise
                existing = self._context.states.find(
                    owner_id=target.unit_id, state_id=effect.state_id
                )
                if existing:
                    duration = None
                    if effect.expires_round is not None:
                        duration = max(
                            1, effect.expires_round - self._context.current_round
                        )
                    self._systems.state_lifecycle_system.refresh(
                        self._context,
                        instance_id=existing[-1].instance_id,
                        source_id=actor.unit_id,
                        source_skill_id=source_skill_id,
                        source_skill_slot=source_skill_slot,
                        duration_rounds=duration,
                        runtime_params=effect.runtime_params,
                    )

    def _refresh_state(
        self,
        actor,
        source_skill_id,
        source_skill_slot,
        instance_id: str,
        duration_rounds,
        runtime_params,
    ) -> None:
        self._systems.state_lifecycle_system.refresh(
            self._context,
            instance_id=instance_id,
            source_id=actor.unit_id,
            source_skill_id=source_skill_id,
            source_skill_slot=source_skill_slot,
            duration_rounds=duration_rounds,
            runtime_params=runtime_params,
        )

    def _state_apply_chance(self, spec, actor, target) -> float:
        """计算单个目标的最终状态施加概率。

        公式：``chance × chance_scaling + chance_bonus × 进阶数``
        ``+ Σ bonus.amount``，再执行 ``chance_cap`` 并 clamp 到 [0, 1]。
        """

        chance = float(spec.chance)
        if spec.chance_scaling is not None:
            chance *= spec.chance_scaling.factor(
                unit_attribute_value(
                    self._context, actor, spec.chance_scaling.attribute
                )
            )
        chance += _advancement_bonus(actor, spec.chance_bonus)
        chance += self._state_bonus_for_target(spec, actor, target)
        if spec.chance_cap is not None:
            chance = min(float(spec.chance_cap), chance)
        return max(0.0, min(1.0, chance))

    def _state_bonus_for_target(self, spec, actor, target) -> float:
        """按 ``bonus`` 数组累加当前目标的施加概率加成。"""

        total = 0.0
        for bonus in getattr(spec, "bonus", ()):
            if not self._bonus_position_matches(
                bonus.required_owner_position, actor
            ):
                continue
            if bonus.source == "ADVANCEMENT":
                total += float(bonus.amount) * float(
                    getattr(actor, "advancement_stars", 0) or 0
                )
            elif bonus.source == "TARGET_STATE":
                instances = self._effective_state_instances(
                    target.unit_id, bonus.state_id
                )
                if not instances:
                    continue
                layers = 1 if bonus.stack_mode == "ONCE" else len(instances)
                total += float(bonus.amount) * layers
        return total

    def _effective_state_instances(self, owner_id: str, state_id: str | None):
        """读取目标当前生效的状态实例；忽略已压制/失效的状态。"""

        if state_id is None:
            return ()
        policy = getattr(self._systems, "state_effectiveness_policy", None)
        if policy is not None:
            return policy.effective_instances(
                self._context, owner_id, state_id
            )
        return tuple(
            self._context.states.find(
                owner_id=owner_id, state_id=state_id
            )
        )

    @staticmethod
    def _bonus_position_matches(required: str | None, actor) -> bool:
        if required is None:
            return True
        position = getattr(actor, "lineup_position", None)
        if position is None:
            return False
        position = int(position)
        if required == "COMMANDER":
            return position == 0
        if required == "NOT_COMMANDER":
            return position != 0
        if required == "DEPUTY_1":
            return position == 1
        if required == "DEPUTY_2":
            return position == 2
        return False

    def _state_condition_matches(self, spec, actor, target) -> bool:
        """``target_attribute_below_actor``：目标该属性严格低于施放者才生效。
        ``target_names``：仅对名单中的武将名生效（如黄巾副将名单）。"""

        names = tuple(getattr(spec, "target_names", ()) or ())
        if names and target.name not in names:
            return False
        attribute = getattr(spec, "target_attribute_below_actor", None)
        if attribute is None:
            return True
        name = _ATTRIBUTE_ALIASES.get(str(attribute).lower(), str(attribute).upper())
        return unit_attribute_value(
            self._context, target, name
        ) < unit_attribute_value(self._context, actor, name)

    def _execute_recovery(self, spec, actor, source_skill_id, source_skill_slot, forced_targets, trigger_target=None):
        targets = _select_action_targets(
            self._context, actor, spec.target_mode,
            forced_targets=forced_targets, trigger_target=trigger_target,
        )
        if not targets:
            return
        source_ref = self._effect_source(actor, source_skill_id, source_skill_slot)
        for target in targets:
            if spec.rate is not None:
                troops_unit = actor if spec.source_troops == "CASTER" else target
                attribute_name = spec.attribute or "INTELLIGENCE"
                amount = self._systems.treatment_formula_system.calculate(
                    rate=spec.rate,
                    source_troops=troops_unit.troops,
                    source_attribute=unit_attribute_value(
                        self._context, actor, attribute_name
                    ),
                ).nominal_recovery
            else:
                amount = spec.amount
            if amount <= 0:
                continue
            self._systems.effect_executor.execute(
                self._context,
                RecoverEffect(
                    source_id=actor.unit_id,
                    target_id=target.unit_id,
                    amount=int(amount),
                    source_skill_id=source_skill_id,
                ),
            )

    def _execute_normal_attack(
        self, spec, actor, trigger_target=None, forced_targets=None
    ):
        if spec.chance < 1.0 and not self._context.random.chance(spec.chance):
            return

        # 无目标模式时保持原行为：交给普通攻击系统自行选目标。
        if forced_targets is not None:
            target_ids = [target.unit_id for target in forced_targets]
        elif spec.target_mode:
            targets = _select_action_targets(
                self._context,
                actor,
                spec.target_mode,
                trigger_target=trigger_target,
            )
            target_ids = [target.unit_id for target in targets]
        else:
            target_ids = [None]
        if not target_ids:
            return

        normal_system = getattr(
            self._systems, "arena_normal_attack_system", None
        ) or getattr(self._systems, "normal_attack_system", None)
        if normal_system is None:
            return
        extra = getattr(normal_system, "execute_extra", None)

        for target_id in target_ids:
            if not actor.is_alive or self._is_finalized():
                return
            if target_id is not None:
                target = self._context.units.get(target_id)
                if target is None or not _alive(target):
                    continue
            if callable(extra):
                # 多目标模式（如速度低于自身的全体敌军）逐个执行完整额外普攻。
                extra(self._context, actor, target_id=target_id)
            else:
                normal_system.execute(self._context, actor)
                return

    def _execute_dispel(self, spec, actor, forced_targets):
        targets = forced_targets
        if targets is None:
            targets = [actor]
        from .active_skills import apply_dispel_effects

        apply_dispel_effects(
            self._context,
            self._systems,
            [target.unit_id for target in targets],
            dispel=DispelSpec(max=spec.max),
            dispeller_skill_type=getattr(self, "_source_skill_type", None),
        )

    def _execute_cleanse(self, spec, actor, forced_targets):
        targets = forced_targets
        if targets is None:
            targets = [actor]
        from .active_skills import apply_cleanse_effects

        apply_cleanse_effects(
            self._context,
            self._systems,
            [target.unit_id for target in targets],
            cleanse=CleanseSpec(max=spec.max),
            dispeller_skill_type=getattr(self, "_source_skill_type", None),
        )

    def _apply_attribute_state(
        self, *, target, actor, source_skill_id, source_skill_slot,
        attribute, amount, mode, duration, duration_phase,
        max_stacks, stack_group, source_ref, removable=None,
    ) -> None:
        attribute_name = attribute.lower()
        params = AttributeBonusParams(attribute_name, float(amount), mode=mode)
        if max_stacks is not None:
            params = BoundedAttributeBonusParams(
                attribute_name,
                float(amount),
                self._next_stack_key(),
                stack_group or source_skill_id,
                int(max_stacks),
                mode=mode,
            )
        effect = ApplyStateEffect(
            state_id=ATTRIBUTE_BONUS_STATE_ID,
            owner_id=target.unit_id,
            source_id=actor.unit_id,
            source_skill_id=source_skill_id,
            expires_round=(
                self._context.current_round + duration
                if self._context.current_round > 0
                else duration
            ),
            expires_phase=duration_phase or BattlePhase.ROUND_START.value,
            runtime_params=params,
            source_ref=source_ref,
            removable=removable,
        )
        try:
            self._systems.effect_executor.execute(self._context, effect)
        except ValueError as exc:
            if "already exists on unit" not in str(exc):
                raise
            existing = self._context.states.find(
                owner_id=target.unit_id, state_id=ATTRIBUTE_BONUS_STATE_ID
            )
            if existing:
                self._systems.state_lifecycle_system.refresh(
                    self._context,
                    instance_id=existing[-1].instance_id,
                    source_id=actor.unit_id,
                    source_skill_id=source_skill_id,
                    source_skill_slot=source_skill_slot,
                    duration_rounds=duration,
                    runtime_params=params,
                    removable=removable,
                )

    def _execute_attribute(self, spec, actor, source_skill_id, source_skill_slot, forced_targets, trigger_target=None):
        targets = _select_action_targets(
            self._context, actor, spec.target_mode,
            forced_targets=forced_targets, trigger_target=trigger_target,
        )
        amount = self._scaled_amount(
            spec.amount,
            spec.scaling,
            actor,
            spec.cap,
            other=trigger_target,
        )
        source_ref = self._effect_source(actor, source_skill_id, source_skill_slot)
        for target in targets:
            if spec.chance < 1.0 and not self._context.random.chance(spec.chance):
                continue
            duration = spec.duration_rounds
            if (
                spec.duration_min is not None
                and spec.duration_max is not None
                and spec.duration_max > spec.duration_min
            ):
                duration = self._context.random.randint(
                    spec.duration_min, spec.duration_max
                )
            self._apply_attribute_state(
                target=target,
                actor=actor,
                source_skill_id=source_skill_id,
                source_skill_slot=source_skill_slot,
                attribute=spec.attribute,
                amount=amount,
                mode=spec.mode,
                duration=duration,
                duration_phase=spec.duration_phase,
                max_stacks=spec.max_stacks,
                stack_group=spec.stack_group,
                source_ref=source_ref,
                removable=spec.removable,
            )

    def _execute_steal(self, spec, actor, source_skill_id, source_skill_slot, forced_targets, trigger_target=None):
        targets = _select_action_targets(
            self._context, actor, spec.target_mode,
            forced_targets=forced_targets, trigger_target=trigger_target,
        )
        amount = self._scaled_amount(spec.amount, spec.scaling, actor, spec.cap)
        source_ref = self._effect_source(actor, source_skill_id, source_skill_slot)
        recipient = None
        if spec.recipient:
            recipients = _select_action_targets(
                self._context, actor, spec.recipient,
                forced_targets=forced_targets, trigger_target=trigger_target,
            )
            recipient = recipients[0] if recipients else None
            if recipient is None:
                return
        # 指定 recipient 时按“总量单实例”结算：各目标分别失去 amount，
        # 接收者获得所有成功目标的总量；缺省保持逐目标即时加给施法者。
        gains: dict[str, float] = {}
        for target in targets:
            if spec.chance < 1.0 and not self._context.random.chance(spec.chance):
                continue
            for attribute in spec.attributes:
                self._apply_attribute_state(
                    target=target,
                    actor=actor,
                    source_skill_id=source_skill_id,
                    source_skill_slot=source_skill_slot,
                    attribute=attribute,
                    amount=-amount,
                    mode="flat",
                    duration=spec.duration_rounds,
                    duration_phase=spec.duration_phase,
                    max_stacks=spec.max_stacks,
                    stack_group=f"{spec.stack_group or source_skill_id}:{target.unit_id}:steal",
                    source_ref=source_ref,
                )
                if recipient is not None:
                    gains[attribute] = gains.get(attribute, 0.0) + amount
                    continue
                self._apply_attribute_state(
                    target=actor,
                    actor=actor,
                    source_skill_id=source_skill_id,
                    source_skill_slot=source_skill_slot,
                    attribute=attribute,
                    amount=amount,
                    mode="flat",
                    duration=spec.duration_rounds,
                    duration_phase=spec.duration_phase,
                    max_stacks=spec.max_stacks,
                    stack_group=f"{spec.stack_group or source_skill_id}:self",
                    source_ref=source_ref,
                )
        if recipient is not None:
            for attribute, total in gains.items():
                self._apply_attribute_state(
                    target=recipient,
                    actor=actor,
                    source_skill_id=source_skill_id,
                    source_skill_slot=source_skill_slot,
                    attribute=attribute,
                    amount=total,
                    mode="flat",
                    duration=spec.duration_rounds,
                    duration_phase=spec.duration_phase,
                    max_stacks=None,
                    stack_group=f"{spec.stack_group or source_skill_id}:recipient",
                    source_ref=source_ref,
                )

    def _execute_transfer(self, spec, actor, source_skill_id, source_skill_slot, forced_targets, trigger_target=None):
        sources = _select_action_targets(
            self._context, actor, spec.source_mode,
            forced_targets=forced_targets, trigger_target=trigger_target,
        )
        recipients = _select_action_targets(
            self._context, actor, spec.target_mode,
            forced_targets=forced_targets, trigger_target=trigger_target,
        )
        if not sources or not recipients:
            return
        recipient = recipients[0]
        move_request = MutationRequest(
            MutationKind.MOVE,
            requester_unit_id=actor.unit_id,
            requester_skill_id=source_skill_id,
            requester_skill_type=getattr(self, "_source_skill_type", None),
        )
        candidates = []
        for source in sources:
            for instance in sorted(
                self._context.states.find(owner_id=source.unit_id),
                key=lambda item: item.instance_id,
            ):
                if spec.state_ids:
                    if instance.state_id not in spec.state_ids:
                        continue
                else:
                    if state_side(
                        instance.state_id, instance.runtime_params
                    ) != spec.side:
                        continue
                if not permission_granted(self._context, instance, move_request):
                    continue
                candidates.append(instance)
        policy = getattr(self._systems, "state_effectiveness_policy", None)
        if policy is not None:
            candidates = [
                item
                for item in candidates
                if policy.evaluate_state(self._context, item).effective
            ]
        if spec.kinds_max > 0:
            kinds = sorted({item.state_id for item in candidates})
            if not kinds:
                return
            count = min(
                self._context.random.randint(spec.kinds_min, spec.kinds_max),
                len(kinds),
            )
            chosen = (
                set(self._context.random.sample(kinds, count))
                if count < len(kinds)
                else set(kinds)
            )
            candidates = [
                item for item in candidates if item.state_id in chosen
            ]
        if not candidates:
            return
        if spec.chance < 1.0 and not self._context.random.chance(spec.chance):
            return
        source_ref = self._effect_source(actor, source_skill_id, source_skill_slot)
        duration = spec.duration_rounds
        expires_round = (
            self._context.current_round + duration
            if self._context.current_round > 0
            else duration
        )
        for instance in candidates:
            effect = ApplyStateEffect(
                state_id=instance.state_id,
                owner_id=recipient.unit_id,
                source_id=actor.unit_id,
                source_skill_id=source_skill_id,
                expires_round=expires_round,
                expires_phase=BattlePhase.ROUND_START.value,
                runtime_params=instance.runtime_params,
                source_ref=source_ref,
                removable=getattr(instance, "removable", None),
            )
            try:
                result = self._systems.effect_executor.execute(
                    self._context, effect
                )
            except ValueError:
                # 接收方准入失败（免疫/同类并存等）：保留来源状态。
                continue
            if getattr(result, "state_instance", None) is None:
                continue
            remove_instance(self._context, self._systems, instance, move_request)

    def _execute_group(self, spec, actor, source_skill_id, source_skill_slot,
                       trigger_state, trigger_source_owner, trigger_source_slot,
                       trigger_target=None, forced_targets=None):
        if spec.chance < 1.0 or spec.chance_scaling is not None:
            chance = spec.chance
            if spec.chance_scaling is not None:
                chance *= spec.chance_scaling.factor(
                    unit_attribute_value(
                        self._context, actor, spec.chance_scaling.attribute
                    )
                )
            if spec.chance_cap is not None:
                chance = min(float(spec.chance_cap), chance)
            chance = max(0.0, min(1.0, chance))
            if chance < 1.0 and not self._context.random.chance(chance):
                return
        if spec.inherit_target:
            # 继承外层动作传入的强制目标（嵌套 group 的“同一目标整组判定”）。
            targets = list(forced_targets) if forced_targets else []
        else:
            targets = _select_action_targets(
                self._context,
                actor,
                spec.target_mode,
                count_min=spec.target_count_min,
                count_max=spec.target_count_max,
                trigger_target=trigger_target,
            )
        for target in targets:
            self.execute(
                spec.actions,
                actor=actor,
                source_skill_id=source_skill_id,
                source_skill_slot=source_skill_slot,
                trigger_state=trigger_state,
                trigger_source_owner=trigger_source_owner,
                trigger_source_slot=trigger_source_slot,
                trigger_target=trigger_target,
                forced_targets=[target],
            )

    def _execute_repeat(self, spec, actor, source_skill_id, source_skill_slot,
                        trigger_state, trigger_source_owner, trigger_source_slot,
                        trigger_target=None):
        if spec.chance < 1.0 and not self._context.random.chance(spec.chance):
            return
        times = self._context.random.randint(spec.min_times, spec.max_times)
        for _ in range(times):
            if not actor.is_alive:
                return
            self.execute(
                spec.actions,
                actor=actor,
                source_skill_id=source_skill_id,
                source_skill_slot=source_skill_slot,
                trigger_state=trigger_state,
                trigger_source_owner=trigger_source_owner,
                trigger_source_slot=trigger_source_slot,
                trigger_target=trigger_target,
            )

    def _execute_repeat_per_dot_type(self, spec, actor, source_skill_id,
                                     source_skill_slot, trigger_state,
                                     trigger_source_owner, trigger_source_slot,
                                     trigger_target=None):
        """按目标方全体存活单位的持续伤害状态类别数重复执行内部动作。

        类别数按 DOT 状态的不同 state_id 去重统计（灼烧/水攻/中毒/溃逃/
        沙暴/叛逃），与引擎持续伤害结算通道的口径一致。
        """

        if spec.chance < 1.0 and not self._context.random.chance(spec.chance):
            return
        dot_types: set[str] = set()
        for unit in _side_units(self._context, actor, spec.side):
            for instance in self._context.states.find(owner_id=unit.unit_id):
                if instance.state_id in _DOT_TYPE_STATE_IDS:
                    dot_types.add(instance.state_id)
        for _ in range(len(dot_types)):
            if not actor.is_alive or self._is_finalized():
                return
            self.execute(
                spec.actions,
                actor=actor,
                source_skill_id=source_skill_id,
                source_skill_slot=source_skill_slot,
                trigger_state=trigger_state,
                trigger_source_owner=trigger_source_owner,
                trigger_source_slot=trigger_source_slot,
                trigger_target=trigger_target,
            )

    @staticmethod
    def _has_state(context, target, state_id: str) -> bool:
        return bool(context.states.find(owner_id=target.unit_id, state_id=state_id.lower()))

    @staticmethod
    def _actor_position(actor) -> str | None:
        position = getattr(actor, "lineup_position", None)
        return getattr(position, "name", None) if position is not None else None

    def _branch_matches(self, branch, context, actor, target) -> bool:
        if branch.has_state is not None and not self._has_state(
            context, target, branch.has_state
        ):
            return False
        if branch.not_has_state is not None and self._has_state(
            context, target, branch.not_has_state
        ):
            return False
        if branch.side is not None:
            side = branch.side.upper()
            if side == "ALLY" and target.team_id != actor.team_id:
                return False
            if side == "ENEMY" and target.team_id == actor.team_id:
                return False
            if side == "SELF" and target.unit_id != actor.unit_id:
                return False
        if branch.actor_position is not None:
            if (self._actor_position(actor) or "").upper() != branch.actor_position.upper():
                return False
        if branch.target_attribute_below_actor is not None:
            attribute = _ATTRIBUTE_ALIASES.get(
                branch.target_attribute_below_actor.lower(),
                branch.target_attribute_below_actor.upper(),
            )
            target_value = unit_attribute_value(context, target, attribute)
            actor_value = unit_attribute_value(context, actor, attribute)
            if target_value >= actor_value:
                return False
        return True

    def _execute_conditional(self, spec, actor, source_skill_id, source_skill_slot,
                             trigger_state, trigger_source_owner, trigger_source_slot,
                             trigger_target=None):
        targets = _select_action_targets(
            self._context, actor, spec.iterate, trigger_target=trigger_target
        )
        for target in targets:
            if self._is_finalized():
                return
            for branch in spec.branches:
                if not self._branch_matches(branch, self._context, actor, target):
                    continue
                if branch.chance < 1.0 and not self._context.random.chance(branch.chance):
                    break
                # retarget: true 时分支动作不受遍历目标限制，各动作自选目标。
                branch_forced = None if branch.retarget else [target]
                self.execute(
                    branch.actions,
                    actor=actor,
                    source_skill_id=source_skill_id,
                    source_skill_slot=source_skill_slot,
                    trigger_state=trigger_state,
                    trigger_source_owner=trigger_source_owner,
                    trigger_source_slot=trigger_source_slot,
                    trigger_target=trigger_target,
                    forced_targets=branch_forced,
                )
                break

    def _execute_advantage_state(
        self, spec, actor, source_skill_id, source_skill_slot
    ) -> None:
        """按行动者相对敌军的属性优势层数施加状态。"""

        attribute_system = getattr(self._systems, "attribute_system", None)
        values: dict[str, float] = {}

        def value_of(unit, attribute: str) -> float:
            key = f"{unit.unit_id}:{attribute}"
            if key not in values:
                values[key] = effective_unit_attribute_value(
                    self._context, unit, attribute, attribute_system
                )
            return values[key]

        actor_highest = value_of(actor, "HIGHEST_ATTRIBUTE")
        factor = 1.0
        if spec.rate_scaling is not None:
            factor = spec.rate_scaling.factor(actor_highest)
        layer_value = float(spec.layer_value) * factor
        if spec.layer_cap is not None:
            layer_value = min(float(spec.layer_cap), layer_value)
        layer_value = max(0.0, min(1.0, layer_value))
        if layer_value <= 0.0:
            return

        enemies = [
            unit
            for unit in self._context.units.values()
            if unit.team_id != actor.team_id
            and getattr(unit, "is_alive", False)
        ]
        selected_non_independent = False
        applied_layers = 0

        for branch in spec.branches:
            if not branch.independent:
                if selected_non_independent:
                    continue
                condition_attribute = branch.condition_attribute
                if condition_attribute is not None:
                    own_value = value_of(actor, branch.compare_attribute)
                    other_value = value_of(actor, condition_attribute)
                    matches = (
                        own_value >= other_value
                        if branch.condition_inclusive
                        else own_value > other_value
                    )
                    if not matches:
                        continue
                selected_non_independent = True

            actor_value = value_of(actor, branch.compare_attribute)
            count = sum(
                1
                for enemy in enemies
                if actor_value > value_of(enemy, branch.compare_attribute)
            )
            if count <= 0:
                continue
            targets = _select_action_targets(
                self._context, actor, branch.target_mode
            )
            if not targets:
                continue
            for _ in range(count):
                if not actor.is_alive:
                    return
                for target in targets:
                    if self._apply_advantage_state_layer(
                        spec,
                        layer_value,
                        target,
                        actor,
                        source_skill_id,
                        source_skill_slot,
                        state_id=branch.state_id,
                    ):
                        applied_layers += 1

        if applied_layers > 0 or spec.fallback_state_id is None:
            return
        targets = _select_action_targets(
            self._context, actor, spec.fallback_target_mode
        )
        for target in targets:
            if not actor.is_alive:
                return
            self._apply_advantage_state_layer(
                spec,
                layer_value,
                target,
                actor,
                source_skill_id,
                source_skill_slot,
                state_id=spec.fallback_state_id,
            )

    def _apply_advantage_state_layer(
        self,
        spec,
        layer_value: float,
        target,
        actor,
        source_skill_id,
        source_skill_slot,
        *,
        state_id: str | None = None,
    ) -> bool:
        """施加一层状态，并返回引擎是否真的创建了新的状态实例。"""

        state_id = state_id or spec.branches[0].state_id
        if state_id is None:
            return False
        if state_id == "evasion":
            state_spec = StateSpec(
                state_id,
                expires_round=spec.duration_rounds,
                effect_chance=layer_value,
                max_stacks=spec.max_stacks,
                stack_mode="instance",
                removable=spec.removable,
            )
        else:
            state_spec = StateSpec(
                state_id,
                expires_round=spec.duration_rounds,
                rate=layer_value,
                max_stacks=spec.max_stacks,
                stack_mode="instance",
                removable=spec.removable,
            )
        before = len(
            self._context.states.find(
                owner_id=target.unit_id, state_id=state_id
            )
        )
        self._execute_state(
            state_spec,
            actor,
            source_skill_id,
            source_skill_slot,
            forced_targets=[target],
        )
        after = len(
            self._context.states.find(
                owner_id=target.unit_id, state_id=state_id
            )
        )
        return after > before

    def _execute_copy_state(self, spec, actor, source_skill_id, source_skill_slot,
                            trigger_state, forced_targets):
        if trigger_state is None:
            return
        targets = _select_action_targets(
            self._context,
            actor,
            spec.target_mode,
            count_min=spec.target_count_min,
            count_max=spec.target_count_max,
            forced_targets=forced_targets,
        )
        duration = spec.duration_rounds or trigger_state.duration_actions
        source_ref = self._effect_source(actor, source_skill_id, source_skill_slot)
        for target in targets:
            if spec.chance < 1.0 and not self._context.random.chance(spec.chance):
                continue
            effect = ApplyStateEffect(
                state_id=trigger_state.state_id,
                owner_id=target.unit_id,
                source_id=actor.unit_id,
                source_skill_id=source_skill_id,
                expires_round=(
                    self._context.current_round + duration
                    if duration is not None and self._context.current_round > 0
                    else duration
                ),
                expires_phase=BattlePhase.ROUND_START.value,
                runtime_params=trigger_state.runtime_params,
                source_ref=source_ref,
                removable=getattr(trigger_state, "removable", None),
            )
            try:
                self._systems.effect_executor.execute(self._context, effect)
            except ValueError as exc:
                if "already exists on unit" not in str(exc):
                    raise

