from __future__ import annotations

import math
from dataclasses import dataclass, replace
from enum import Enum

from .damage_system import DamageRequest
from .enums import DamageSourceType, DamageType
from .effects import RecoverEffect
from .execution_right_system import FutureBranchKind
from .operation_identity import DamageInstanceId, OperationLineage, ChainTraversalId, SourceType
from .reaction_permission_policy import ReactionPermissionPolicy
from .recovery_system import RecoveryModifierPolicy
from .events import EventType


@dataclass(frozen=True, slots=True)
class ResolvedDamageFact:
    damage_instance_id: DamageInstanceId
    target_id: str
    lineage: OperationLineage
    damage_type: DamageType
    assigned_target_damage: int
    actual_target_troop_loss: int

    def __post_init__(self):
        if not isinstance(self.target_id, str) or not self.target_id:
            raise ValueError("Resolved damage requires a target identity")
        if not isinstance(self.damage_instance_id, DamageInstanceId):
            raise TypeError("Expected DamageInstanceId")
        if not isinstance(self.lineage, OperationLineage) or not isinstance(self.damage_type, DamageType):
            raise TypeError("Expected typed lineage and damage type")
        for amount in (self.assigned_target_damage, self.actual_target_troop_loss):
            if type(amount) is not int or amount < 0:
                raise ValueError("Damage facts require nonnegative integer amounts")


class DamageCallbackTiming(str, Enum):
    INLINE = "INLINE"
    AFTER_CLEAVE = "AFTER_CLEAVE"


class DamageCallbackAdmissionPoint:
    """The sole CHAIN_TRAVERSAL global gate caller; no other reaction ownership."""

    def __init__(self, gate, chain, state_runtime):
        self._gate = gate
        self._chain = chain
        self._states = state_runtime

    def accept(self, context, fact, *, timing=DamageCallbackTiming.INLINE):
        if not isinstance(fact, ResolvedDamageFact) or not isinstance(timing, DamageCallbackTiming):
            raise TypeError("Expected resolved fact and typed timing")
        self._gate.coordinator._validate_context(context)
        if not ReactionPermissionPolicy.can_trigger_chain(fact.lineage.source_type):
            return None
        if self._states.get_operational_chain(context, fact.target_id) is None:
            return None
        parent = str(fact.damage_instance_id)
        permit = self._gate.request_admission(FutureBranchKind.CHAIN_TRAVERSAL, parent)
        if permit is None:
            return None
        work = self._chain.create_traversal(context, fact, permit=permit)
        if timing is DamageCallbackTiming.INLINE:
            self._chain.execute(context, work)
            return None
        return work


@dataclass(frozen=True, slots=True)
class ChainDeferredWork:
    parent_damage_instance_id: DamageInstanceId
    trigger_node_id: str
    trigger_damage: int
    trigger_provenance: OperationLineage


@dataclass(frozen=True, slots=True, init=False)
class ChainTraversal:
    traversal_id: ChainTraversalId
    work: ChainDeferredWork

    def __init__(self, *args, **kwargs):
        raise TypeError("Use ChainSystem.create_traversal with an authentic permit")


@dataclass(frozen=True, slots=True)
class ChainFeedbackResult:
    damage_instance_id: DamageInstanceId
    traversal_id: ChainTraversalId
    target_id: str
    lineage: OperationLineage
    calculated_damage: int
    actual_troop_loss: int
    credited_damage: int


