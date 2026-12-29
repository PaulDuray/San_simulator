from __future__ import annotations

import dataclasses
from typing import TYPE_CHECKING

from .enums import BattlePhase
from .events import EventType
from .gang_yi_integration import (
    GANG_YI_STATE_ID,
    admission_verdict,
    gang_yi_blocks_application,
    insight_blocks_application,
    run_post_apply_purge,
)
from .immunity_integration import immunity_blocks_application
from .official_state_catalog import (
    OfficialStateId,
    get_stage10_persistent_params_type,
)
from .provider_identity import SkillProviderRef
from .skill_runtime import SkillSlot
from .stage9_state_params import (
    ComboStateParams,
    DamageShareStateParams,
    DistributionStateParams,
    GuardStateParams,
    TauntStateParams,
)
from .stage9_integerization import ExactRatio
from .stage10_state_params import (
    ContinuousDamageStateParams,
    FirstAidStateParams,
    PreparedStateParams,
    RecoveryModelKind,
    RecoveryPotencyContext,
    RecuperationStateParams,
)
from .stage11_application_policy import (
    enforce_application_conflict,
    normalize_legacy_empty_params,
    runtime_params_mutation_authorized,
)
from .state_generation import (
    PersistentLifecycleWindow,
    StateApplicationGenerationId,
    StateGenerationAllocator,
)
from .state_application import (
    ApplicationDisposition,
    StateApplicationResultStatus,
    StateApplicationTransaction,
    StateCandidate,
)
from .state_instance import StateInstance
from .state_lifetime import StateLifetimeDomain, StateLifetimeSpec
from .state_loss import StateLossCondition, state_loss_due
from .state_effectiveness import StateCauseRef, StateEffectivenessStatus
from .state_ordering import state_order_key
from .state_classification import is_control_state, resolve_source_skill_type
from .state_runtime_params import (
    EmptyStateRuntimeParams,
    StateRuntimeParams,
    state_runtime_params_event_payload,
)
from .treatment_formula import TreatmentModifierSnapshot
from .unit import effective_advancement_stars

if TYPE_CHECKING:
    from .context import BattleContext


_AUTO_EXPIRE_PHASES = frozenset(
    {
        BattlePhase.ROUND_START.value,
        BattlePhase.ROUND_END.value,
    }
)

_PHASE_ORDER = {
    "NOT_STARTED": -1,
    BattlePhase.PRE_BATTLE.value: 0,
    BattlePhase.ROUND_START.value: 1,
    BattlePhase.ACTION_ORDER.value: 2,
    BattlePhase.UNIT_ACTION_START.value: 3,
    BattlePhase.UNIT_ACTION.value: 4,
    BattlePhase.UNIT_ACTION_END.value: 5,
    BattlePhase.ROUND_END.value: 6,
    BattlePhase.BATTLE_END.value: 7,
}


_STAGE10_PERSISTENT_STATE_IDS = frozenset(
    {
        OfficialStateId.BURN.value,
        OfficialStateId.FLOOD.value,
        OfficialStateId.POISON.value,
        OfficialStateId.ROUT.value,
        OfficialStateId.SANDSTORM.value,
        OfficialStateId.REBELLION.value,
        OfficialStateId.FIRST_AID.value,
        OfficialStateId.RECUPERATION.value,
    }
)


def _is_stage10_persistent_state(
    state_id: str,
    runtime_params: StateRuntimeParams | None = None,
    duration_rounds: int | None = None,
    lifecycle_window: PersistentLifecycleWindow | None = None,
) -> bool:
    if state_id in _STAGE10_PERSISTENT_STATE_IDS:
        return True
    if isinstance(
        runtime_params,
        (ContinuousDamageStateParams, FirstAidStateParams, RecuperationStateParams),
    ):
        return True
    if lifecycle_window is not None:
        return True
    return False


