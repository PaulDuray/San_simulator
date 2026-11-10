# -*- coding:utf-8 -*-
"""skill_trigger_system - JSON 触发器运行时。

触发器不依赖 EventBus 作为命令通道；框架在明确时点调用本系统：
- 战斗开始 / 每回合开始 / 每回合结束；
- 准备战法开始准备、主动战法即将发动、主动战法发动；
- 造成伤害 / 受到伤害；
- 普通攻击造成/受到，以及普攻即将命中；
- 友军被施加控制状态；
- 友军/任意单位行动开始、行动结束。

触发动作由 ``ActionExecutor`` 执行，仍走引擎 Effect 管线。
"""

from __future__ import annotations

from dataclasses import dataclass

from .action_specs import TriggerSpec
from .scaling import unit_attribute_value


@dataclass(frozen=True, slots=True)
class TriggerBinding:
    owner_id: str
    skill_id: str
    skill_slot: object | None
    trigger: TriggerSpec
    index: int


class SkillTriggerSystem:
    # 防御触发器互相触发造成无限递归。超过该深度的事件直接忽略。
    MAX_TRIGGER_DEPTH = 8

    def __init__(self, context, systems) -> None:
        self._context = context
        self._systems = systems
        self._bindings: list[TriggerBinding] = []
        self._fires: dict[tuple[str, str, int], int] = {}
        self._event_counts: dict[tuple[str, str, int], int] = {}
        self._target_fires: dict[tuple[str, str, int, str], int] = {}
        self._once: set[tuple[str, str, int, int]] = set()
        self._depth = 0
        self._dispatch_depth = 0
        self._active_trigger_stack: list[tuple[str, str, int]] = []

    def register(self, owner_id, skill_id, skill_slot, triggers) -> None:
        for index, trigger in enumerate(triggers or ()):
            self._bindings.append(
                TriggerBinding(owner_id, skill_id, skill_slot, trigger, index)
            )

    def _owner(self, binding: TriggerBinding):
        unit = self._context.units.get(binding.owner_id)
        if unit is None or not unit.is_alive:
            return None
        return unit

    def _chance(self, binding: TriggerBinding, owner, event_actor=None) -> float:
        trigger = binding.trigger
        chance = float(trigger.chance)
        if trigger.chance_scaling is not None:
            scaling_actor = (
                event_actor
                if trigger.use_source_as_actor and event_actor is not None
                else owner
            )
            if trigger.chance_scaling.attribute.upper() in (
                "SPEED_DIFFERENCE",
                "INTELLIGENCE_DIFFERENCE",
            ):
                attribute = (
                    "speed"
                    if trigger.chance_scaling.attribute.upper()
                    == "SPEED_DIFFERENCE"
                    else "intelligence"
                )
                own_value = float(getattr(owner, attribute, 0.0) or 0.0)
                other_value = float(
                    getattr(event_actor, attribute, 0.0) or 0.0
                ) if event_actor is not None else 0.0
                value = max(0.0, own_value - other_value)
            else:
                value = unit_attribute_value(
                    self._context,
                    scaling_actor,
                    trigger.chance_scaling.attribute,
                )
            chance *= trigger.chance_scaling.factor(value)
        chance += (
            float(trigger.trigger_chance_bonus or 0.0)
            * float(getattr(owner, "advancement_stars", 0) or 0)
        )
        if trigger.chance_cap is not None:
            chance = min(float(trigger.chance_cap), chance)
        return max(0.0, min(1.0, chance))

    def _has_effective_state(self, unit_id: str, state_id: str) -> bool:
        policy = getattr(self._systems, "state_effectiveness_policy", None)
        if policy is not None:
            return bool(
                policy.effective_instances(self._context, unit_id, state_id)
            )
        return bool(
            self._context.states.find(owner_id=unit_id, state_id=state_id)
        )

    @staticmethod
    def _position_name(unit) -> str | None:
        position = getattr(unit, "lineup_position", None)
        return getattr(position, "name", None) if position is not None else None

    @staticmethod
    def _slot_name(runtime) -> str | None:
        slot = getattr(runtime, "skill_slot", None)
        return getattr(slot, "name", None) if slot is not None else None

    @classmethod
    def _slot_kind(cls, runtime) -> str | None:
        name = cls._slot_name(runtime)
        if name is None:
            return None
        return "INHERENT" if name == "INHERENT" else "CARRIED"

    def _side_matches(self, owner, unit, side: str | None) -> bool:
        if side is None:
            return True
        if unit is None:
            return False
        expected = side.upper()
        expected = {
            "MY_TEAM": "TEAM",
            "OUR_TEAM": "TEAM",
            "FRIENDLY": "ALLY",
        }.get(expected, expected)
        if expected == "ANY":
            return True
        if expected == "SELF":
            return unit.unit_id == owner.unit_id
        if expected == "ALLY":
            return (
                unit.team_id == owner.team_id
                and unit.unit_id != owner.unit_id
            )
        if expected == "TEAM":
            return unit.team_id == owner.team_id
        if expected == "ENEMY":
            return unit.team_id != owner.team_id
        return False

    def _matches_subject(
        self,
        binding: TriggerBinding,
        owner,
        *,
        subject=None,
        counterpart=None,
        event_kind: str | None = None,
    ) -> bool:
        conditions = binding.trigger.conditions
        subject_side = conditions.subject_side
        # 旧式 source_owner 只定义在战法发动类事件上；新事件也兼容它，
        # 避免旧战法改成新事件后行为突然失效。
        if (
            subject_side is None
            and conditions.source_owner is not None
            and event_kind
            in (
                "PREPARE_SKILL_START",
                "ACTIVE_SKILL_READY",
                "ACTIVE_SKILL_ACTIVATED",
                "ALLY_SKILL_ACTIVATED",
            )
        ):
            legacy_owner = conditions.source_owner.upper()
            if legacy_owner == "SELF":
                subject_side = "SELF"
            elif legacy_owner == "OTHER":
                subject_side = "ALLY"
        if subject_side is not None:
            if not self._side_matches(owner, subject, subject_side):
                return False
        if conditions.subject_scope is not None:
            scope = conditions.subject_scope.upper()
            if scope not in ("SINGLE", "GROUP", "ALL"):
                return False
            if scope == "SINGLE":
                if conditions.subject_position is not None:
                    if subject is None:
                        return False
                    expected = conditions.subject_position.upper()
                    position = self._position_name(subject)
                    if expected == "NOT_COMMANDER":
                        if position == "COMMANDER":
                            return False
                    elif (position or "").upper() != expected:
                        return False
            else:
                # GROUP / ALL 都是观察集合，事件仍按单位逐个触发。
                # 按需求，全体不包含阵亡单位。
                if subject is None or not getattr(subject, "is_alive", False):
                    return False
        if conditions.counterpart_side is not None:
            if not self._side_matches(
                owner, counterpart, conditions.counterpart_side
            ):
                return False
        # 兼容旧字段：新事件没有显式 counterpart_side 时，target_side
        # 仍可作为事件另一方的过滤条件。
        if (
            conditions.counterpart_side is None
            and conditions.target_side is not None
            and event_kind
            in (
                "DAMAGE_DEALT",
                "DAMAGE_RECEIVED",
                "NORMAL_ATTACK_DEALT",
                "NORMAL_ATTACK_RECEIVED",
                "NORMAL_ATTACK_INCOMING",
            )
        ):
            if not self._side_matches(owner, counterpart, conditions.target_side):
                return False
        return True

    def _matches_runtime_conditions(self, binding: TriggerBinding, runtime) -> bool:
        conditions = binding.trigger.conditions
        needs_runtime = bool(
            conditions.skill_types
            or conditions.source_slots
            or conditions.source_carried_only
            or conditions.skill_slot
        )
        if not needs_runtime:
            return True
        if runtime is None:
            return False
        skill_type = runtime.definition.skill_type.value.upper()
        if conditions.skill_types and skill_type not in conditions.skill_types:
            return False
        slot_name = self._slot_name(runtime)
        if conditions.source_slots and slot_name not in conditions.source_slots:
            return False
        if conditions.source_carried_only and (
            slot_name is None or slot_name == "INHERENT"
        ):
            return False
        if conditions.skill_slot is not None:
            if self._slot_kind(runtime) != conditions.skill_slot.upper():
                return False
        return True

    def _matches_damage_conditions(self, binding: TriggerBinding, payload) -> bool:
        conditions = binding.trigger.conditions
        if not conditions.damage_source_types and not conditions.damage_types:
            return True
        if payload is None:
            return False
        if conditions.damage_source_types:
            source_type = str(payload.get("source_type") or "").upper()
            if source_type not in conditions.damage_source_types:
                return False
        if conditions.damage_types:
            damage_type = str(payload.get("damage_type") or "").upper()
            if damage_type not in conditions.damage_types:
                return False
        return True

    def _eligible(
        self,
        binding: TriggerBinding,
        owner,
        event_actor=None,
        *,
        subject=None,
        counterpart=None,
        runtime=None,
        payload=None,
        event_kind: str | None = None,
    ) -> bool:
        key = (binding.owner_id, binding.skill_id, binding.index)
        trigger = binding.trigger
        if trigger.max_fires is not None and self._fires.get(key, 0) >= trigger.max_fires:
            return False
        if trigger.once_per_round and (
            binding.owner_id,
            binding.skill_id,
            binding.index,
            self._context.current_round,
        ) in self._once:
            return False
        conditions = trigger.conditions
        if conditions.min_round is not None and self._context.current_round < conditions.min_round:
            return False
        if conditions.max_round is not None and self._context.current_round > conditions.max_round:
            return False
        if trigger.trigger_round is not None and self._context.current_round != trigger.trigger_round:
            return False
        source = event_actor if event_actor is not None else owner
        if conditions.source_has_state is not None and not self._has_effective_state(
            source.unit_id, conditions.source_has_state
        ):
            return False
        if conditions.source_not_has_state is not None and self._has_effective_state(
            source.unit_id, conditions.source_not_has_state
        ):
            return False
        if conditions.owner_position is not None:
            position = getattr(owner, "lineup_position", None)
            name = getattr(position, "name", None) if position is not None else None
            expected = conditions.owner_position.upper()
            if expected == "NOT_COMMANDER":
                if name == "COMMANDER":
                    return False
            elif (name or "").upper() != expected:
                return False
        if not self._matches_subject(
            binding,
            owner,
            subject=subject,
            counterpart=counterpart,
            event_kind=event_kind,
        ):
            return False
        if not self._matches_runtime_conditions(binding, runtime):
            return False
        if not self._matches_damage_conditions(binding, payload):
            return False
        return True

    def _run_actions(self, binding, owner, actions, *, trigger_state=None,
                     trigger_source_owner=None, trigger_source_slot=None,
                     trigger_target=None, event_actor=None) -> None:
        if not actions:
            return
        action_executor = getattr(self._systems, "action_executor", None)
        if action_executor is None:
            return
        actor = (
            event_actor
            if binding.trigger.use_source_as_actor and event_actor is not None
            else owner
        )
        key = (binding.owner_id, binding.skill_id, binding.index)
        self._depth += 1
        self._active_trigger_stack.append(key)
        try:
            runtime = None
            if binding.skill_slot is not None:
                runtime = self._context.skill_runtimes.get(
                    binding.owner_id, binding.skill_slot
                )
            action_executor.execute(
                actions,
                actor=actor,
                source_skill_id=binding.skill_id,
                source_skill_slot=binding.skill_slot,
                source_skill_type=(
                    runtime.definition.skill_type.value
                    if runtime is not None
                    else None
                ),
                trigger_state=trigger_state,
                trigger_source_owner=trigger_source_owner,
                trigger_source_slot=trigger_source_slot,
                trigger_target=trigger_target,
            )
        finally:
            self._active_trigger_stack.pop()
            self._depth -= 1

    def _fire(self, binding: TriggerBinding, owner, *, trigger_state=None,
              trigger_source_owner=None, trigger_source_slot=None,
              trigger_target=None, event_actor=None, subject=None,
              counterpart=None, runtime=None, payload=None,
              event_kind=None) -> None:
        key = (binding.owner_id, binding.skill_id, binding.index)
        if key in self._active_trigger_stack:
            return
        if not self._eligible(
            binding,
            owner,
            event_actor=event_actor,
            subject=subject,
            counterpart=counterpart,
            runtime=runtime,
            payload=payload,
            event_kind=event_kind,
        ):
            return
        if binding.trigger.interval is not None:
            count = self._event_counts.get(key, 0) + 1
            self._event_counts[key] = count
            if count % binding.trigger.interval != 0:
                return
        chance = self._chance(binding, owner, event_actor=event_actor)
        if chance <= 0.0:
            return
        if binding.trigger.once_per_round:
            self._once.add((*key, self._context.current_round))
        if chance < 1.0 and not self._context.random.chance(chance):
            self._run_actions(
                binding,
                owner,
                binding.trigger.failure_actions,
                trigger_state=trigger_state,
                trigger_source_owner=trigger_source_owner,
                trigger_source_slot=trigger_source_slot,
                trigger_target=trigger_target,
                event_actor=event_actor,
            )
            return
        self._fires[key] = self._fires.get(key, 0) + 1
        self._run_actions(
            binding,
            owner,
            binding.trigger.actions,
            trigger_state=trigger_state,
            trigger_source_owner=trigger_source_owner,
            trigger_source_slot=trigger_source_slot,
            trigger_target=trigger_target,
            event_actor=event_actor,
        )
        max_fires = binding.trigger.max_fires
        if (
            max_fires is not None
            and self._fires[key] >= max_fires
            and binding.trigger.on_max_fires_actions
        ):
            self._run_actions(
                binding,
                owner,
                binding.trigger.on_max_fires_actions,
                trigger_source_owner=trigger_source_owner,
                trigger_source_slot=trigger_source_slot,
                event_actor=event_actor,
            )
        if (
            trigger_target is not None
            and binding.trigger.per_target_max_fires is not None
            and binding.trigger.per_target_actions
        ):
            target_key = (*key, trigger_target.unit_id)
            target_count = self._target_fires.get(target_key, 0) + 1
            self._target_fires[target_key] = target_count
            if target_count == binding.trigger.per_target_max_fires:
                self._run_actions(
                    binding,
                    owner,
                    binding.trigger.per_target_actions,
                    trigger_source_owner=trigger_source_owner,
                    trigger_source_slot=trigger_source_slot,
                    trigger_target=trigger_target,
                    event_actor=event_actor,
                )
    def _dispatch_event(
        self,
        event_kind: str,
        *,
        subject,
        event_actor=None,
        counterpart=None,
        trigger_target=None,
        runtime=None,
        payload=None,
    ) -> None:
        if subject is None or self._context.ended:
            return
        if self._dispatch_depth >= self.MAX_TRIGGER_DEPTH:
            return
        self._dispatch_depth += 1
        try:
            for binding in tuple(self._bindings):
                if binding.trigger.event != event_kind:
                    continue
                owner = self._owner(binding)
                if owner is None:
                    continue
                self._fire(
                    binding,
                    owner,
                    event_actor=event_actor,
                    subject=subject,
                    counterpart=counterpart,
                    runtime=runtime,
                    payload=payload,
                    event_kind=event_kind,
                    trigger_source_owner=(
                        event_actor.unit_id
                        if event_actor is not None
                        else subject.unit_id
                    ),
                    trigger_source_slot=(
                        getattr(runtime, "skill_slot", None)
                        if runtime is not None
                        else None
                    ),
                    trigger_target=(
                        trigger_target if trigger_target is not None else subject
                    ),
                )
        finally:
            self._dispatch_depth -= 1

    def on_battle_start(self) -> None:
        for binding in tuple(self._bindings):
            if binding.trigger.event != "BATTLE_START":
                continue
            owner = self._owner(binding)
            if owner is not None:
                self._fire(binding, owner)

    def on_round_start(self, round_no: int) -> None:
        for binding in tuple(self._bindings):
            if binding.trigger.event != "ROUND_START":
                continue
            owner = self._owner(binding)
            if owner is not None:
                self._fire(binding, owner)

    def on_round_end(self, round_no: int) -> None:
        if self._context.ended:
            return
        for binding in tuple(self._bindings):
            if binding.trigger.event != "ROUND_END":
                continue
            owner = self._owner(binding)
            if owner is not None:
                self._fire(binding, owner)

    def _is_fastest_ally(self, team_id: str, actor) -> bool:
        teammates = [
            unit
            for unit in self._context.units.values()
            if unit.team_id == team_id and unit.is_alive
        ]
        if not teammates:
            return False
        return float(actor.speed) >= max(float(unit.speed) for unit in teammates)

    def on_normal_attack(self, context, actor, target_id: str) -> None:
        """普通攻击发生后触发友军/受击类触发器。"""

        target = context.units.get(target_id)
        if target is None:
            return
        for binding in tuple(self._bindings):
            if binding.trigger.event != "ALLY_NORMAL_ATTACK":
                continue
            owner = self._owner(binding)
            if owner is None:
                continue
            conditions = binding.trigger.conditions
            roles = conditions.normal_attack_roles or ("ANY",)
            dealt = owner.team_id == actor.team_id and (
                "DEALT" in roles or "ANY" in roles
            )
            received = owner.team_id == target.team_id and (
                "RECEIVED" in roles or "ANY" in roles
            )
            if not dealt and not received:
                continue
            if conditions.target_side is not None:
                side = conditions.target_side.upper()
                if side == "ENEMY" and target.team_id == owner.team_id:
                    continue
                if side == "ALLY" and target.team_id != owner.team_id:
                    continue
            event_actor = actor if dealt else target
            if conditions.source_is_fastest_ally and not self._is_fastest_ally(
                owner.team_id, event_actor
            ):
                continue
            if not self._eligible(
                binding,
                owner,
                event_actor=event_actor,
                subject=event_actor,
                counterpart=target,
                event_kind="ALLY_NORMAL_ATTACK",
            ):
                continue
            self._fire(
                binding,
                owner,
                event_actor=event_actor,
                subject=event_actor,
                counterpart=target,
                event_kind="ALLY_NORMAL_ATTACK",
                trigger_source_owner=event_actor.unit_id,
                trigger_target=target,
            )

        # 新事件与旧 ALLY_NORMAL_ATTACK 独立通知。两者同时配置时，
        # 按需求分别触发，不跨事件去重。
        self._dispatch_event(
            "NORMAL_ATTACK_DEALT",
            subject=actor,
            event_actor=actor,
            counterpart=target,
            trigger_target=target,
        )
        self._dispatch_event(
            "NORMAL_ATTACK_RECEIVED",
            subject=target,
            event_actor=actor,
            counterpart=actor,
            trigger_target=target,
        )

    def on_normal_attack_incoming(
        self, context, actor, target_id: str, target_resolution=None
    ):
        """普通攻击目标锁定后、规避/抵御之前触发。

        返回 ``None`` 表示不改变目标。后续若加入“转移普通攻击”动作，
        可由该方法返回替换后的 ``TargetResolutionResult``。
        """

        target = context.units.get(target_id)
        if target is None or actor is None or self._context.ended:
            return None
        payload = {}
        if target_resolution is not None:
            payload = {
                "normal_attack_id": str(
                    getattr(target_resolution, "normal_attack_id", "")
                ),
                "intended_attack_target": getattr(
                    target_resolution, "intended_attack_target", None
                ),
                "actual_target": getattr(
                    target_resolution, "post_redirect_actual_target", None
                ),
            }
        self._dispatch_event(
            "NORMAL_ATTACK_INCOMING",
            subject=target,
            event_actor=actor,
            counterpart=actor,
            trigger_target=target,
            payload=payload,
        )
        return None

    def on_unit_action_start(self, context, actor) -> None:
        """单位行动开始触发（含敌方主将行动前与友军行动开始）。"""

        for binding in tuple(self._bindings):
            event = binding.trigger.event
            if event not in (
                "UNIT_ACTION_START",
                "SELF_ACTION_START",
                "ALLY_ACTION_START",
                "ENEMY_COMMANDER_BEFORE_ACTION",
            ):
                continue
            owner = self._owner(binding)
            if owner is None:
                continue
            if event == "SELF_ACTION_START":
                if owner.unit_id != actor.unit_id:
                    continue
            elif event == "ALLY_ACTION_START":
                if owner.team_id != actor.team_id:
                    continue
            elif event == "ENEMY_COMMANDER_BEFORE_ACTION":
                if owner.team_id == actor.team_id:
                    continue
                position = getattr(actor, "lineup_position", None)
                if getattr(position, "name", None) != "COMMANDER":
                    continue
            self._fire(
                binding,
                owner,
                event_actor=actor,
                trigger_source_owner=actor.unit_id,
                trigger_target=actor,
            )

    def on_unit_action_end(self, context, actor) -> None:
        """当前行动单位结束行动时触发其 ``UNIT_ACTION_END`` 触发器。"""

        if self._context.ended:
            return
        for binding in tuple(self._bindings):
            event = binding.trigger.event
            if event not in (
                "UNIT_ACTION_END",
                "SELF_ACTION_END",
                "ALLY_ACTION_END",
            ):
                continue
            owner = self._owner(binding)
            if owner is None:
                continue
            if event == "SELF_ACTION_END":
                if owner.unit_id != actor.unit_id:
                    continue
            elif event == "ALLY_ACTION_END":
                if owner.team_id != actor.team_id:
                    continue
            self._fire(
                binding,
                owner,
                event_actor=actor,
                trigger_source_owner=actor.unit_id,
                trigger_target=actor,
            )

    def on_skill_activated(self, context, actor, runtime, plan=None) -> None:
        for binding in tuple(self._bindings):
            if binding.trigger.event != "ALLY_SKILL_ACTIVATED":
                continue
            owner = self._owner(binding)
            if owner is None:
                continue
            conditions = binding.trigger.conditions
            # 旧事件默认只观察同队；显式写 subject_side 时允许扩展到敌军。
            if owner.team_id != actor.team_id and conditions.subject_side is None:
                continue
            skill_type = runtime.definition.skill_type.value.upper()
            if conditions.skill_types and skill_type not in conditions.skill_types:
                continue
            slot_name = (
                runtime.skill_slot.name if runtime.skill_slot is not None else None
            )
            if conditions.source_slots and slot_name not in conditions.source_slots:
                continue
            if conditions.source_carried_only and (
                slot_name is None or slot_name == "INHERENT"
            ):
                continue
            source_owner = (conditions.source_owner or "ANY").upper()
            if source_owner == "SELF" and actor.unit_id != owner.unit_id:
                continue
            if source_owner == "OTHER" and actor.unit_id == owner.unit_id:
                continue
            if not self._eligible(
                binding,
                owner,
                event_actor=actor,
                subject=actor,
                runtime=runtime,
                event_kind="ALLY_SKILL_ACTIVATED",
            ):
                continue
            self._fire(
                binding,
                owner,
                event_actor=actor,
                subject=actor,
                runtime=runtime,
                event_kind="ALLY_SKILL_ACTIVATED",
                trigger_source_owner=actor.unit_id,
                trigger_source_slot=runtime.skill_slot,
            )

        if runtime.definition.skill_type.value.upper() == "ACTIVE":
            self._dispatch_event(
                "ACTIVE_SKILL_ACTIVATED",
                subject=actor,
                event_actor=actor,
                trigger_target=actor,
                runtime=runtime,
            )

    def on_active_skill_ready(self, context, actor, runtime) -> None:
        """主动战法发动判定成功后、效果结算前触发。"""

        if runtime.definition.skill_type.value.upper() != "ACTIVE":
            return
        self._dispatch_event(
            "ACTIVE_SKILL_READY",
            subject=actor,
            event_actor=actor,
            trigger_target=actor,
            runtime=runtime,
        )

    def on_prepare_started(self, context, actor, runtime) -> None:
        """准备战法发动成功、准备第一段结算前触发。"""

        self._dispatch_event(
            "PREPARE_SKILL_START",
            subject=actor,
            event_actor=actor,
            trigger_target=actor,
            runtime=runtime,
        )

    def on_state_applied(self, context, instance) -> None:
        if self._depth > 0:
            return
        for binding in tuple(self._bindings):
            if binding.trigger.event != "ALLY_CONTROL_APPLIED":
                continue
            owner = self._owner(binding)
            if owner is None:
                continue
            target = context.units.get(instance.owner_id)
            if target is None or target.team_id != owner.team_id:
                continue
            conditions = binding.trigger.conditions
            if conditions.control_states and instance.state_id not in conditions.control_states:
                continue
            self._fire(
                binding,
                owner,
                trigger_state=instance,
                trigger_source_owner=instance.owner_id,
            )

    def on_damage_dealt(self, event) -> None:
        """``DAMAGE_DEALT`` 事件适配器：伤害结算后触发造成/受到伤害。"""

        if self._context.ended:
            return
        actor = self._context.units.get(event.actor_id)
        target = self._context.units.get(event.target_id)
        if actor is None or target is None:
            return
        payload = dict(event.payload or {})
        try:
            damage = int(payload.get("damage", 0) or 0)
        except (TypeError, ValueError):
            damage = 0
        if damage <= 0:
            return
        self._dispatch_event(
            "DAMAGE_DEALT",
            subject=actor,
            event_actor=actor,
            counterpart=target,
            trigger_target=target,
            payload=payload,
        )
        self._dispatch_event(
            "DAMAGE_RECEIVED",
            subject=target,
            event_actor=actor,
            counterpart=actor,
            trigger_target=target,
            payload=payload,
        )

