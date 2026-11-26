from __future__ import annotations

from dataclasses import dataclass

from .context import BattleContext
from .damage_partition_system import DamageShareTransactionPlan
from .enums import DamageType
from .operation_identity import OperationLineage
from .recovery_system import (
    RecoveryModifierPolicy,
    RecoveryRequest,
    RecoveryResult,
    RecoverySystem,
)
from .stage9_integerization import ExactRatio
from .stage11_state_params import JianXiongStateParams, LifeStealStateParams
from .stage11_state_runtime import Stage11StateRuntime


@dataclass(frozen=True, slots=True)
class AttackerRecoveryResolution:
    basis: int
    results: tuple[RecoveryResult, ...]


class Stage11AttackerRecoverySystem:
    """690094/690095 owner: authoritative recovery basis, per-source CEIL."""

    def __init__(
        self,
        recovery_system: RecoverySystem,
        state_runtime: Stage11StateRuntime,
    ) -> None:
        self._recovery = recovery_system
        self._states = state_runtime

    @staticmethod
    def _ceil_ratio(base: int, ratio: ExactRatio) -> int:
        if base <= 0 or ratio.numerator == 0:
            return 0
        num = base * ratio.numerator
        den = ratio.denominator
        return (num + den - 1) // den

    def _jian_xiong_results(
        self,
        context: BattleContext,
        *,
        source_id: str,
        basis: int,
    ) -> list[RecoveryResult]:
        """乱世奸雄：持有者造成伤害后，治疗状态的施加者（主将）。

        基准与倒戈一致；RecoveryRequest 的 target 是 ``instance.source_id``
        （施加奸雄的武将），治疗来源仍是造成伤害的持有者。
        """

        results: list[RecoveryResult] = []
        for instance in self._states.jian_xiong_instances(context, source_id):
            params = instance.runtime_params
            assert isinstance(params, JianXiongStateParams)
            provider_id = instance.source_id
            if not provider_id:
                continue
            provider = context.units.get(provider_id)
            if provider is None:
                continue
            amount = self._ceil_ratio(basis, params.ratio)
            results.append(
                self._recovery.resolve(
                    context,
                    RecoveryRequest(
                        source_id=source_id,
                        target_id=provider_id,
                        amount=amount,
                        source_skill_id=instance.source_skill_id,
                        source_state_id=instance.state_id,
                        source_state_instance_id=instance.instance_id,
                        source_generation_id=instance.current_generation_id,
                        modifier_policy=RecoveryModifierPolicy.APPLY,
                    ),
                )
            )
        return results

    def resolve_parent_damage(
        self,
        context: BattleContext,
        *,
        lineage: OperationLineage,
        damage_result,
        resolution,
        partition_plan,
        direct_losses: tuple,
    ) -> AttackerRecoveryResolution:
        source_id = lineage.physical_attacker
        if not source_id or source_id == damage_result.target_id:
            return AttackerRecoveryResolution(0, ())
        source = context.units.get(source_id)
        if source is None or not source.is_alive:
            return AttackerRecoveryResolution(0, ())

        # Share × LifeSteal authority (2026-09-25): the partition owner supplies
        # the semantic basis. Actual committed troop loss may be smaller because
        # of target death or troop-cap overkill and must not shrink this basis.
        if isinstance(partition_plan, DamageShareTransactionPlan):
            basis = int(partition_plan.dtarget + partition_plan.dsharer_theoretical)
        else:
            basis = int(resolution.actual_target_troop_loss)
        # PROJECT_RUNTIME_DEFAULT: Distribution participant direct-loss is excluded
        # until 690094/690095 research explicitly authorizes that extension.

        results: list[RecoveryResult] = []
        for instance in self._states.lifesteal_instances(
            context, source_id, damage_result.damage_type
        ):
            params = instance.runtime_params
            assert isinstance(params, LifeStealStateParams)
            amount = self._ceil_ratio(basis, params.ratio)
            results.append(
                self._recovery.resolve(
                    context,
                    RecoveryRequest(
                        source_id=source_id,
                        target_id=source_id,
                        amount=amount,
                        source_skill_id=instance.source_skill_id,
                        source_state_id=instance.state_id,
                        source_state_instance_id=instance.instance_id,
                        source_generation_id=instance.current_generation_id,
                        modifier_policy=RecoveryModifierPolicy.APPLY,
                    ),
                )
            )
        results.extend(
            self._jian_xiong_results(context, source_id=source_id, basis=basis)
        )
        return AttackerRecoveryResolution(basis, tuple(results))

    def resolve_cleave(
        self,
        context: BattleContext,
        recovery_fact,
    ) -> AttackerRecoveryResolution:
        fact = recovery_fact.primary_damage
        source_id = fact.lineage.physical_attacker
        if not source_id or source_id == fact.target_id:
            return AttackerRecoveryResolution(0, ())
        source = context.units.get(source_id)
        if source is None or not source.is_alive:
            return AttackerRecoveryResolution(0, ())

        # Cleave resolver supplies an already-settled actual-loss basis. Share
        # actual loss is included; Distribution external participants are excluded
        # by the documented project-runtime-default.
        basis_value = recovery_fact.attacker_recovery_basis
        basis = int(fact.actual_target_troop_loss if basis_value is None else basis_value)
        results: list[RecoveryResult] = []
        for instance in self._states.lifesteal_instances(
            context, source_id, fact.damage_type
        ):
            params = instance.runtime_params
            assert isinstance(params, LifeStealStateParams)
            amount = self._ceil_ratio(basis, params.ratio)
            results.append(
                self._recovery.resolve(
                    context,
                    RecoveryRequest(
                        source_id=source_id,
                        target_id=source_id,
                        amount=amount,
                        source_skill_id=instance.source_skill_id,
                        source_state_id=instance.state_id,
                        source_state_instance_id=instance.instance_id,
                        source_generation_id=instance.current_generation_id,
                        modifier_policy=RecoveryModifierPolicy.APPLY,
                    ),
                )
            )
        results.extend(
            self._jian_xiong_results(context, source_id=source_id, basis=basis)
        )
        return AttackerRecoveryResolution(basis, tuple(results))