class StateLifecycleSystem:
    """状态加入、显式移除与自然到期的唯一正式写入口。"""

    def __init__(
        self,
        allocator: StateGenerationAllocator | None = None,
        basis_producer: object | None = None,
        attribute_system: object | None = None,
    ) -> None:
        self._allocator = allocator or StateGenerationAllocator()
        self._basis_producer = basis_producer
        # 由 BattleSystems 注入，用于在事件里记录属性变化前后值（战报展示）。
        self.attribute_system = attribute_system
        # 由 BattleSystems 注入：威慑（intimidation）走 Shared Foundation
        # 协调器（选技能绑定/依赖边/provider 压制），其余状态仍走直连路径。
        self.state_application_coordinator = None

    # ------------------------------------------------------------------
    # 2026-10 战报：属性变化快照
    # ------------------------------------------------------------------
    _ATTRIBUTE_STAT_KEYS = (
        "attack",
        "defense",
        "speed",
        "intelligence",
        "charisma",
        "politics",
    )
    _ATTRIBUTE_STATE_ID = "runtime_attribute_bonus"
    _EFFECTIVENESS_STATE_IDS = frozenset({"false_report", "equipment_disable"})

    @classmethod
    def _snapshot_cause(cls, state_id: str) -> str | None:
        if state_id == cls._ATTRIBUTE_STATE_ID:
            return "ATTRIBUTE"
        if state_id in cls._EFFECTIVENESS_STATE_IDS:
            return "EFFECTIVENESS"
        return None

    def _attribute_values(
        self, context: BattleContext, owner_id: str
    ) -> dict[str, float] | None:
        attribute_system = getattr(self, "attribute_system", None)
        if attribute_system is None:
            return None
        unit = context.units.get(owner_id)
        if unit is None:
            return None
        values: dict[str, float] = {}
        for key in self._ATTRIBUTE_STAT_KEYS:
            if getattr(unit, key, None) is None:
                continue
            values[key] = float(attribute_system.get_attribute(context, unit, key))
        return values or None

    @staticmethod
    def _attribute_changes(
        before: dict[str, float] | None,
        after: dict[str, float] | None,
        *,
        cause: str,
    ) -> dict | None:
        if before is None or after is None:
            return None
        changes = []
        for key, new_value in after.items():
            old_value = before.get(key)
            if old_value is None or abs(new_value - old_value) < 1e-9:
                continue
            changes.append(
                {
                    "attribute": key,
                    "before": round(old_value, 1),
                    "after": round(new_value, 1),
                    "delta": round(new_value - old_value, 1),
                }
            )
        if not changes:
            return None
        return {"cause": cause, "changes": changes}

    def _begin_attribute_snapshot(
        self, context: BattleContext, state_id: str, owner_id: str
    ) -> tuple[str, str, dict[str, float] | None] | None:
        cause = self._snapshot_cause(state_id)
        if cause is None:
            return None
        return cause, owner_id, self._attribute_values(context, owner_id)

    def _finish_attribute_snapshot(
        self,
        context: BattleContext,
        snapshot: tuple[str, str, dict[str, float] | None] | None,
        payload: dict,
    ) -> None:
        if snapshot is None:
            return
        cause, owner_id, before = snapshot
        changes = self._attribute_changes(
            before,
            self._attribute_values(context, owner_id),
            cause=cause,
        )
        if changes is not None:
            payload["attribute_changes"] = changes

    # ------------------------------------------------------------------
    # v4.57 威慑重写：封禁生效/解除时，受影响武将（被封战法施加状态的
    # 持有者，含队友）的属性变化快照，供战报渲染"效果失效/效果恢复"行。
    # ------------------------------------------------------------------

    def _intimidation_seal_entries(
        self, context: BattleContext, *, owner_id=None, provider_key=None
    ) -> list[tuple]:
        """受封禁影响的状态来源分组 [(owner_id, source_id, source_skill_id)]。"""

        from .intimidation_seal_support import iter_states_sourced_by

        groups: dict[tuple, None] = {}
        for instance in iter_states_sourced_by(
            context, owner_id=owner_id, provider_key=provider_key
        ):
            groups.setdefault(
                (instance.owner_id, instance.source_id, instance.source_skill_id),
                None,
            )
        return sorted(groups, key=repr)

    def _begin_intimidation_seal_snapshot(
        self, context: BattleContext, *, owner_id=None, provider_key=None
    ):
        entries = self._intimidation_seal_entries(
            context, owner_id=owner_id, provider_key=provider_key
        )
        if not entries:
            return None
        before: dict[str, dict[str, float] | None] = {}
        for owner_id_entry, _source_id, _skill_id in entries:
            if owner_id_entry not in before:
                before[owner_id_entry] = self._attribute_values(
                    context, owner_id_entry
                )
        return {"entries": entries, "before": before}

    def _finish_intimidation_seal_snapshot(self, context: BattleContext, snapshot):
        """差分出有属性变化的来源分组；无变化返回 None。"""

        if snapshot is None:
            return None
        seal_changes: list[dict] = []
        for owner_id, source_id, source_skill_id in snapshot["entries"]:
            changes = self._attribute_changes(
                snapshot["before"].get(owner_id),
                self._attribute_values(context, owner_id),
                cause="EFFECTIVENESS",
            )
            if changes and changes.get("changes"):
                seal_changes.append(
                    {
                        "owner_id": owner_id,
                        "source_id": source_id,
                        "source_skill_id": source_skill_id,
                        "changes": changes["changes"],
                    }
                )
        return seal_changes or None

    def _publish_intimidation_seal_lines(
        self, context: BattleContext, instance: StateInstance, seal_changes
    ) -> None:
        """施加威慑后的"效果失效"行（独立 BATTLE_NOTE，结构化渲染）。"""

        if not seal_changes:
            return
        context.event_bus.publish(
            event_type=EventType.BATTLE_NOTE,
            phase=context.current_phase,
            round_no=context.current_round,
            actor_id=instance.source_id,
            target_id=instance.owner_id,
            payload={
                "intimidation_seal_changes": seal_changes,
                "mode": "suppress",
            },
        )

    def _attach_suppression_note(
        self,
        context: BattleContext,
        instance: StateInstance,
        payload: dict,
    ) -> None:
        """属性修饰施加时被压制（伪报等）导致快照无变化：记录压制来源。

        数值确实未变化（伪报持有者的指挥/被动来源状态在压制期间不生效），
        战报据此标注"暂未生效"，真实数值在压制解除的"效果恢复"行体现。
        """

        if "attribute_changes" in payload:
            return
        if instance.state_id != self._ATTRIBUTE_STATE_ID:
            return
        policy = getattr(self, "state_effectiveness_policy", None)
        if policy is None:
            return
        try:
            decision = policy.evaluate_state(context, instance)
        except (KeyError, RuntimeError):
            return
        if decision.status is StateEffectivenessStatus.EFFECTIVE:
            return
        payload["suppressed"] = True
        suppressed_by: list[str] = []
        for cause in decision.suppression_causes:
            ref = cause.source_ref
            if not isinstance(ref, StateCauseRef):
                continue
            if ref.state_instance_id not in context.states:
                continue
            suppressed_by.append(
                context.states.get(ref.state_instance_id).state_id
            )
        payload["suppressed_by"] = tuple(dict.fromkeys(suppressed_by))

    def _freeze_continuous_params(
        self,
        context: BattleContext,
        params: StateRuntimeParams,
        *,
        owner_id: str,
    ) -> StateRuntimeParams:
        if not isinstance(params, ContinuousDamageStateParams):
            return params
        basis = params.frozen_damage_basis
        if basis is None:
            return params
        if basis.tick_damage_at_application is not None:
            # 已在施加时冻结完整单跳数值（如“预备”状态转换继承），
            # 不重复结算（v5.40：幂等判断改看 tick_damage_at_application；
            # 基础值记录与看破穿透率、会心判定结果同批写入）。
            return params
        producer = self._basis_producer or getattr(
            context, "continuous_damage_basis_producer", None
        )
        if producer is None or not hasattr(producer, "freeze_base_damage"):
            return params
        if basis.source_unit_id not in context.units:
            return params
        frozen = producer.freeze_base_damage(
            context, basis, target_id=owner_id
        )
        return dataclasses.replace(params, frozen_damage_basis=frozen)

    def _freeze_prepared_payload(
        self,
        context: BattleContext,
        params: PreparedStateParams,
        *,
        owner_id: str,
        source_id: str | None,
        source_skill_id: str | None,
        source_skill_slot: SkillSlot | None,
    ) -> PreparedStateParams:
        """施加“预备”状态时，为载荷里的持续伤害/恢复参数捕获施加时冻结值。

        “同时计算水攻的伤害 / 治疗率受智力影响”：预备状态在战前施加，
        冻结基数按施加时刻的双方状态计算；转换出的正式状态直接继承。
        """

        payload = params.payload_params
        if isinstance(payload, ContinuousDamageStateParams):
            if payload.frozen_damage_basis is not None:
                return params
            producer = self._basis_producer or getattr(
                context, "continuous_damage_basis_producer", None
            )
            if producer is None:
                from .continuous_damage_basis_producer import (
                    ContinuousDamageBasisProducer,
                )

                producer = ContinuousDamageBasisProducer()
            allocator = getattr(context, "generation_allocator", None) or self._allocator
            gen_id = allocator.allocate()
            from .continuous_damage_basis_producer import (
                ContinuousDamageApplicationRequest,
            )

            captured = producer.capture(
                context,
                ContinuousDamageApplicationRequest(
                    source_id=source_id,
                    target_id=owner_id,
                    state_id=params.target_state_id,
                    application_generation_id=gen_id,
                    coefficient=(
                        params.payload_coefficient
                        if params.payload_coefficient is not None
                        else 1.0
                    ),
                    source_skill_id=source_skill_id,
                    source_skill_slot=source_skill_slot,
                ),
            )
            payload = dataclasses.replace(payload, frozen_damage_basis=captured)
            payload = self._freeze_continuous_params(context, payload, owner_id=owner_id)
            return dataclasses.replace(params, payload_params=payload)
        if isinstance(payload, (FirstAidStateParams, RecuperationStateParams)):
            payload = self._freeze_recovery_params(context, payload, source_id=source_id)
            return dataclasses.replace(params, payload_params=payload)
        return params

    def _treatment_attribute_value(
        self,
        context: BattleContext,
        source,
        attribute: str | None,
    ) -> float:
        """Read one source attribute for the ordinary treatment formula."""

        if source is None or attribute is None:
            return 0.0
        key = attribute.strip().lower()
        if key == "troops":
            return float(source.troops)
        if key == "level":
            return float(source.level)
        if key == "combat_total":
            return sum(
                float(getattr(source, name, 0.0) or 0.0)
                for name in ("attack", "defense", "speed", "intelligence")
            )
        if key == "highest_attribute":
            return max(
                float(getattr(source, name, 0.0) or 0.0)
                for name in ("attack", "defense", "speed", "intelligence")
            )
        if key == "higher_of_attack_and_intelligence":
            return max(
                float(getattr(source, "attack", 0.0) or 0.0),
                float(getattr(source, "intelligence", 0.0) or 0.0),
            )
        if key == "speed_difference":
            return float(getattr(source, "speed", 0.0) or 0.0)

        attribute_system = getattr(self, "attribute_system", None)
        if attribute_system is not None and hasattr(
            attribute_system, "get_attribute"
        ):
            value = attribute_system.get_attribute(context, source, key)
            if value is not None:
                return max(0.0, float(value))

        stats = (context.metadata.get("arena_unit_stats") or {}).get(
            source.unit_id
        ) or {}
        return max(
            0.0,
            float(
                stats.get(key, getattr(source, key, 0.0))
                or 0.0
            ),
        )

    def _freeze_recovery_params(
        self,
        context: BattleContext,
        params: StateRuntimeParams,
        *,
        source_id: str | None,
    ) -> StateRuntimeParams:
        """Freeze application-time treatment inputs for FIRST_AID."""

        if not isinstance(
            params, (FirstAidStateParams, RecuperationStateParams)
        ):
            return params
        potency = params.recovery_potency_context
        if (
            potency is None
            or params.recovery_model_kind is not RecoveryModelKind.TREATMENT_AMOUNT
        ):
            return params
        if potency.source_troops_at_application is not None:
            # 已在施加时冻结治疗参数（如“预备”状态转换继承），不重复结算。
            return params

        source = context.units.get(source_id) if source_id else None
        source_troops = None
        if source is not None:
            source_troops = min(10000, max(1, int(source.troops)))
        source_attribute = self._treatment_attribute_value(
            context, source, params.treatment_attribute
        )
        # v5.38：急救 / 休整冻结的进阶乘区取施加者（source）的有效进阶数
        # （进阶数 + 典藏 +1 + 动态 +1，上限 7）；鸭子对象回落 advancement_stars。
        advancement = effective_advancement_stars(source)
        frozen_potency = dataclasses.replace(
            potency,
            source_troops_at_application=source_troops,
            source_attribute_at_application=source_attribute,
            treatment_modifier_snapshot=TreatmentModifierSnapshot(
                red_pool_multiplier=ExactRatio(100 + 2 * advancement, 100)
            ),
        )
        return dataclasses.replace(
            params, recovery_potency_context=frozen_potency
        )

    def commit_application_transaction(
        self,
        context: BattleContext,
        transaction: StateApplicationTransaction,
    ) -> StateInstance:
        """Commit one fully-authorized Shared Foundation application transaction."""
        if not isinstance(transaction, StateApplicationTransaction):
            raise TypeError("transaction must be StateApplicationTransaction")

        candidate = transaction.candidate
        current_residents = tuple(
            sorted(
                context.states.find(
                    owner_id=candidate.owner_id,
                    state_id=candidate.state_id,
                ),
                key=lambda item: item.instance_id,
            )
        )
        current_snapshot = tuple(
            (item.instance_id, item.current_generation_id)
            for item in current_residents
        )
        if current_snapshot != transaction.expected_resident_generations:
            raise RuntimeError(
                "state application transaction precondition mismatch at physical commit"
            )

        existing = None
        if transaction.expected_existing_instance_id is not None:
            if transaction.expected_existing_instance_id not in context.states:
                raise RuntimeError(
                    "expected existing instance disappeared before physical commit"
                )
            existing = context.states.get(
                transaction.expected_existing_instance_id
            )
            if (
                existing.current_generation_id
                != transaction.expected_existing_generation_id
            ):
                raise RuntimeError(
                    "expected existing generation changed before physical commit"
                )

        if transaction.disposition in (
            ApplicationDisposition.CREATE,
            ApplicationDisposition.REPLACE,
        ):
            planned = transaction.planned_new_instance_id
            if planned is None:
                raise RuntimeError(
                    "create/replace transaction has no planned physical instance id"
                )
            if context.states.peek_next_instance_id() != planned:
                raise RuntimeError(
                    "planned physical instance id no longer matches registry sequence"
                )

        resolved_duration = candidate.duration_actions
        resolved_lifetime = transaction.final_lifetime_spec
        if resolved_duration is None and resolved_lifetime is not None:
            if resolved_lifetime.domain is StateLifetimeDomain.HOLDER_ACTION_WINDOW:
                resolved_duration = resolved_lifetime.remaining_holder_action_windows
                resolved_lifetime = None
            elif (
                resolved_lifetime.domain is StateLifetimeDomain.ROUND_CALENDAR
                and resolved_lifetime.expires_round is not None
            ):
                candidate_duration = (
                    resolved_lifetime.expires_round - context.current_round
                    if context.current_round > 0
                    else resolved_lifetime.expires_round
                )
                if candidate_duration >= 1:
                    resolved_duration = candidate_duration
                    resolved_lifetime = None
        resolved_source_type = candidate.source_skill_type or resolve_source_skill_type(
            context,
            source_id=candidate.source_id,
            source_skill_id=candidate.source_skill_id,
            source_skill_slot=candidate.source_skill_slot,
        )
        resolved_params = self._freeze_continuous_params(
            context,
            transaction.final_runtime_params,
            owner_id=candidate.owner_id,
        )
        resolved_params = self._freeze_recovery_params(
            context,
            resolved_params,
            source_id=candidate.source_id,
        )

        if transaction.disposition is ApplicationDisposition.REFRESH:
            if existing is None:
                raise RuntimeError("refresh transaction has no existing instance")
            updated = dataclasses.replace(
                existing,
                source_id=candidate.source_id,
                source_skill_id=candidate.source_skill_id,
                source_skill_slot=candidate.source_skill_slot,
                applied_round=context.current_round,
                applied_phase=context.current_phase,
                trigger_round=(
                    transaction.candidate.trigger_round
                    if transaction.candidate.trigger_round is not None
                    else existing.trigger_round
                ),
                runtime_params=resolved_params,
                current_generation_id=transaction.new_generation_id,
                lifetime_spec=resolved_lifetime,
                duration_actions=(
                    resolved_duration
                    if resolved_duration is not None
                    else existing.duration_actions
                ),
                elapsed_actions=0,
                source_skill_type=(
                    resolved_source_type or existing.source_skill_type
                ),
                priority=candidate.priority or "NORMAL",
                application_sequence=context.states.next_application_sequence(),
                loss_conditions=candidate.loss_conditions,
                bound_provider_ref=(
                    transaction.binding_payload
                    if isinstance(transaction.binding_payload, SkillProviderRef)
                    else existing.bound_provider_ref
                ),
            )
            context.states.replace(updated)
            payload = {
                "physical_instance_id": existing.instance_id,
                "state_id": existing.state_id,
                "owner_id": existing.owner_id,
                "old_application_generation_id": str(
                    existing.current_generation_id
                ),
                "new_application_generation_id": str(
                    transaction.new_generation_id
                ),
                "application_generation_id": str(
                    transaction.new_generation_id
                ),
                "old_source_id": existing.source_id,
                "new_source_id": candidate.source_id,
                "source_id": candidate.source_id,
                "source_skill_id": candidate.source_skill_id,
                "old_runtime_params_type": type(existing.runtime_params).__name__,
                "new_runtime_params_type": type(
                    transaction.final_runtime_params
                ).__name__,
                "runtime_params": state_runtime_params_event_payload(
                    transaction.final_runtime_params
                )[1],
                "transaction_path": "SHARED_FOUNDATION",
            }
            context.event_bus.publish(
                event_type=EventType.STATE_REFRESHED,
                phase=context.current_phase,
                round_no=context.current_round,
                actor_id=candidate.source_id,
                target_id=candidate.owner_id,
                payload=payload,
            )
            return updated

        new_instance_id = context.states.next_instance_id()
        if new_instance_id != transaction.planned_new_instance_id:
            raise RuntimeError("registry returned an unexpected physical instance id")
        new_instance = StateInstance(
            instance_id=new_instance_id,
            state_id=candidate.state_id,
            owner_id=candidate.owner_id,
            source_id=candidate.source_id,
            source_skill_id=candidate.source_skill_id,
            source_skill_slot=candidate.source_skill_slot,
            applied_round=context.current_round,
            applied_phase=context.current_phase,
            trigger_round=transaction.candidate.trigger_round,
            runtime_params=resolved_params,
            current_generation_id=transaction.new_generation_id,
            lifetime_spec=resolved_lifetime,
            duration_actions=resolved_duration,
            elapsed_actions=0,
            source_skill_type=resolved_source_type,
            priority=candidate.priority or "NORMAL",
            application_sequence=context.states.next_application_sequence(),
            loss_conditions=candidate.loss_conditions,
            removable=candidate.removable,
            bound_provider_ref=(
                transaction.binding_payload
                if isinstance(transaction.binding_payload, SkillProviderRef)
                else None
            ),
        )

        replaced = None
        if transaction.disposition is ApplicationDisposition.REPLACE:
            if existing is None:
                raise RuntimeError("replace transaction has no existing instance")
            replaced = context.states.remove(existing.instance_id)

        attribute_snapshot = self._begin_attribute_snapshot(
            context, new_instance.state_id, new_instance.owner_id
        )
        context.states.add(new_instance)

        if replaced is not None:
            removed_payload = self._event_payload(replaced)
            removed_payload["removal_reason"] = "REPLACED"
            removed_payload["reason"] = "REPLACED"
            context.event_bus.publish(
                event_type=EventType.STATE_REMOVED,
                phase=context.current_phase,
                round_no=context.current_round,
                actor_id=replaced.source_id,
                target_id=replaced.owner_id,
                payload=removed_payload,
            )

        applied_payload = self._event_payload(new_instance)
        self._finish_attribute_snapshot(context, attribute_snapshot, applied_payload)
        self._attach_suppression_note(context, new_instance, applied_payload)
        applied_payload["transaction_path"] = "SHARED_FOUNDATION"
        context.event_bus.publish(
            event_type=EventType.STATE_APPLIED,
            phase=context.current_phase,
            round_no=context.current_round,
            actor_id=new_instance.source_id,
            target_id=new_instance.owner_id,
            payload=applied_payload,
        )
        return new_instance

    def calculate_lifecycle_window(
        self,
        context: BattleContext,
        *,
        owner_id: str,
        duration_rounds: int,
    ) -> PersistentLifecycleWindow:
        if not isinstance(duration_rounds, int) or isinstance(duration_rounds, bool):
            raise TypeError("duration_rounds must be an int")
        if duration_rounds < 1:
            raise ValueError("duration_rounds must be >= 1")

        if (
            context.current_round == 0
            or context.current_phase == BattlePhase.PRE_BATTLE.value
        ):
            return PersistentLifecycleWindow(
                application_phase=BattlePhase.PRE_BATTLE.value,
                application_round=0,
                first_eligible_round=1,
                last_eligible_round=duration_rounds,
                max_opportunities_per_owner_round=1,
            )

        app_round = context.current_round
        app_phase = context.current_phase
        if context.action_progress.has_acted_in_round(owner_id, app_round):
            first_eligible = app_round + 1
            last_eligible = app_round + duration_rounds
        else:
            first_eligible = app_round
            last_eligible = app_round + duration_rounds - 1

        return PersistentLifecycleWindow(
            application_phase=app_phase,
            application_round=app_round,
            first_eligible_round=first_eligible,
            last_eligible_round=last_eligible,
            max_opportunities_per_owner_round=1,
        )

    @staticmethod
    def _resolve_duration_actions(
        context: BattleContext,
        *,
        expires_round: int | None,
        expires_phase: str | None,
        duration_rounds: int | None = None,
        duration_actions: int | None,
        lifecycle_window: PersistentLifecycleWindow | None,
    ) -> tuple[int | None, int | None, str | None]:
        """把回合到期锚点换算成“持有者行动次数”持续时长。

        返回 ``(duration_actions, expires_round, expires_phase)``：
        - 可换算为行动次数时，清空回合锚点，统一由行动次数计时；
        - 同回合/显式阶段到期（duration <= 0）保留原回合锚点；
        - 持续窗口状态保留原窗口，仅补充展示用持续时长。
        """

        if duration_actions is not None:
            if isinstance(duration_actions, bool) or not isinstance(
                duration_actions, int
            ):
                raise TypeError("duration_actions must be an int or None")
            if duration_actions < 1:
                raise ValueError("duration_actions must be >= 1")
            return duration_actions, expires_round, expires_phase

        if duration_rounds is not None:
            if isinstance(duration_rounds, bool) or not isinstance(
                duration_rounds, int
            ):
                raise TypeError("duration_rounds must be an int or None")
            if duration_rounds < 1:
                raise ValueError("duration_rounds must be >= 1")
            return duration_rounds, expires_round, expires_phase

        if lifecycle_window is not None:
            return (
                lifecycle_window.last_eligible_round
                - lifecycle_window.first_eligible_round
                + 1,
                expires_round,
                expires_phase,
            )

        if expires_round is not None and expires_phase is not None:
            if context.current_round > 0:
                candidate = expires_round - context.current_round
            else:
                candidate = expires_round
            if candidate >= 1:
                return candidate, None, None

        return None, expires_round, expires_phase

    def apply(self, context: BattleContext, **kwargs) -> StateInstance | None:
        """申请落地入口：刚毅/洞察拦截 + 落地后净化回调。

        拦截发生在直连路径（框架动作/引擎效果的主要施加通道）；被拦截
        的申请发布 ``STATE_APPLICATION_REJECTED`` 供战报提示，返回 None。
        ``skip_protection=True`` 供引擎内部衍生路径使用（预备状态转换等
        已接受状态的衍生落地不重新判定）。
        """

        state_id = kwargs.get("state_id")
        owner_id = kwargs.get("owner_id")
        policy = getattr(self, "state_effectiveness_policy", None)
        if (
            not kwargs.get("skip_protection")
            and policy is not None
            and state_id is not None
            and owner_id
        ):
            # 施加组（2026-11-26）：同组同批次的多个申请只做一次拦截判定。
            blocked, reason = admission_verdict(
                context,
                policy,
                owner_id=owner_id,
                state_id=state_id,
                source_id=kwargs.get("source_id"),
                runtime_params=kwargs.get("runtime_params"),
                admission_group=kwargs.get("admission_group"),
                admission_batch=kwargs.get("admission_batch"),
            )
            if reason is not None:
                context.event_bus.publish(
                    event_type=EventType.STATE_APPLICATION_REJECTED,
                    phase=context.current_phase,
                    round_no=context.current_round,
                    actor_id=kwargs.get("source_id"),
                    target_id=owner_id,
                    payload={
                        "state_id": state_id,
                        "source_skill_id": kwargs.get("source_skill_id"),
                        "reason_state_instance_id": (
                            blocked.instance_id if blocked is not None else None
                        ),
                        "reason": reason,
                        "admission_group": kwargs.get("admission_group"),
                        "admission_batch": kwargs.get("admission_batch"),
                    },
                )
                return None
        kwargs.pop("skip_protection", None)
        if (
            state_id == OfficialStateId.INTIMIDATION.value
            and self.state_application_coordinator is not None
        ):
            # 威慑走协调器路径：组字段不参与其准入，仅随申请落地。
            kwargs.pop("admission_group", None)
            kwargs.pop("admission_batch", None)
            return self._apply_intimidation_shared_foundation(context, **kwargs)
        instance = self._apply_internal(context, **kwargs)
        if instance is not None:
            run_post_apply_purge(self, context, instance)
        return instance

    def _apply_intimidation_shared_foundation(self, context, **kwargs):
        """威慑：经 Shared Foundation 协调器施加。

        绑定战法（bound_provider_ref）、依赖边注册与 provider 压制全部由
        协调器 adapters 完成；施加失败（战法已全部被威慑/刚毅拒绝等）发布
        STATE_APPLICATION_REJECTED 并返回 None，不占用实例。
        """

        expires_round = kwargs.get("expires_round")
        expires_phase = kwargs.get("expires_phase")
        lifetime = None
        if expires_round is not None:
            lifetime = StateLifetimeSpec.round_calendar(
                expires_round=expires_round,
                expires_phase=expires_phase or "ROUND_END",
            )
        runtime_params = kwargs.get("runtime_params")
        if runtime_params is None:
            runtime_params = EmptyStateRuntimeParams()
        # v4.57：封禁前快照（绑定未知，先覆盖持有者全部可封战法的受影响
        # 武将）；提交后按实际绑定差分，出战报"效果失效"行。
        seal_snapshot = self._begin_intimidation_seal_snapshot(
            context, owner_id=kwargs.get("owner_id")
        )
        candidate = StateCandidate(
            state_id=kwargs["state_id"],
            owner_id=kwargs["owner_id"],
            runtime_params_candidate=runtime_params,
            source_id=kwargs.get("source_id"),
            source_skill_id=kwargs.get("source_skill_id"),
            source_skill_slot=kwargs.get("source_skill_slot"),
            lifetime_spec=lifetime,
            trigger_round=kwargs.get("trigger_round"),
            priority=kwargs.get("priority") or "NORMAL",
            loss_conditions=kwargs.get("loss_conditions") or (),
            removable=kwargs.get("removable"),
        )
        result = self.state_application_coordinator.apply_candidate(
            context, candidate
        )
        if result.status in (
            StateApplicationResultStatus.APPLIED,
            StateApplicationResultStatus.REFRESHED,
            StateApplicationResultStatus.REPLACED,
        ):
            instance = result.instance
            ref = getattr(instance, "bound_provider_ref", None)
            if (
                seal_snapshot is not None
                and ref is not None
                and instance.state_id == OfficialStateId.INTIMIDATION.value
            ):
                # 用提交前的 before 值（此时受影响状态已被暂停，重新快照
                # 会得到零差分），按实际绑定过滤受影响分组后差分。
                committed_entries = self._intimidation_seal_entries(
                    context,
                    provider_key=(
                        ref.owner_id,
                        int(ref.skill_slot),
                        ref.skill_id,
                    ),
                )
                seal_changes: list[dict] = []
                for owner_id_entry, source_id, source_skill_id in committed_entries:
                    before = seal_snapshot["before"].get(owner_id_entry)
                    if before is None:
                        continue
                    changes = self._attribute_changes(
                        before,
                        self._attribute_values(context, owner_id_entry),
                        cause="EFFECTIVENESS",
                    )
                    if changes and changes.get("changes"):
                        seal_changes.append(
                            {
                                "owner_id": owner_id_entry,
                                "source_id": source_id,
                                "source_skill_id": source_skill_id,
                                "changes": changes["changes"],
                            }
                        )
                self._publish_intimidation_seal_lines(
                    context, instance, seal_changes or None
                )
            return instance
        context.event_bus.publish(
            event_type=EventType.STATE_APPLICATION_REJECTED,
            phase=context.current_phase,
            round_no=context.current_round,
            actor_id=kwargs.get("source_id"),
            target_id=kwargs["owner_id"],
            payload={
                "state_id": kwargs["state_id"],
                "source_skill_id": kwargs.get("source_skill_id"),
                "reason": result.status.value,
                "reason_rule_id": result.reason_rule_id,
            },
        )
        return None

    def _apply_internal(
        self,
        context: BattleContext,
        *,
        state_id: str,
        owner_id: str,
        source_id: str | None = None,
        source_skill_id: str | None = None,
        source_skill_slot: SkillSlot | None = None,
        expires_round: int | None = None,
        expires_phase: str | None = None,
          trigger_round: int | None = None,

        runtime_params: StateRuntimeParams | None = None,
        duration_rounds: int | None = None,
        lifecycle_window: PersistentLifecycleWindow | None = None,
        duration_actions: int | None = None,
        priority: str = "NORMAL",
        loss_conditions: tuple[StateLossCondition, ...] = (),
        continuous_damage_coefficient: float | None = None,
        removable: bool | None = None,
        admission_group: str | None = None,
        admission_batch: int | None = None,
        expires_action_end: bool = False,
    ) -> StateInstance:
        definition = context.states.get_definition(state_id)
        context.get_unit(owner_id)
        if source_id is not None:
            context.get_unit(source_id)
        # v5.35（奸雄装备特技）：「到持有者本人行动结束到期」。与回合锚点
        # 互斥；落地为 StateLifetimeDomain.HOLDER_ACTION_END 生命周期，
        # 由引擎在 UNIT_ACTION_END 结算（engine.settle_holder_action_end）。
        if expires_action_end:
            if expires_round is not None or expires_phase is not None:
                raise ValueError(
                    "expires_action_end cannot be combined with round/phase expiry"
                )
            if duration_rounds is not None or duration_actions is not None:
                raise ValueError(
                    "expires_action_end cannot be combined with action durations"
                )

        if source_skill_slot is not None and not isinstance(source_skill_slot, SkillSlot):
            raise TypeError(
                f"source_skill_slot must be a SkillSlot or None, got {type(source_skill_slot)}"
            )

        if source_id is not None and source_skill_id is not None:
            for existing in context.states.find(
                owner_id=owner_id,
                state_id=state_id,
                source_id=source_id,
            ):
                if existing.source_skill_id == source_skill_id:
                    if existing.source_skill_slot != source_skill_slot:
                        raise ValueError(
                            f"same-source reapply slot mismatch for state '{state_id}' on unit '{owner_id}': "
                            f"existing slot is {existing.source_skill_slot}, incoming slot is {source_skill_slot}"
                        )

        if trigger_round is not None:
            if isinstance(trigger_round, bool) or not isinstance(trigger_round, int):
                raise TypeError("trigger_round must be an int or None")
            if trigger_round < 1:
                raise ValueError("trigger_round must be >= 1")
            if (
                expires_round is None
                and duration_actions is None
                and duration_rounds is None
                and lifecycle_window is None
            ):
                duration_actions = 1

        self._validate_expiration(
            applied_round=context.current_round,
            applied_phase=context.current_phase,
            expires_round=expires_round,
            expires_phase=expires_phase,
        )

        is_stage10_persistent = _is_stage10_persistent_state(
            state_id=state_id,
            runtime_params=runtime_params,
            duration_rounds=duration_rounds,
            lifecycle_window=lifecycle_window,
        )

        resolved_duration, expires_round, expires_phase = self._resolve_duration_actions(
            context,
            expires_round=expires_round,
            expires_phase=expires_phase,
            duration_rounds=duration_rounds,
            duration_actions=duration_actions,
            lifecycle_window=lifecycle_window,
        )
        source_skill_type = resolve_source_skill_type(
            context,
            source_id=source_id,
            source_skill_id=source_skill_id,
            source_skill_slot=source_skill_slot,
        )

        if runtime_params is None:
            if definition.runtime_params_type is EmptyStateRuntimeParams:
                actual_runtime_params = EmptyStateRuntimeParams()
            else:
                try:
                    actual_runtime_params = definition.runtime_params_type()
                except TypeError:
                    actual_runtime_params = EmptyStateRuntimeParams()
        else:
            actual_runtime_params = runtime_params

        actual_runtime_params = normalize_legacy_empty_params(
            state_id,
            definition.runtime_params_type,
            actual_runtime_params,
        )

        if not isinstance(actual_runtime_params, definition.runtime_params_type):
            if is_stage10_persistent:
                expected_stage10_type = get_stage10_persistent_params_type(state_id)
                if not isinstance(actual_runtime_params, expected_stage10_type):
                    raise TypeError(
                        "runtime_params type mismatch for state "
                        f"{state_id}: expected {expected_stage10_type.__name__}, "
                        f"got {type(actual_runtime_params).__name__}"
                    )
            else:
                raise TypeError(
                    "runtime_params type mismatch for state "
                    f"{state_id}: expected {definition.runtime_params_type.__name__}, "
                    f"got {type(actual_runtime_params).__name__}"
                )

        if state_id == OfficialStateId.COMBO.value:
            existing_combo = context.states.find(
                owner_id=owner_id,
                state_id=OfficialStateId.COMBO.value,
            )
            if existing_combo:
                raise ValueError(
                    f"COMBO already exists on unit '{owner_id}', cannot stack (First-In-Wins)"
                )

        enforce_application_conflict(
            context,
            state_id=state_id,
            owner_id=owner_id,
            actual_runtime_params=actual_runtime_params,
        )

        if state_id == OfficialStateId.GUARD.value and isinstance(actual_runtime_params, GuardStateParams):
            # 本地口径：哨兵 "__applier__" 在施加时解析为状态来源（施加者）。
            if actual_runtime_params.protector_id == "__applier__":
                object.__setattr__(
                    actual_runtime_params,
                    "protector_id",
                    source_id or "",
                )
            context.get_unit(actual_runtime_params.protector_id)
            if actual_runtime_params.protector_id == owner_id:
                raise ValueError(
                    f"Self-guard is forbidden: protector_id '{actual_runtime_params.protector_id}' "
                    f"cannot equal owner_id '{owner_id}'"
                )
        if state_id == OfficialStateId.TAUNT.value and isinstance(actual_runtime_params, TauntStateParams):
            if (
                actual_runtime_params.taunt_target_id is not None
                and actual_runtime_params.taunt_target_id != source_id
            ):
                raise ValueError(
                    f"taunt_target_id '{actual_runtime_params.taunt_target_id}' "
                    f"cannot disagree with authoritative source_id '{source_id}'"
                )
        if state_id == OfficialStateId.DAMAGE_SHARE.value:
            assert isinstance(actual_runtime_params, DamageShareStateParams)
            # 本地口径（2026-11-24）：哨兵 "__applier__" 在施加时解析为状态来源
            # （施加者）——“a 的被动为 b 分担伤害”：a 施加、a 分担。
            if actual_runtime_params.sharer_id == "__applier__":
                object.__setattr__(
                    actual_runtime_params,
                    "sharer_id",
                    source_id or "",
                )
            context.get_unit(actual_runtime_params.sharer_id)
            if actual_runtime_params.sharer_id == owner_id:
                raise ValueError("Self-share is forbidden")
        if state_id == OfficialStateId.DAMAGE_SPLIT.value:
            assert isinstance(actual_runtime_params, DistributionStateParams)

        # Phase 9.5 authoritative partition application arbitration. This remains
        # inside the sole state mutation owner and does not create a stacking framework.
        self._apply_partition_precedence(context, state_id=state_id, owner_id=owner_id)

        if isinstance(actual_runtime_params, PreparedStateParams):
            # “预备”状态施加时冻结载荷参数（同时计算水攻等持续伤害）。
            actual_runtime_params = self._freeze_prepared_payload(
                context,
                actual_runtime_params,
                owner_id=owner_id,
                source_id=source_id,
                source_skill_id=source_skill_id,
                source_skill_slot=source_skill_slot,
            )

        # Phase 9.7 source-bound coexistence / refresh and Chain single-instance
        # replacement. Physical mutation remains with this lifecycle owner.
        if state_id in (OfficialStateId.CLEAVE.value, OfficialStateId.COUNTERATTACK.value, OfficialStateId.CHAIN_LINK.value):
            for existing in context.states.find(owner_id=owner_id, state_id=state_id):
                if state_id == OfficialStateId.CHAIN_LINK.value or (
                    existing.source_id == source_id and existing.source_skill_id == source_skill_id
                ):
                    self.remove(context, existing.instance_id)

        is_stage10_persistent = _is_stage10_persistent_state(
            state_id=state_id,
            runtime_params=actual_runtime_params,
            duration_rounds=duration_rounds,
            lifecycle_window=lifecycle_window,
        )

        if is_stage10_persistent:
            if expires_action_end:
                raise ValueError(
                    "expires_action_end is not supported for persistent-window states"
                )
            existing_states = context.states.find(owner_id=owner_id, state_id=state_id)
            if existing_states:
                existing = existing_states[0]
                return self.refresh(
                    context,
                    instance_id=existing.instance_id,
                    source_id=source_id,
                    source_skill_id=source_skill_id,
                    source_skill_slot=source_skill_slot,
                    duration_rounds=duration_rounds,
                    lifecycle_window=lifecycle_window,
                    runtime_params=actual_runtime_params,
                    priority=priority,
                    loss_conditions=loss_conditions,
                )

            if lifecycle_window is not None:
                actual_window = lifecycle_window
            elif duration_rounds is not None:
                actual_window = self.calculate_lifecycle_window(
                    context, owner_id=owner_id, duration_rounds=duration_rounds
                )
            elif hasattr(actual_runtime_params, "lifecycle_window"):
                actual_window = getattr(actual_runtime_params, "lifecycle_window", None)
            else:
                actual_window = None

            if resolved_duration is None and actual_window is not None:
                resolved_duration = (
                    actual_window.last_eligible_round
                    - actual_window.first_eligible_round
                    + 1
                )

            allocator = getattr(context, "generation_allocator", None) or self._allocator
            gen_id = allocator.allocate()
            inst_id = context.states.next_instance_id()

            if isinstance(
                actual_runtime_params,
                (ContinuousDamageStateParams, FirstAidStateParams, RecuperationStateParams),
            ):
                actual_runtime_params = dataclasses.replace(
                    actual_runtime_params,
                    application_generation_id=gen_id,
                    lifecycle_window=actual_window,
                )
                if isinstance(actual_runtime_params, ContinuousDamageStateParams):
                    if actual_runtime_params.frozen_damage_basis is not None:
                        updated_basis = dataclasses.replace(
                            actual_runtime_params.frozen_damage_basis,
                            application_generation_id=gen_id,
                            physical_state_instance_id=inst_id,
                            source_unit_id=source_id or actual_runtime_params.frozen_damage_basis.source_unit_id,
                        )
                        actual_runtime_params = dataclasses.replace(
                            actual_runtime_params,
                            frozen_damage_basis=updated_basis,
                        )
                    elif source_id is not None:
                        from .continuous_damage_basis_producer import (
                            ContinuousDamageApplicationRequest,
                            ContinuousDamageBasisProducer,
                        )
                        producer = self._basis_producer or getattr(context, "continuous_damage_basis_producer", None)
                        if producer is None:
                            producer = ContinuousDamageBasisProducer()
                        captured_basis = producer.capture(
                            context,
                            ContinuousDamageApplicationRequest(
                                source_id=source_id,
                                target_id=owner_id,
                                state_id=state_id,
                                application_generation_id=gen_id,
                                coefficient=(
                                    continuous_damage_coefficient
                                    if continuous_damage_coefficient is not None
                                    else 1.0
                                ),
                                source_skill_id=source_skill_id,
                                source_skill_slot=source_skill_slot,
                                physical_state_instance_id=inst_id,
                            ),
                        )
                        actual_runtime_params = dataclasses.replace(
                            actual_runtime_params,
                            frozen_damage_basis=captured_basis,
                        )

            actual_runtime_params = self._freeze_continuous_params(
                context, actual_runtime_params, owner_id=owner_id
            )
            actual_runtime_params = self._freeze_recovery_params(
                context, actual_runtime_params, source_id=source_id
            )
            instance = StateInstance(
                instance_id=inst_id,
                state_id=state_id,
                owner_id=owner_id,
                source_id=source_id,
                source_skill_id=source_skill_id,
                source_skill_slot=source_skill_slot,
                applied_round=context.current_round,
                applied_phase=context.current_phase,
                trigger_round=trigger_round,

                expires_round=expires_round,
                expires_phase=expires_phase,
                duration_actions=resolved_duration,
                elapsed_actions=0,
                source_skill_type=source_skill_type,
                priority=priority,
                application_sequence=context.states.next_application_sequence(),
                loss_conditions=loss_conditions,
                runtime_params=actual_runtime_params,
                current_generation_id=gen_id,
                lifecycle_window=actual_window,
                removable=removable,
                admission_group=admission_group,
                admission_batch=admission_batch,
            )
            attribute_snapshot = self._begin_attribute_snapshot(
                context, instance.state_id, instance.owner_id
            )
            context.states.add(instance)

            payload = self._event_payload(instance)
            self._finish_attribute_snapshot(context, attribute_snapshot, payload)
            self._attach_suppression_note(context, instance, payload)
            context.event_bus.publish(
                event_type=EventType.STATE_APPLIED,
                phase=context.current_phase,
                round_no=context.current_round,
                actor_id=source_id,
                target_id=owner_id,
                payload=payload,
            )
            return instance

        allocator = getattr(context, "generation_allocator", None) or self._allocator
        gen_id = allocator.allocate()
        instance = StateInstance(
            instance_id=context.states.next_instance_id(),
            state_id=state_id,
            owner_id=owner_id,
            source_id=source_id,
            source_skill_id=source_skill_id,
            source_skill_slot=source_skill_slot,
            applied_round=context.current_round,
            applied_phase=context.current_phase,
            trigger_round=trigger_round,

            expires_round=expires_round,
            expires_phase=expires_phase,
            duration_actions=resolved_duration,
            elapsed_actions=0,
            source_skill_type=source_skill_type,
            priority=priority,
            application_sequence=context.states.next_application_sequence(),
            loss_conditions=loss_conditions,
            runtime_params=actual_runtime_params,
            current_generation_id=gen_id,
            removable=removable,
            admission_group=admission_group,
            admission_batch=admission_batch,
            # v5.35（奸雄装备特技）：「到持有者本人行动结束到期」生命周期。
            lifetime_spec=(
                StateLifetimeSpec.holder_action_end()
                if expires_action_end
                else None
            ),
        )
        attribute_snapshot = self._begin_attribute_snapshot(
            context, instance.state_id, instance.owner_id
        )
        context.states.add(instance)

        payload = self._event_payload(instance)
        self._finish_attribute_snapshot(context, attribute_snapshot, payload)
        self._attach_suppression_note(context, instance, payload)
        context.event_bus.publish(
            event_type=EventType.STATE_APPLIED,
            phase=context.current_phase,
            round_no=context.current_round,
            actor_id=source_id,
            target_id=owner_id,
            payload=payload,
        )
        return instance

    def _apply_partition_precedence(
        self,
        context: BattleContext,
        *,
        state_id: str,
        owner_id: str,
    ) -> None:
        if state_id not in (
            OfficialStateId.DAMAGE_SHARE.value,
            OfficialStateId.DAMAGE_SPLIT.value,
        ):
            return

        existing_share = context.states.find(
            owner_id=owner_id,
            state_id=OfficialStateId.DAMAGE_SHARE.value,
        )
        existing_distribution = context.states.find(
            owner_id=owner_id,
            state_id=OfficialStateId.DAMAGE_SPLIT.value,
        )

        if state_id == OfficialStateId.DAMAGE_SPLIT.value and existing_share:
            raise ValueError(
                "DISTRIBUTION application rejected because operational precedence is DAMAGE_SHARE > DISTRIBUTION"
            )

        # One physical instance per partition family. Incoming Share terminally
        # replaces Distribution; the removed Distribution cannot resurrect later.
        to_remove: tuple[StateInstance, ...]
        if state_id == OfficialStateId.DAMAGE_SHARE.value:
            to_remove = existing_share + existing_distribution
        else:
            to_remove = existing_distribution
        for existing in to_remove:
            self.remove(context, existing.instance_id)

    def update_runtime_params(
        self,
        context: BattleContext,
        instance_id: str,
        runtime_params: StateRuntimeParams,
    ) -> StateInstance:
        """Update runtime parameters of an existing state instance in StateRegistry.

        StateRegistry remains the sole physical storage, and StateLifecycleSystem
        remains the sole physical mutation owner.
        """
        instance = context.states.get(instance_id)

        if (
            instance.state_id not in (
                OfficialStateId.GUARD.value,
                OfficialStateId.TAUNT.value,
                OfficialStateId.COMBO.value,
            )
            and not runtime_params_mutation_authorized(instance.state_id)
        ):
            raise ValueError(
                f"Runtime parameter maintenance is not authorized for state '{instance.state_id}'"
            )

        definition = context.states.get_definition(instance.state_id)
        if not isinstance(runtime_params, definition.runtime_params_type):
            if _is_stage10_persistent_state(instance.state_id):
                expected_stage10_type = get_stage10_persistent_params_type(instance.state_id)
                if not isinstance(runtime_params, expected_stage10_type):
                    raise TypeError(
                        f"runtime_params type mismatch for state {instance.state_id}: "
                        f"expected {expected_stage10_type.__name__}, "
                        f"got {type(runtime_params).__name__}"
                    )
            else:
                raise TypeError(
                    f"runtime_params type mismatch for state {instance.state_id}: "
                    f"expected {definition.runtime_params_type.__name__}, "
                    f"got {type(runtime_params).__name__}"
                )

        if instance.state_id == OfficialStateId.GUARD.value:
            assert isinstance(runtime_params, GuardStateParams)
            if isinstance(instance.runtime_params, GuardStateParams):
                if runtime_params.protector_id != instance.runtime_params.protector_id:
                    raise ValueError(
                        f"Guard protector_id is immutable: existing '{instance.runtime_params.protector_id}' "
                        f"cannot be changed to '{runtime_params.protector_id}'"
                    )
            context.get_unit(runtime_params.protector_id)
            if runtime_params.protector_id == instance.owner_id:
                raise ValueError(
                    f"Self-guard is forbidden: protector_id '{runtime_params.protector_id}' "
                    f"cannot equal owner_id '{instance.owner_id}'"
                )

        if instance.state_id == OfficialStateId.TAUNT.value:
            assert isinstance(runtime_params, TauntStateParams)
            if isinstance(instance.runtime_params, TauntStateParams):
                if runtime_params.taunt_target_id != instance.runtime_params.taunt_target_id:
                    raise ValueError(
                        f"Taunt taunt_target_id is immutable: existing '{instance.runtime_params.taunt_target_id}' "
                        f"cannot be changed to '{runtime_params.taunt_target_id}'"
                    )
            if (
                runtime_params.taunt_target_id is not None
                and runtime_params.taunt_target_id != instance.source_id
            ):
                raise ValueError(
                    f"taunt_target_id '{runtime_params.taunt_target_id}' "
                    f"cannot disagree with authoritative source_id '{instance.source_id}'"
                )

        if instance.state_id == OfficialStateId.COMBO.value:
            assert isinstance(runtime_params, ComboStateParams)

        updated = dataclasses.replace(instance, runtime_params=runtime_params)
        return context.states.replace(updated)

    def process_combo_action_start(
        self,
        context: BattleContext,
        actor_id: str,
    ) -> StateInstance | None:
        """Maintains temporary Combo status at holder ACTION_START.

        P0 Lifecycle maintenance:
        1. If remaining_actions <= 0: physically remove instance (REG-CMB-01).
        2. If remaining_actions > 0: decrement remaining_actions by 1.
        3. Returns the surviving StateInstance or None if removed / none exists.
        """
        instances = context.states.find(
            owner_id=actor_id,
            state_id=OfficialStateId.COMBO.value,
        )
        if not instances:
            return None
        instance = instances[0]
        params = instance.runtime_params
        if isinstance(params, ComboStateParams) and params.remaining_actions is not None:
            if params.remaining_actions <= 0:
                self.remove(context, instance.instance_id)
                return None
            else:
                new_params = ComboStateParams(
                    remaining_actions=params.remaining_actions - 1,
                    is_suppressed=params.is_suppressed,
                )
                return self.update_runtime_params(context, instance.instance_id, new_params)
        return instance

    def refresh(
        self,
        context: BattleContext,
        *,
        instance_id: str,
        source_id: str | None = None,
        source_skill_id: str | None = None,
        source_skill_slot: SkillSlot | None = None,
        duration_rounds: int | None = None,
        lifecycle_window: PersistentLifecycleWindow | None = None,
        runtime_params: StateRuntimeParams | None = None,
        priority: str = "NORMAL",
        loss_conditions: tuple[StateLossCondition, ...] = (),
        removable: bool | None = None,
    ) -> StateInstance:
        existing = context.states.get(instance_id)

        allocator = getattr(context, "generation_allocator", None) or self._allocator
        new_gen_id = allocator.allocate()

        new_source_id = source_id if source_id is not None else existing.source_id
        new_source_skill_id = (
            source_skill_id if source_skill_id is not None else existing.source_skill_id
        )
        new_source_skill_slot = (
            source_skill_slot if source_skill_slot is not None else existing.source_skill_slot
        )

        new_params = runtime_params if runtime_params is not None else existing.runtime_params

        is_persistent = (
            existing.lifecycle_window is not None
            or lifecycle_window is not None
            or existing.state_id in _STAGE10_PERSISTENT_STATE_IDS
            or isinstance(
                new_params,
                (ContinuousDamageStateParams, FirstAidStateParams, RecuperationStateParams),
            )
        )
        if not is_persistent:
            new_window = None
        elif lifecycle_window is not None:
            new_window = lifecycle_window
        elif duration_rounds is not None:
            new_window = self.calculate_lifecycle_window(
                context, owner_id=existing.owner_id, duration_rounds=duration_rounds
            )
        else:
            new_window = (
                getattr(new_params, "lifecycle_window", None)
                or existing.lifecycle_window
            )

        if isinstance(
            new_params,
            (ContinuousDamageStateParams, FirstAidStateParams, RecuperationStateParams),
        ):
            new_params = dataclasses.replace(
                new_params,
                application_generation_id=new_gen_id,
                lifecycle_window=new_window,
            )
            if isinstance(new_params, ContinuousDamageStateParams):
                if runtime_params is not None and runtime_params.frozen_damage_basis is not None:
                    updated_basis = dataclasses.replace(
                        runtime_params.frozen_damage_basis,
                        application_generation_id=new_gen_id,
                        physical_state_instance_id=existing.instance_id,
                        source_unit_id=new_source_id or runtime_params.frozen_damage_basis.source_unit_id,
                    )
                    new_params = dataclasses.replace(
                        new_params,
                        frozen_damage_basis=updated_basis,
                    )
                elif new_source_id is not None:
                    coef = 1.0
                    if existing.runtime_params and getattr(existing.runtime_params, "frozen_damage_basis", None):
                        old_b = existing.runtime_params.frozen_damage_basis
                        if old_b is not None:
                            coef = old_b.coefficient
                    from .continuous_damage_basis_producer import (
                        ContinuousDamageApplicationRequest,
                        ContinuousDamageBasisProducer,
                    )
                    producer = self._basis_producer or getattr(context, "continuous_damage_basis_producer", None)
                    if producer is None:
                        producer = ContinuousDamageBasisProducer()
                    captured_basis = producer.capture(
                        context,
                        ContinuousDamageApplicationRequest(
                            source_id=new_source_id,
                            target_id=existing.owner_id,
                            state_id=existing.state_id,
                            application_generation_id=new_gen_id,
                            coefficient=coef,
                            source_skill_id=new_source_skill_id,
                            source_skill_slot=new_source_skill_slot,
                            physical_state_instance_id=existing.instance_id,
                        ),
                    )
                    new_params = dataclasses.replace(
                        new_params,
                        frozen_damage_basis=captured_basis,
                    )

        # 刷新修复（2026-11-26，v4.52）：冻结数字必须在基座替换**之后**计算。
        # 此处此前先冻结、随后用未冻结的新基座覆盖，导致刷新后的持续伤害
        # 丢失 fixed_final_damage（实测水攻 872 → None）。冻结幂等：基座
        # 已带固定数字（如预备转换继承）时不重复结算。
        new_params = self._freeze_continuous_params(
            context, new_params, owner_id=existing.owner_id
        )
        new_params = self._freeze_recovery_params(
            context, new_params, source_id=new_source_id
        )

        updated = dataclasses.replace(
            existing,
            source_id=new_source_id,
            source_skill_id=new_source_skill_id,
            source_skill_slot=new_source_skill_slot,
            applied_round=context.current_round,
            applied_phase=context.current_phase,
            runtime_params=new_params,
            current_generation_id=new_gen_id,
            lifecycle_window=new_window,
            duration_actions=(
                duration_rounds
                if duration_rounds is not None
                else existing.duration_actions
            ),
            elapsed_actions=0,
            source_skill_type=resolve_source_skill_type(
                context,
                source_id=new_source_id,
                source_skill_id=new_source_skill_id,
                source_skill_slot=new_source_skill_slot,
            ),
            priority=priority,
            application_sequence=context.states.next_application_sequence(),
            loss_conditions=loss_conditions,
            removable=(
                removable if removable is not None else existing.removable
            ),
        )
        context.states.replace(updated)

        payload = {
            "physical_instance_id": existing.instance_id,
            "state_id": existing.state_id,
            "owner_id": existing.owner_id,
            "old_application_generation_id": str(existing.current_generation_id),
            "new_application_generation_id": str(new_gen_id),
            "old_source_generation_id": str(existing.current_generation_id),
            "new_source_generation_id": str(new_gen_id),
            "application_generation_id": str(new_gen_id),
            "source_generation_id": str(new_gen_id),
            "old_source_id": existing.source_id,
            "new_source_id": new_source_id,
            # v5.24：补裸 source_skill_id/source_id——战报「由于X的【Y】的作用」
            # 前缀只读裸键（对照 commit_application_transaction 路径 660-693）。
            "source_id": new_source_id,
            "source_skill_id": new_source_skill_id,
            "old_source_skill_id": existing.source_skill_id,
            "new_source_skill_id": new_source_skill_id,
            "old_source_skill_slot": existing.source_skill_slot,
            "new_source_skill_slot": new_source_skill_slot,
            "old_first_eligible_round": (
                existing.lifecycle_window.first_eligible_round
                if existing.lifecycle_window
                else None
            ),
            "new_first_eligible_round": (
                new_window.first_eligible_round if new_window else None
            ),
            "old_last_eligible_round": (
                existing.lifecycle_window.last_eligible_round
                if existing.lifecycle_window
                else None
            ),
            "new_last_eligible_round": (
                new_window.last_eligible_round if new_window else None
            ),
            "old_runtime_params_type": type(existing.runtime_params).__name__,
            "new_runtime_params_type": type(new_params).__name__,
            "runtime_params": state_runtime_params_event_payload(new_params)[1],
            "duration_actions": updated.duration_actions,
            "elapsed_actions": updated.elapsed_actions,
            "source_skill_type": updated.source_skill_type,
        }
        context.event_bus.publish(
            event_type=EventType.STATE_REFRESHED,
            phase=context.current_phase,
            round_no=context.current_round,
            actor_id=new_source_id,
            target_id=existing.owner_id,
            payload=payload,
        )
        return updated

    def is_generation_eligible_at_action_start(
        self,
        context: BattleContext,
        instance: StateInstance,
        generation_id: StateApplicationGenerationId | None = None,
    ) -> bool:
        if instance.lifecycle_window is None:
            return False
        if (
            generation_id is not None
            and instance.current_generation_id != generation_id
        ):
            return False
        window = instance.lifecycle_window
        if not window.is_round_eligible(context.current_round):
            return False
        if (
            context.action_progress.current_acting_unit is not None
            and context.action_progress.current_acting_unit != instance.owner_id
        ):
            return False
        if not context.action_progress.has_consumed_action_start(
            instance.owner_id, context.current_round
        ):
            return False
        if not context.action_progress.is_action_start_opportunity_eligible(
            instance.owner_id, context.current_round
        ):
            return False
        return True

    def is_state_eligible_at_action_start(
        self,
        context: BattleContext,
        instance: StateInstance,
    ) -> bool:
        return self.is_generation_eligible_at_action_start(
            context, instance, instance.current_generation_id
        )

    def expire_state(
        self,
        context: BattleContext,
        instance_id: str,
        *,
        expected_generation_id: StateApplicationGenerationId | None = None,
        reason: str = "DURATION_EXPIRED",
    ) -> StateInstance | None:
        if instance_id not in context.states:
            return None
        instance = context.states.get(instance_id)
        if (
            expected_generation_id is not None
            and instance.current_generation_id != expected_generation_id
        ):
            return None

        attribute_snapshot = self._begin_attribute_snapshot(
            context, instance.state_id, instance.owner_id
        )
        # v4.57 威慑：解除封禁前先快照受影响武将（恢复行差分源）。
        seal_snapshot = None
        if (
            instance.state_id == OfficialStateId.INTIMIDATION.value
            and instance.bound_provider_ref is not None
        ):
            ref = instance.bound_provider_ref
            seal_snapshot = self._begin_intimidation_seal_snapshot(
                context,
                provider_key=(
                    ref.owner_id,
                    int(ref.skill_slot),
                    ref.skill_id,
                ),
            )
        context.states.remove(instance_id)
        payload = self._event_payload(instance)
        self._finish_attribute_snapshot(context, attribute_snapshot, payload)
        if seal_snapshot is not None:
            seal_changes = self._finish_intimidation_seal_snapshot(
                context, seal_snapshot
            )
            if seal_changes:
                payload["seal_changes"] = seal_changes
        payload["application_generation_id"] = str(instance.current_generation_id)
        payload["reason"] = reason
        context.event_bus.publish(
            event_type=EventType.STATE_EXPIRED,
            phase=context.current_phase,
            round_no=context.current_round,
            actor_id=instance.source_id,
            target_id=instance.owner_id,
            payload=payload,
        )
        return instance

    def expire_if_current_generation(
        self,
        context: BattleContext,
        instance_id: str,
        generation_id: StateApplicationGenerationId,
        *,
        reason: str = "DURATION_EXPIRED",
    ) -> StateInstance | None:
        return self.expire_state(
            context,
            instance_id,
            expected_generation_id=generation_id,
            reason=reason,
        )

    def _commit_expiry_batch(
        self,
        context: BattleContext,
        instances,
        *,
        phase: str | None = None,
        round_no: int | None = None,
        include_duration_reason: bool = False,
        reason: str | None = None,
    ) -> list[StateInstance]:
        due = tuple(
            sorted(
                (
                    instance
                    for instance in instances
                    if instance.instance_id in context.states
                ),
                key=lambda item: item.instance_id,
            )
        )
        if not due:
            return []

        # RD-SF-003: complete the physical due-removal set before any event can
        # observe the envelope. Transition recomputation is orchestrated outside
        # Lifecycle after this physical commit returns.
        attribute_changes_by_id: dict[str, dict | None] = {}
        seal_snapshots: dict[str, object] = {}
        for instance in due:
            attribute_snapshot = self._begin_attribute_snapshot(
                context, instance.state_id, instance.owner_id
            )
            # v4.57 威慑：到期解除封禁，先快照受影响武将（恢复行的差分源）。
            if (
                instance.state_id == OfficialStateId.INTIMIDATION.value
                and instance.bound_provider_ref is not None
            ):
                ref = instance.bound_provider_ref
                seal_snapshots[instance.instance_id] = (
                    self._begin_intimidation_seal_snapshot(
                        context,
                        provider_key=(
                            ref.owner_id,
                            int(ref.skill_slot),
                            ref.skill_id,
                        ),
                    )
                )
            context.states.remove(instance.instance_id)
            if attribute_snapshot is not None:
                cause, owner_id, before = attribute_snapshot
                attribute_changes_by_id[instance.instance_id] = (
                    self._attribute_changes(
                        before,
                        self._attribute_values(context, owner_id),
                        cause=cause,
                    )
                )

        effective_phase = phase if phase is not None else context.current_phase
        effective_round = round_no if round_no is not None else context.current_round
        for instance in due:
            payload = self._event_payload(instance)
            changes = attribute_changes_by_id.get(instance.instance_id)
            if changes is not None:
                payload["attribute_changes"] = changes
            seal_snapshot = seal_snapshots.get(instance.instance_id)
            if seal_snapshot is not None:
                seal_changes = self._finish_intimidation_seal_snapshot(
                    context, seal_snapshot
                )
                if seal_changes:
                    payload["seal_changes"] = seal_changes
            if include_duration_reason or reason is not None:
                payload["application_generation_id"] = str(
                    instance.current_generation_id
                )
                payload["reason"] = reason or "DURATION_EXPIRED"
            context.event_bus.publish(
                event_type=EventType.STATE_EXPIRED,
                phase=effective_phase,
                round_no=effective_round,
                actor_id=instance.source_id,
                target_id=instance.owner_id,
                payload=payload,
            )
        return list(due)

    def expire_eligible_states(
        self,
        context: BattleContext,
        owner_id: str,
    ) -> list[StateInstance]:
        due = [
            inst
            for inst in context.states.find(owner_id=owner_id)
            if inst.lifecycle_window is not None
            and context.current_round >= inst.lifecycle_window.last_eligible_round
        ]
        return self._commit_expiry_batch(
            context,
            due,
            include_duration_reason=True,
        )

    def due_duration_at_action_start(
        self,
        context: BattleContext,
        owner_id: str,
    ) -> tuple[StateInstance, ...]:
        """行动开始前到期的“持有者行动次数”状态。

        持续窗口状态（DOT/急救/休整）继续由 ``lifecycle_window`` 管理，
        这里不重复移除。
        """

        due = [
            inst
            for inst in context.states.find(owner_id=owner_id)
            if inst.duration_actions is not None
            and inst.lifecycle_window is None
            and inst.elapsed_actions >= inst.duration_actions
        ]
        return tuple(sorted(due, key=state_order_key))

    def expire_duration_at_action_start(
        self,
        context: BattleContext,
        owner_id: str,
    ) -> list[StateInstance]:
        due = self.due_duration_at_action_start(context, owner_id)
        if not due:
            return []
        return self._commit_expiry_batch(
            context,
            due,
            include_duration_reason=True,
        )

    def due_loss_conditions(
        self,
        context: BattleContext,
        owner_id: str | None = None,
    ) -> tuple[StateInstance, ...]:
        instances = (
            context.states.find(owner_id=owner_id)
            if owner_id is not None
            else context.states.find()
        )
        return tuple(
            sorted(
                (
                    instance
                    for instance in instances
                    if state_loss_due(context, instance)
                ),
                key=state_order_key,
            )
        )

    def expire_loss_conditions(
        self,
        context: BattleContext,
        owner_id: str | None = None,
    ) -> list[StateInstance]:
        due = self.due_loss_conditions(context, owner_id=owner_id)
        if not due:
            return []
        return self._commit_expiry_batch(
            context,
            due,
            include_duration_reason=True,
            reason="LOSS_CONDITION",
        )

    def advance_action_end_durations(
        self,
        context: BattleContext,
        owner_id: str,
    ) -> None:
        """行动结束时：已经历回合数 +1（文档口径）。"""

        for inst in sorted(
            context.states.find(owner_id=owner_id),
            key=lambda item: item.instance_id,
        ):
            if inst.duration_actions is None:
                continue
            context.states.replace(
                dataclasses.replace(
                    inst,
                    elapsed_actions=inst.elapsed_actions + 1,
                )
            )

    # ------------------------------------------------------------------
    # 预备状态转换（“X（预备）” → 正式状态 X 的通用机制）。

    def due_prepared_conversions(
        self,
        context: BattleContext,
        owner_id: str,
    ) -> tuple[StateInstance, ...]:
        """收集持有者身上到达转换回合的“预备”状态实例。"""

        return tuple(
            instance
            for instance in context.states.find(owner_id=owner_id)
            if isinstance(instance.runtime_params, PreparedStateParams)
            and context.current_round >= instance.runtime_params.convert_round
            and not state_loss_due(context, instance)
        )

    def convert_prepared_states(
        self,
        context: BattleContext,
        due: tuple[StateInstance, ...],
    ) -> tuple[StateInstance, ...]:
        """把到期的“预备”状态转换为正式状态并移除预备实例。

        转换出的正式状态继承施加时冻结的伤害等参数；其持续窗口按“持有者
        本回合尚未行动”重新计算——因此必须在 ``mark_action_start`` 之前
        调用。若该时刻预备状态已被移除（如被驱散），则不获得正式状态。
        返回被移除的预备实例。
        """

        removed: list[StateInstance] = []
        for instance in sorted(due, key=state_order_key):
            params = instance.runtime_params
            if not isinstance(params, PreparedStateParams):
                continue
            window = None
            if params.payload_duration_rounds is not None:
                window = self.calculate_lifecycle_window(
                    context,
                    owner_id=instance.owner_id,
                    duration_rounds=params.payload_duration_rounds,
                )
            payload = params.payload_params
            if (
                isinstance(payload, ContinuousDamageStateParams)
                and params.payload_coefficient is not None
                and payload.frozen_damage_basis is not None
            ):
                payload = dataclasses.replace(
                    payload,
                    frozen_damage_basis=dataclasses.replace(
                        payload.frozen_damage_basis,
                        coefficient=params.payload_coefficient,
                    ),
                )
            self.apply(
                context,
                state_id=params.target_state_id,
                owner_id=instance.owner_id,
                source_id=instance.source_id,
                source_skill_id=instance.source_skill_id,
                source_skill_slot=instance.source_skill_slot,
                runtime_params=payload,
                skip_protection=True,
                lifecycle_window=window,
            )
            self.remove(context, instance.instance_id)
            removed.append(instance)
        return tuple(removed)

    def due_at_action_start(
        self,
        context: BattleContext,
        owner_id: str,
    ) -> tuple[StateInstance, ...]:
        due_by_id: dict[str, StateInstance] = {}
        for inst in context.states.find(owner_id=owner_id):
            legacy_due = (
                inst.lifecycle_window is not None
                and context.current_round > inst.lifecycle_window.last_eligible_round
            )
            typed_due = (
                inst.lifetime_spec is not None
                and inst.lifetime_spec.domain
                is StateLifetimeDomain.HOLDER_ACTION_WINDOW
                and inst.lifetime_spec.remaining_holder_action_windows == 1
            )
            if legacy_due or typed_due:
                due_by_id[inst.instance_id] = inst
        return tuple(
            sorted(due_by_id.values(), key=lambda item: item.instance_id)
        )

    def due_at_holder_action_end(
        self,
        context: BattleContext,
        owner_id: str,
    ) -> tuple[StateInstance, ...]:
        """v5.35（奸雄装备特技）：持有者身上全部 HOLDER_ACTION_END 域实例。"""
        return tuple(
            sorted(
                (
                    inst
                    for inst in context.states.find(owner_id=owner_id)
                    if inst.lifetime_spec is not None
                    and inst.lifetime_spec.domain
                    is StateLifetimeDomain.HOLDER_ACTION_END
                ),
                key=lambda item: item.instance_id,
            )
        )

    def settle_action_start_lifetimes(
        self,
        context: BattleContext,
        owner_id: str,
    ) -> list[StateInstance]:
        """Settle one holder action-start lifetime envelope.

        Legacy Stage10 eligible expiry and typed holder-action lifetime share one
        deterministic due-removal snapshot. Effectiveness never pauses this clock.
        """
        legacy_due = [
            inst
            for inst in context.states.find(owner_id=owner_id)
            if inst.lifecycle_window is not None
            and context.current_round > inst.lifecycle_window.last_eligible_round
        ]
        typed = [
            inst
            for inst in context.states.find(owner_id=owner_id)
            if inst.lifetime_spec is not None
            and inst.lifetime_spec.domain is StateLifetimeDomain.HOLDER_ACTION_WINDOW
        ]
        typed_due: list[StateInstance] = []
        survivor_updates: list[StateInstance] = []
        for inst in typed:
            assert inst.lifetime_spec is not None
            next_spec, due = inst.lifetime_spec.advance_holder_action_window()
            if due:
                typed_due.append(inst)
            else:
                survivor_updates.append(
                    dataclasses.replace(inst, lifetime_spec=next_spec)
                )

        due_by_id = {
            inst.instance_id: inst for inst in (*legacy_due, *typed_due)
        }
        due = tuple(
            sorted(due_by_id.values(), key=lambda item: item.instance_id)
        )

        attribute_changes_by_id: dict[str, dict | None] = {}
        seal_snapshots_by_id: dict[str, object] = {}
        for inst in due:
            attribute_snapshot = self._begin_attribute_snapshot(
                context, inst.state_id, inst.owner_id
            )
            if (
                inst.state_id == OfficialStateId.INTIMIDATION.value
                and inst.bound_provider_ref is not None
            ):
                ref = inst.bound_provider_ref
                seal_snapshots_by_id[inst.instance_id] = (
                    self._begin_intimidation_seal_snapshot(
                        context,
                        provider_key=(
                            ref.owner_id,
                            int(ref.skill_slot),
                            ref.skill_id,
                        ),
                    )
                )
            context.states.remove(inst.instance_id)
            if attribute_snapshot is not None:
                cause, owner_id, before = attribute_snapshot
                attribute_changes_by_id[inst.instance_id] = (
                    self._attribute_changes(
                        before,
                        self._attribute_values(context, owner_id),
                        cause=cause,
                    )
                )
        for updated in sorted(
            survivor_updates, key=lambda item: item.instance_id
        ):
            if updated.instance_id in context.states:
                context.states.replace(updated)

        for inst in due:
            payload = self._event_payload(inst)
            changes = attribute_changes_by_id.get(inst.instance_id)
            if changes is not None:
                payload["attribute_changes"] = changes
            seal_snapshot = seal_snapshots_by_id.get(inst.instance_id)
            if seal_snapshot is not None:
                seal_changes = self._finish_intimidation_seal_snapshot(
                    context, seal_snapshot
                )
                if seal_changes:
                    payload["seal_changes"] = seal_changes
            payload["application_generation_id"] = str(
                inst.current_generation_id
            )
            payload["reason"] = "DURATION_EXPIRED"
            context.event_bus.publish(
                event_type=EventType.STATE_EXPIRED,
                phase=context.current_phase,
                round_no=context.current_round,
                actor_id=inst.source_id,
                target_id=inst.owner_id,
                payload=payload,
            )
        return list(due)

    def settle_holder_action_end(
        self,
        context: BattleContext,
        owner_id: str,
    ) -> list[StateInstance]:
        """v5.35（奸雄装备特技）：结算「到持有者本人行动结束到期」生命周期。

        持有者行动结束（UNIT_ACTION_END）时移除其身上全部
        ``HOLDER_ACTION_END`` 域实例（确定性按 instance_id 排序，与
        ``settle_action_start_lifetimes`` 同一套快照 / STATE_EXPIRED 口径）。
        """
        due = tuple(
            sorted(
                (
                    inst
                    for inst in context.states.find(owner_id=owner_id)
                    if inst.lifetime_spec is not None
                    and inst.lifetime_spec.domain
                    is StateLifetimeDomain.HOLDER_ACTION_END
                ),
                key=lambda item: item.instance_id,
            )
        )

        attribute_changes_by_id: dict[str, dict | None] = {}
        for inst in due:
            attribute_snapshot = self._begin_attribute_snapshot(
                context, inst.state_id, inst.owner_id
            )
            context.states.remove(inst.instance_id)
            if attribute_snapshot is not None:
                cause, snapshot_owner, before = attribute_snapshot
                attribute_changes_by_id[inst.instance_id] = (
                    self._attribute_changes(
                        before,
                        self._attribute_values(context, snapshot_owner),
                        cause=cause,
                    )
                )
        for inst in due:
            payload = self._event_payload(inst)
            changes = attribute_changes_by_id.get(inst.instance_id)
            if changes is not None:
                payload["attribute_changes"] = changes
            payload["application_generation_id"] = str(
                inst.current_generation_id
            )
            payload["reason"] = "DURATION_EXPIRED"
            context.event_bus.publish(
                event_type=EventType.STATE_EXPIRED,
                phase=context.current_phase,
                round_no=context.current_round,
                actor_id=inst.source_id,
                target_id=inst.owner_id,
                payload=payload,
            )
        return list(due)

    def clear_owner_on_defeat(
        self,
        context: BattleContext,
        owner_id: str,
    ) -> list[StateInstance]:
        owner_instances = sorted(
            context.states.find(owner_id=owner_id),
            key=lambda x: x.instance_id,
        )
        for inst in owner_instances:
            if inst.instance_id in context.states:
                context.states.remove(inst.instance_id)
        for inst in owner_instances:
            payload = self._event_payload(inst)
            payload["application_generation_id"] = str(inst.current_generation_id)
            payload["removal_reason"] = "OWNER_DEFEATED"
            payload["reason"] = "OWNER_DEFEATED"
            context.event_bus.publish(
                event_type=EventType.STATE_REMOVED,
                phase=context.current_phase,
                round_no=context.current_round,
                actor_id=inst.source_id,
                target_id=inst.owner_id,
                payload=payload,
            )
        return owner_instances

    def clear_all_on_battle_end(
        self,
        context: BattleContext,
    ) -> list[StateInstance]:
        """Atomically clear every resident state at battle teardown."""
        active_instances = sorted(
            context.states.find(),
            key=lambda inst: inst.instance_id,
        )
        if not active_instances:
            return []

        for inst in active_instances:
            if inst.instance_id in context.states:
                context.states.remove(inst.instance_id)

        for inst in active_instances:
            payload = self._event_payload(inst)
            gen_str = (
                str(inst.current_generation_id)
                if inst.current_generation_id is not None
                else None
            )
            payload["current_generation_id"] = gen_str
            payload["application_generation_id"] = gen_str
            payload["source_generation_id"] = gen_str
            payload["state_instance_id"] = inst.instance_id
            payload["state_id"] = inst.state_id
            payload["state_owner_id"] = inst.owner_id
            payload["round"] = context.current_round
            payload["phase"] = context.current_phase
            payload["clear_reason"] = "BATTLE_END"
            payload["reason"] = "BATTLE_END"
            payload["removal_reason"] = "BATTLE_END"
            context.event_bus.publish(
                event_type=EventType.STATE_CLEARED_ON_BATTLE_END,
                phase=context.current_phase,
                round_no=context.current_round,
                actor_id=inst.source_id,
                target_id=inst.owner_id,
                payload=payload,
            )
        return active_instances

    def remove(
        self,
        context: BattleContext,
        instance_id: str,
        *,
        reason: str | None = None,
    ) -> StateInstance:
        """Remove one state instance and publish the matching removal fact.

        ``reason`` is the removal operation identity chosen by the coordinator.
        ``SELF_TRANSITION`` / ``STATE_MOVE`` publish the dedicated
        ``STATE_TRANSITIONED`` / ``STATE_TRANSFERRED`` events and normalize the
        payload reason to ``TRANSITION`` / ``MOVE``; all other reasons remain
        ``STATE_REMOVED``.
        """

        resident = context.states.get(instance_id)
        attribute_snapshot = self._begin_attribute_snapshot(
            context, resident.state_id, resident.owner_id
        )
        # v4.57 威慑：净化/驱散解除封禁，先快照受影响武将。
        seal_snapshot = None
        if (
            resident.state_id == OfficialStateId.INTIMIDATION.value
            and resident.bound_provider_ref is not None
        ):
            ref = resident.bound_provider_ref
            seal_snapshot = self._begin_intimidation_seal_snapshot(
                context,
                provider_key=(
                    ref.owner_id,
                    int(ref.skill_slot),
                    ref.skill_id,
                ),
            )
        instance = context.states.remove(instance_id)
        payload = self._event_payload(instance)
        self._finish_attribute_snapshot(context, attribute_snapshot, payload)
        if seal_snapshot is not None:
            seal_changes = self._finish_intimidation_seal_snapshot(
                context, seal_snapshot
            )
            if seal_changes:
                payload["seal_changes"] = seal_changes
        if reason is not None:
            display_reason = {
                "SELF_TRANSITION": "TRANSITION",
                "STATE_MOVE": "MOVE",
            }.get(reason, reason)
            payload["removal_reason"] = display_reason
            payload["reason"] = display_reason
        event_type = EventType.STATE_REMOVED
        if reason == "SELF_TRANSITION":
            event_type = EventType.STATE_TRANSITIONED
        elif reason == "STATE_MOVE":
            event_type = EventType.STATE_TRANSFERRED
        context.event_bus.publish(
            event_type=event_type,
            phase=context.current_phase,
            round_no=context.current_round,
            actor_id=instance.source_id,
            target_id=instance.owner_id,
            payload=payload,
        )
        return instance

    def due_at(
        self,
        context: BattleContext,
        *,
        round_no: int,
        phase: str,
    ) -> tuple[StateInstance, ...]:
        if round_no < 0:
            raise ValueError("round_no must be >= 0")
        if phase not in _AUTO_EXPIRE_PHASES:
            raise ValueError("phase must be ROUND_START or ROUND_END")

        due_by_id: dict[str, StateInstance] = {}
        for instance in context.states.find():
            legacy_due = (
                instance.expires_round == round_no
                and instance.expires_phase == phase
            )
            typed_due = (
                instance.lifetime_spec is not None
                and instance.lifetime_spec.is_due_at(
                    round_no=round_no, phase=phase
                )
            )
            if legacy_due or typed_due:
                due_by_id[instance.instance_id] = instance
        return tuple(
            sorted(due_by_id.values(), key=lambda item: item.instance_id)
        )

    def expire_at(
        self,
        context: BattleContext,
        *,
        round_no: int,
        phase: str,
    ) -> list[StateInstance]:
        due = self.due_at(context, round_no=round_no, phase=phase)
        return self._commit_expiry_batch(
            context,
            due,
            phase=phase,
            round_no=round_no,
        )

    @staticmethod
    def _validate_expiration(
        *,
        applied_round: int,
        applied_phase: str,
        expires_round: int | None,
        expires_phase: str | None,
    ) -> None:
        has_round = expires_round is not None
        has_phase = expires_phase is not None
        if has_round != has_phase:
            raise ValueError(
                "expires_round and expires_phase must both be set or both be None"
            )
        if expires_round is None:
            return
        if expires_round < 1:
            raise ValueError("expires_round must be >= 1")
        if expires_round < applied_round:
            raise ValueError("expires_round must be >= applied_round")
        if expires_phase not in _AUTO_EXPIRE_PHASES:
            raise ValueError("expires_phase must be ROUND_START or ROUND_END")

        if expires_round > applied_round:
            return

        try:
            applied_phase_order = _PHASE_ORDER[applied_phase]
        except KeyError as exc:
            raise ValueError(
                f"unknown applied_phase for expiration validation: {applied_phase}"
            ) from exc

        expires_phase_order = _PHASE_ORDER[expires_phase]
        if expires_phase_order <= applied_phase_order:
            raise ValueError(
                "expiration anchor must be a future lifecycle node"
            )

    @staticmethod
    def _event_payload(instance: StateInstance) -> dict[str, object]:
        params_type, params_payload = state_runtime_params_event_payload(
            instance.runtime_params
        )
        payload: dict[str, object] = {
            "instance_id": instance.instance_id,
            "state_id": instance.state_id,
            "owner_id": instance.owner_id,
            "source_id": instance.source_id,
            "source_skill_id": instance.source_skill_id,
            "applied_round": instance.applied_round,
            "applied_phase": instance.applied_phase,
            "trigger_round": instance.trigger_round,
            "expires_round": instance.expires_round,
            "expires_phase": instance.expires_phase,
            "duration_actions": instance.duration_actions,
            "elapsed_actions": instance.elapsed_actions,
            "source_skill_type": instance.source_skill_type,
            "priority": instance.priority,
            "application_sequence": instance.application_sequence,
            "trigger_chance": instance.trigger_chance,
            "removable": instance.removable,
            "admission_group": instance.admission_group,
            "admission_batch": instance.admission_batch,
            "loss_conditions": [
                {
                    "kind": condition.kind.value,
                    "ratio": condition.ratio,
                    "round_no": condition.round_no,
                }
                for condition in instance.loss_conditions
            ],
            "is_control": is_control_state(instance.state_id),
            "runtime_params_type": params_type,
            "runtime_params": params_payload,
        }
        if instance.source_skill_slot is not None:
            payload["source_skill_slot"] = instance.source_skill_slot
        if instance.bound_provider_ref is not None:
            # v4.57 威慑重写：事件携带被绑定战法（战报展示失效/恢复对象）。
            payload["bound_skill_id"] = instance.bound_provider_ref.skill_id
            payload["bound_slot"] = int(instance.bound_provider_ref.skill_slot)
        if instance.lifetime_spec is not None:
            payload["lifetime_domain"] = instance.lifetime_spec.domain.value
            payload["lifetime_expires_round"] = instance.lifetime_spec.expires_round
            payload["lifetime_expires_phase"] = instance.lifetime_spec.expires_phase
            payload["remaining_holder_action_windows"] = (
                instance.lifetime_spec.remaining_holder_action_windows
            )
        if instance.lifecycle_window is not None:
            if instance.current_generation_id is not None:
                gen_str = str(instance.current_generation_id)
                payload["application_generation_id"] = gen_str
                payload["source_generation_id"] = gen_str
            payload["first_eligible_round"] = instance.lifecycle_window.first_eligible_round
            payload["last_eligible_round"] = instance.lifecycle_window.last_eligible_round
        return payload
