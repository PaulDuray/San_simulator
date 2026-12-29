from __future__ import annotations

from .context import BattleContext
from .effects import DamageEffect, Effect, EffectSourceRef, RecoverEffect
from .equipment_effectiveness import (
    EquipmentContributionDependency,
    EquipmentEffectivenessPolicy,
    EquipmentTriggerGate,
    EquipmentTriggerGateDecision,
)
from .enums import DamageCalculationBasis, DamageSourceType
from .official_state_catalog import OfficialStateId
from .operation_identity import SourceType
from .rule_hooks import (
    RoundEndHook,
    RoundStartHook,
    RuleHook,
    UnitActionEndHook,
    UnitActionStartHook,
)
from .skill_runtime import is_equipment_slot
from .stage7_state_params import (
    PeriodicDamageStateParams,
    PeriodicRecoveryStateParams,
)
from .stage10_state_params import (
    ContinuousDamageStateParams,
    FirstAidStateParams,
    RecuperationStateParams,
)
from .damage_aftermath_port import DamageAftermathFact
from .recovery_opportunity_system import RecoveryOpportunitySystem
from .rule_intent import (
    RecoveryOpportunity,
    RuleIntent,
    RuleIntentExecutionDescriptor,
    RuleIntentKind,
)
from .state_instance import StateInstance
from .state_loss import state_loss_due
from .state_ordering import state_order_key

STATE_EFFECT_CHANCES_KEY = "arena_state_effect_chances"



ROUND_START_TRIGGER_TAG = "RULE_HOOK:ROUND_START"
UNIT_ACTION_START_TRIGGER_TAG = "RULE_HOOK:UNIT_ACTION_START"
UNIT_ACTION_END_TRIGGER_TAG = "RULE_HOOK:UNIT_ACTION_END"
ROUND_END_TRIGGER_TAG = "RULE_HOOK:ROUND_END"

_STAGE10_DOT_STATE_IDS = frozenset({
    OfficialStateId.BURN.value,
    OfficialStateId.FLOOD.value,
    OfficialStateId.POISON.value,
    OfficialStateId.ROUT.value,
    OfficialStateId.SANDSTORM.value,
    OfficialStateId.REBELLION.value,
})