class ChainSystem:
    """One admitted traversal, monotonic slot cursor, restricted feedback only.

    本地口径（2026-11-14）：反馈伤害作为固定基础伤害走完整伤害管线
    （普通增减伤/保底/士气/克制/浮动/最终乘区），类型为谋略；反馈基数
    为触发者受到的最终伤害；遍历结束后按反馈最终伤害总和 × heal_ratio
    （× heal_factor）治疗施加者。伤害/治疗执行器由框架注入。
    """

    def __init__(self, state_runtime, gate, troops, defeat_cleanup_port: Any = None):
        self._states = state_runtime
        self._gate = gate
        self._finalization = gate.coordinator
        self._troops = troops
        self._defeat_cleanup = defeat_cleanup_port
        self._effect_executor = None
        self._damage_coordinator = None

    def attach_runtime(self, *, effect_executor, damage_coordinator) -> None:
        """框架装配后注入伤害/治疗执行入口（builder 调用）。"""

        self._effect_executor = effect_executor
        self._damage_coordinator = damage_coordinator

    def cancel(self, context, traversal):
        self._finalization.complete_reaction(context, traversal.traversal_id, traversal)

    def create_traversal(self, context, fact, *, permit):
        self._finalization._validate_context(context)
        if not isinstance(fact, ResolvedDamageFact):
            raise TypeError("Expected ResolvedDamageFact")
        if not ReactionPermissionPolicy.can_trigger_chain(fact.lineage.source_type):
            raise ValueError("Source is forbidden from creating Chain")
        self._gate.consume_permit(permit, FutureBranchKind.CHAIN_TRAVERSAL, str(fact.damage_instance_id))
        traversal_id = context.id_allocator.allocate_chain_traversal_id()
        cap = object.__new__(ChainTraversal)
        object.__setattr__(cap, "traversal_id", traversal_id)
        # 本地口径：反馈基数 = 触发者受到的最终伤害（非实际损兵）。
        object.__setattr__(cap, "work", ChainDeferredWork(fact.damage_instance_id,
            fact.target_id, fact.assigned_target_damage, fact.lineage))
        self._finalization._register_reaction(context, traversal_id, cap)
        return cap

    def execute(self, context, traversal):
        self._finalization.start_reaction(context, traversal.traversal_id, traversal)
        results = []
        work = traversal.work
        try:
            trigger = context.units.get(work.trigger_node_id)
            if trigger is None:
                return ()
            # Immutable battle-slot roster, not a snapshot of linked/alive candidates.
            slots = tuple(unit.unit_id for unit in sorted(context.units.values(),
                key=lambda unit: unit.lineup_position) if unit.team_id == trigger.team_id)
            chain_params = None
            chain_source_id = None
            chain_skill_id = None
            for cursor, unit_id in enumerate(slots):
                current = self._states.get_operational_chain(context, work.trigger_node_id)
                if current is None:
                    break  # local trigger liveness/state, never global re-admission
                chain_params = current.runtime_params
                chain_source_id = current.source_id
                chain_skill_id = current.source_skill_id
                context.event_bus.publish(event_type=EventType.CHAIN_SLOT_VISITED,
                    phase=context.current_phase, round_no=context.current_round,
                    target_id=unit_id, payload={"traversal_id": str(traversal.traversal_id), "cursor": cursor})
                if unit_id == work.trigger_node_id:
                    continue
                candidate = context.units.get(unit_id)
                if candidate is None or candidate.team_id != trigger.team_id:
                    continue
                if self._states.get_operational_chain(context, unit_id) is None:
                    continue
                # 无来源传递伤害（v4.79 用户口径）：施加者阵亡后反馈照常。
                # lineage 不再携带 physical_attacker（来源侧数值 / 善后全部
                # 跳过，施加者回复自然归零），统计归属记在 credit_owner。
                lineage = replace(work.trigger_provenance,
                    parent_damage_instance_id=work.parent_damage_instance_id,
                    source_type=SourceType.CHAIN_TRUE_FEEDBACK,
                    physical_attacker=None, physical_skill=current.source_skill_id,
                    credit_owner=current.source_id)
                params = current.runtime_params
                # 反馈量 = floor(最终伤害 × ratio × ratio_factor)（比例智力因子施加时冻结）。
                amount = int(math.floor(
                    work.trigger_damage * params.ratio.numerator * float(params.ratio_factor)
                    / params.ratio.denominator
                ))
                results.append(self._settle_feedback(context, traversal, unit_id, amount, lineage))
            self._settle_feedback_heal(
                context, work, chain_params, chain_source_id, chain_skill_id, results
            )
            return tuple(results)
        finally:
            self._finalization.complete_reaction(context, traversal.traversal_id, traversal)

    def _settle_feedback_heal(
        self, context, work, chain_params, chain_source_id, chain_skill_id, results
    ) -> None:
        """反馈遍历结束后：Σ 反馈最终伤害 × heal_ratio × heal_factor 治疗施加者。"""

        if self._effect_executor is None or not results:
            return
        heal_ratio = getattr(chain_params, "heal_ratio", None)
        if heal_ratio is None or not chain_source_id:
            return
        healer = context.units.get(chain_source_id)
        if healer is None or not healer.is_alive:
            return
        total = sum(int(result.calculated_damage) for result in results)
        if total <= 0:
            return
        heal_factor = float(getattr(chain_params, "heal_factor", 1.0) or 1.0)
        amount = int(math.ceil(
            total * heal_ratio.numerator * heal_factor / heal_ratio.denominator
        ))
        if amount <= 0:
            return
        self._effect_executor.execute(
            context,
            RecoverEffect(
                source_id=healer.unit_id,
                target_id=healer.unit_id,
                amount=amount,
                modifier_policy=RecoveryModifierPolicy.APPLY,
                source_skill_id=chain_skill_id,
            ),
        )

    def _settle_feedback(self, context, traversal, target_id, amount, lineage):
        self._finalization.validate_reaction(context, traversal.traversal_id, traversal, executing=True)
        if self._damage_coordinator is None:
            raise RuntimeError(
                "chain feedback requires the damage coordinator wiring (attach_runtime)"
            )
        # 本地口径：反馈伤害 = 固定基础伤害（谋略）走完整伤害管线；
        # v4.79 起为无来源伤害：跳过属性/兵力/等级分量，施加者侧会心/看破/
        # 进阶增伤/保底/士气/克制/虚弱/造成伤害增减一律不参与，不可规避，
        # 目标侧增减伤/抵御/最终减伤与伤害浮动照常。
        request = DamageRequest(
            source_id=lineage.credit_owner or "",
            target_id=target_id,
            damage_type=DamageType.STRATEGY,
            source_type=DamageSourceType.CHAIN_TRUE_FEEDBACK,
            coefficient=1.0,
            fixed_base_damage=float(amount),
            source_skill_id=lineage.physical_skill,
            sourceless=True,
            credit_owner=lineage.credit_owner,
        )
        execution = self._damage_coordinator.execute_partitioned_damage_instance(
            context,
            request,
            lineage,
            admitted_reaction=(traversal.traversal_id, traversal),
        )
        calculated = int(execution.resolution.assigned_target_damage)
        actual = int(execution.resolution.actual_target_troop_loss)
        result = ChainFeedbackResult(
            execution.damage_instance_id,
            traversal.traversal_id,
            target_id,
            lineage,
            calculated,
            actual,
            actual,
        )
        context.event_bus.publish(event_type=EventType.CHAIN_FEEDBACK,
            phase=context.current_phase, round_no=context.current_round,
            actor_id=lineage.physical_attacker, target_id=target_id,
            payload={"source_type": SourceType.CHAIN_TRUE_FEEDBACK.value,
                "damage_instance_id": str(execution.damage_instance_id),
                "traversal_id": str(traversal.traversal_id),
                "parent_damage_instance_id": str(traversal.work.parent_damage_instance_id),
                "source_skill_id": lineage.physical_skill, "credit_owner": lineage.credit_owner,
                "calculated_damage": calculated, "actual_loss": actual, "credited_damage": actual})
        return result