class TriggerSystem:
    """读取当前状态与 typed hook，只产生确定顺序的 Effect，不执行副作用。"""

    def __init__(
        self,
        lifecycle_system: object | None = None,
        equipment_effectiveness_policy: EquipmentEffectivenessPolicy | None = None,
    ) -> None:
        self._lifecycle = lifecycle_system
        self._equipment_effectiveness_policy = equipment_effectiveness_policy
        self._equipment_trigger_gate = (
            None
            if equipment_effectiveness_policy is None
            else EquipmentTriggerGate(equipment_effectiveness_policy)
        )

    @property
    def equipment_effectiveness_policy(self) -> EquipmentEffectivenessPolicy | None:
        return self._equipment_effectiveness_policy

    def evaluate_equipment_dependency(
        self,
        context: BattleContext,
        dependency: EquipmentContributionDependency,
    ) -> EquipmentTriggerGateDecision:
        if not isinstance(dependency, EquipmentContributionDependency):
            raise TypeError("dependency must be EquipmentContributionDependency")
        if self._equipment_trigger_gate is None:
            raise RuntimeError("explicit equipment dependency has no effectiveness policy")
        return self._equipment_trigger_gate.evaluate(context, dependency)

    def _state_suppressed_by_false_report(
        self,
        context: BattleContext,
        lifecycle,
        instance: StateInstance,
    ) -> bool:
        """伪报重做（2026-11-27 本地口径）：携带者被伪报期间，其指挥/被动
        战法施加的状态触发（DOT 跳伤 / 休整 / 急救 / 状态驱动触发器）暂停。
        按状态来源判定：状态来自被伪报的指挥/被动战法 → 跳过；伪报自身
        豁免；解除后自动恢复。v5.33（本地口径）：装备特技槽来源的触发
        豁免——特技不受伪报影响（v5.34 起统一走 is_equipment_slot）。"""

        if instance.source_skill_type not in ("COMMAND", "PASSIVE"):
            return False
        if is_equipment_slot(getattr(instance, "source_skill_slot", None)):
            return False
        if not instance.source_id:
            return False
        policy = getattr(lifecycle, "state_effectiveness_policy", None)
        if policy is None:
            return False
        return bool(
            policy.effective_instances(
                context, instance.source_id, OfficialStateId.FALSE_REPORT.value
            )
        )

    def _state_sealed_by_intimidation(
        self,
        context: BattleContext,
        lifecycle,
        instance: StateInstance,
    ) -> bool:
        """威慑重写（2026-11-28 本地口径）：状态来源战法被生效中的威慑
        绑定 → 该状态的行动开始结算（DOT 跳伤 / 休整 / 状态驱动触发器）
        暂停；威慑自身豁免；解除后自动恢复。"""

        from .intimidation_seal_support import state_source_seals

        policy = getattr(lifecycle, "state_effectiveness_policy", None)
        if policy is None:
            return False
        return bool(state_source_seals(context, policy, instance))

    def collect(
        self,
        context: BattleContext,
        hook: RuleHook,
    ) -> tuple[RuleIntent, ...]:
        if not isinstance(
            hook,
            (RoundStartHook, UnitActionStartHook, UnitActionEndHook, RoundEndHook),
        ):
            raise TypeError("hook must be a RuleHook")

        lifecycle = self._lifecycle or getattr(context, "state_lifecycle", None)
        unit_action_hook = isinstance(
            hook, (UnitActionStartHook, UnitActionEndHook)
        )

        matched: list[StateInstance] = []
        for instance in context.states.find():
            if state_loss_due(context, instance):
                continue
            # 伪报重做（2026-11-27 本地口径）：被伪报的指挥/被动战法所施加
            # 的状态触发（DOT 跳伤 / 休整 / 状态驱动触发器）暂停。
            if self._state_suppressed_by_false_report(
                context, lifecycle, instance
            ):
                continue
            # 威慑重写（2026-11-28 本地口径）：来源战法被封的状态触发暂停。
            if self._state_sealed_by_intimidation(
                context, lifecycle, instance
            ):
                continue
            if unit_action_hook and instance.owner_id != hook.actor_id:
                continue

            if isinstance(hook, UnitActionStartHook) and (
                instance.state_id in _STAGE10_DOT_STATE_IDS
                or isinstance(instance.runtime_params, ContinuousDamageStateParams)
                or instance.state_id == OfficialStateId.RECUPERATION.value
                or isinstance(instance.runtime_params, RecuperationStateParams)
            ):
                # 本地扩展（2026-11-19）：定义声明了其他行动开始阶段的状态
                # 不进 DOT 收集，由框架对应阶段（states/special/skills）结算。
                definition = context.states.get_definition(instance.state_id)
                if (
                    getattr(definition, "action_start_phase", None) is not None
                    and definition.action_start_phase
                    != "on_action_start_dot"
                ):
                    continue
                eligible = False
                if lifecycle is not None and hasattr(lifecycle, "is_state_eligible_at_action_start"):
                    eligible = lifecycle.is_state_eligible_at_action_start(context, instance)
                elif instance.lifecycle_window is not None:
                    eligible = instance.lifecycle_window.is_round_eligible(context.current_round)
                if eligible:
                    matched.append(instance)
                continue

            definition = context.states.get_definition(instance.state_id)
            if (
                instance.trigger_round is not None
                and instance.trigger_round != context.current_round
            ):
                continue
            if isinstance(hook, RoundStartHook):
                required_tag = ROUND_START_TRIGGER_TAG
            elif isinstance(hook, UnitActionStartHook):
                required_tag = UNIT_ACTION_START_TRIGGER_TAG
            elif isinstance(hook, UnitActionEndHook):
                required_tag = UNIT_ACTION_END_TRIGGER_TAG
            else:
                required_tag = ROUND_END_TRIGGER_TAG
            if required_tag in definition.tags:
                matched.append(instance)

        intents: list[RuleIntent] = []
        unit_order = self._unit_order(context, hook)
        for instance in sorted(
            matched,
            key=lambda item: (
                unit_order.get(item.owner_id, len(unit_order)),
                state_order_key(item),
            ),
        ):
            if not self._trigger_chance_passes(context, instance):
                continue
            intents.extend(self._intents_for_state(instance))
        return tuple(intents)

    @staticmethod
    def _trigger_chance_passes(context: BattleContext, instance: StateInstance) -> bool:
        chance = instance.trigger_chance
        if chance is None:
            chance = (context.metadata.get(STATE_EFFECT_CHANCES_KEY) or {}).get(
                instance.instance_id
            )
        if chance is None or chance >= 1.0:
            return True
        if chance <= 0.0:
            return False
        return context.random.chance(chance)

    @staticmethod
    def _unit_order(context: BattleContext, hook: RuleHook) -> dict[str, int]:
        if isinstance(hook, (UnitActionStartHook, UnitActionEndHook)):
            return {hook.actor_id: 0}

        history = context.metadata.get("round_action_orders") or {}
        desired_round = None
        if isinstance(hook, RoundStartHook) and hook.round_no > 1:
            desired_round = hook.round_no - 1
        elif isinstance(hook, RoundEndHook):
            desired_round = hook.round_no
        if desired_round is not None and isinstance(history, dict):
            recorded = history.get(desired_round)
            if recorded:
                return {
                    unit_id: index
                    for index, unit_id in enumerate(recorded)
                    if isinstance(unit_id, str)
                }

        # Round 1 has no previous action order: use raw speed / lineup without
        # first-strike or ambush state influence.
        fallback = sorted(
            (unit for unit in context.units.values() if unit.is_alive),
            key=lambda unit: (
                -float(getattr(unit, "speed", 0.0) or 0.0),
                int(unit.lineup_position) if unit.lineup_position is not None else 99,
                unit.unit_id,
            ),
        )
        return {unit.unit_id: index for index, unit in enumerate(fallback)}

    def collect_after_damage(
        self,
        context: BattleContext,
        target_id: str,
        aftermath_fact: DamageAftermathFact,
    ) -> tuple[RecoveryOpportunity, ...]:
        """Collect FIRST_AID recovery opportunities after settled damage (STAGE10.md §15, §23)."""
        if not target_id or target_id not in context.units:
            return ()

        lifecycle = self._lifecycle or getattr(context, "state_lifecycle", None)
        if lifecycle is not None and hasattr(lifecycle, "expire_loss_conditions"):
            lifecycle.expire_loss_conditions(context, target_id)

        matched: list[StateInstance] = []
        for instance in context.states.find(owner_id=target_id):
            if state_loss_due(context, instance):
                continue
            # 伪报重做（2026-11-27 本地口径）：被伪报的指挥/被动战法的急救
            # 暂停（文档口径：伪报期间急救回血全部暂时失效）。
            if self._state_suppressed_by_false_report(
                context, lifecycle, instance
            ):
                continue
            if (
                instance.state_id == OfficialStateId.FIRST_AID.value
                or isinstance(instance.runtime_params, FirstAidStateParams)
            ):
                if instance.lifecycle_window is not None and not instance.lifecycle_window.is_round_eligible(
                    context.current_round
                ):
                    continue
                matched.append(instance)

        matched.sort(key=state_order_key)
        opportunities: list[RecoveryOpportunity] = []
        for instance in matched:
            if not self._trigger_chance_passes(context, instance):
                continue
            opportunities.append(
                RecoveryOpportunitySystem.make_first_aid_opportunity(instance, aftermath_fact)
            )
        return tuple(opportunities)

    @classmethod
    def _effects_for_state(cls, instance: StateInstance) -> tuple[RuleIntent, ...]:

        return cls._intents_for_state(instance)

    @staticmethod
    def _intents_for_state(instance: StateInstance) -> tuple[RuleIntent, ...]:
        params = instance.runtime_params

        if instance.state_id == OfficialStateId.RECUPERATION.value or isinstance(params, RecuperationStateParams):
            return (
                RecoveryOpportunitySystem.make_recuperation_opportunity(instance),
            )

        if isinstance(params, PeriodicRecoveryStateParams):
            desc = RuleIntentExecutionDescriptor(
                intent_kind=RuleIntentKind.EFFECT,
                intent_owner_id=instance.owner_id,
                state_owner_id=instance.owner_id,
                target_id=instance.owner_id,
                state_instance_id=instance.instance_id,
                state_generation_id=instance.current_generation_id,
                execution_domain="STATE_RESOLUTION",
            )
            return (
                RecoverEffect(
                    source_id=instance.source_id,
                    target_id=instance.owner_id,
                    amount=params.amount,
                    source_skill_id=instance.source_skill_id,
                    source_state_id=instance.state_id,
                    source_state_instance_id=instance.instance_id,
                    execution_descriptor=desc,
                ),
            )

        if isinstance(params, ContinuousDamageStateParams):
            basis = params.frozen_damage_basis
            if basis is None:
                raise ValueError(
                    "continuous damage state requires frozen_damage_basis for DamageSystem attribution"
                )
            source_id = basis.source_unit_id or instance.source_id
            if source_id is None:
                raise ValueError(
                    "continuous damage state requires source_id for DamageSystem attribution"
                )
            source_skill_id = basis.source_skill_id or instance.source_skill_id
            source_skill_slot = (
                basis.source_skill_slot
                if basis.source_skill_slot is not None
                else instance.source_skill_slot
            )
            source_ref = EffectSourceRef(
                stage9_source_type=SourceType.PERIODIC_DAMAGE,
                source_unit_id=source_id,
                source_skill_id=source_skill_id,
                source_skill_slot=source_skill_slot,
            )
            desc = RuleIntentExecutionDescriptor(
                intent_kind=RuleIntentKind.EFFECT,
                intent_owner_id=instance.owner_id,
                state_owner_id=instance.owner_id,
                target_id=instance.owner_id,
                source_ref=source_ref,
                state_instance_id=instance.instance_id,
                state_generation_id=basis.application_generation_id,
                execution_domain="STATE_RESOLUTION",
            )
            damage_type = basis.damage_type
            coefficient = basis.coefficient
            # v5.40（用户口径）：tick 走冻结数值通道——施加时算出的完整
            # 单跳数值（含施加时双方一般增减伤、施加方最终增伤、施加时虎嗔
            # 层数、进阶、士气、克制、会心判定）随请求下发，结算时只乘持有
            # 者**当时**的最终减伤序列；会心不掷（取施加时结果）、无随机
            # 浮动；看破穿透取施加时冻结值。冻结数值缺失时（producer 缺失
            # / 冻结失败兜底）回退 v5.13 的 fixed_base_damage 路径（乘区与
            # 增减伤全实时、可会心）。旧 stage7 PeriodicDamageStateParams
            # 不受影响。
            if basis.tick_damage_at_application is not None:
                calc_basis = DamageCalculationBasis.LIVE_RUNTIME
                frozen_basis = None
                source_gen_id = basis.application_generation_id
                fixed_base_damage = None
                frozen_tick_damage = basis.tick_damage_at_application
                frozen_pierce_rate = basis.pierce_rate_at_application
                frozen_critical_triggered = bool(
                    basis.critical_at_application
                )
                frozen_critical_state_id = (
                    basis.critical_state_id_at_application
                )
            else:
                calc_basis = DamageCalculationBasis.LIVE_RUNTIME
                frozen_basis = None
                source_gen_id = basis.application_generation_id
                fixed_base_damage = basis.base_damage_at_application
                frozen_tick_damage = None
                frozen_pierce_rate = None
                frozen_critical_triggered = False
                frozen_critical_state_id = None
        elif isinstance(params, PeriodicDamageStateParams):
            if instance.source_id is None:
                raise ValueError(
                    "periodic damage state requires source_id for DamageSystem attribution"
                )
            source_id = instance.source_id
            source_skill_id = instance.source_skill_id
            source_skill_slot = instance.source_skill_slot
            source_ref = EffectSourceRef(
                stage9_source_type=SourceType.PERIODIC_DAMAGE,
                source_unit_id=instance.source_id,
                source_skill_id=instance.source_skill_id,
                source_skill_slot=instance.source_skill_slot,
            )
            desc = RuleIntentExecutionDescriptor(
                intent_kind=RuleIntentKind.EFFECT,
                intent_owner_id=instance.owner_id,
                state_owner_id=instance.owner_id,
                target_id=instance.owner_id,
                source_ref=source_ref,
                state_instance_id=instance.instance_id,
                state_generation_id=instance.current_generation_id,
                execution_domain="STATE_RESOLUTION",
            )
            damage_type = params.damage_type
            coefficient = params.coefficient
            calc_basis = DamageCalculationBasis.LIVE_RUNTIME
            frozen_basis = None
            source_gen_id = None
            fixed_base_damage = None
            frozen_tick_damage = None
            frozen_pierce_rate = None
            frozen_critical_triggered = False
            frozen_critical_state_id = None
        else:
            return ()

        return (
            DamageEffect(
                source_id=source_id,
                target_id=instance.owner_id,
                damage_type=damage_type,
                source_type=DamageSourceType.CONTINUOUS,
                coefficient=coefficient,
                source_skill_id=source_skill_id,
                source_state_id=instance.state_id,
                source_state_instance_id=instance.instance_id,
                source_ref=source_ref,
                execution_descriptor=desc,
                calculation_basis=calc_basis,
                frozen_basis=frozen_basis,
                source_generation_id=source_gen_id,
                fixed_base_damage=fixed_base_damage,
                frozen_tick_damage=frozen_tick_damage,
                frozen_pierce_rate=frozen_pierce_rate,
                frozen_critical_triggered=frozen_critical_triggered,
                frozen_critical_state_id=frozen_critical_state_id,
            ),
        )
