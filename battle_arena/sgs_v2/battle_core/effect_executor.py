from __future__ import annotations

from .context import BattleContext
from .damage_instance_coordinator import (
    DamageExecutionRejected,
    DamageInstanceCoordinator,
)
from .damage_resolution_system import DamageResolutionSystem
from .effect_result import (
    ApplyStateEffectResult,
    DamageEffectResult,
    DamageDeniedEffectResult,
    DeferredEffectResult,
    EffectExecutionResult,
    RecoverEffectResult,
    RemoveStateEffectResult,
)
from .effects import ApplyStateEffect, DamageEffect, Effect, RecoverEffect, RemoveStateEffect
from .recovery_system import RecoverySystem
from .state_lifecycle_system import StateLifecycleSystem


class EffectExecutor:
    """把纯数据 Effect 路由到已有 BattleSystem。"""

    RECOVERY_DEFERRED_REASON = "RECOVERY_SYSTEM_NOT_AVAILABLE"

    def __init__(
        self,
        damage_instance_coordinator: DamageInstanceCoordinator | DamageResolutionSystem | None = None,
        state_lifecycle_system: StateLifecycleSystem | None = None,
        recovery_system: RecoverySystem | None = None,
        *,
        damage_resolution_system: DamageResolutionSystem | None = None,
    ) -> None:
        # Phase 9.5 production composition passes DamageInstanceCoordinator. The old
        # DamageResolutionSystem constructor shape remains accepted only so callers
        # that exercise non-damage branches do not suffer a gratuitous API break.
        # It is never retained as a DamageEffect execution fallback.
        if isinstance(damage_instance_coordinator, DamageResolutionSystem):
            if damage_resolution_system is not None:
                raise TypeError(
                    "DamageResolutionSystem may be supplied either positionally or by keyword, not both"
                )
            damage_resolution_system = damage_instance_coordinator
            damage_instance_coordinator = None

        if damage_instance_coordinator is not None and not isinstance(
            damage_instance_coordinator, DamageInstanceCoordinator
        ):
            raise TypeError(
                "damage_instance_coordinator must be DamageInstanceCoordinator or None"
            )
        if damage_resolution_system is not None and not isinstance(
            damage_resolution_system, DamageResolutionSystem
        ):
            raise TypeError(
                "damage_resolution_system must be DamageResolutionSystem or None"
            )
        if state_lifecycle_system is None or not isinstance(
            state_lifecycle_system, StateLifecycleSystem
        ):
            raise TypeError("state_lifecycle_system must be StateLifecycleSystem")

        self._damage_instances = damage_instance_coordinator
        self._state_lifecycle = state_lifecycle_system
        self._recovery = recovery_system
        # 状态施加修饰器（框架注册）：签名 (context, effect) -> bool | None，
        # 返回 None 不干预，返回 True/False 覆盖该次施加的 removable。
        self._state_application_modifiers: list = []

    def register_state_application_modifier(self, modifier) -> None:
        if not callable(modifier):
            raise TypeError("modifier must be callable")
        if modifier not in self._state_application_modifiers:
            self._state_application_modifiers.append(modifier)

    def execute(
        self,
        context: BattleContext,
        effect: Effect,
    ) -> EffectExecutionResult:
        if isinstance(effect, DamageEffect):
            if self._damage_instances is None:
                raise RuntimeError(
                    "DamageEffect execution requires DamageInstanceCoordinator; "
                    "legacy DamageResolutionSystem construction is compatibility-only"
                )
            execution = self._damage_instances.execute_damage_effect(context, effect)
            if isinstance(execution, DamageExecutionRejected):
                return DamageDeniedEffectResult(
                    effect=effect,
                    execution_right=execution.evaluation,
                )
            return DamageEffectResult(
                effect=effect,
                resolution=execution.resolution,
                damage_instance_id=execution.damage_instance_id,
                partition_plan=execution.partition_plan,
                direct_losses=execution.direct_losses,
            )

        if isinstance(effect, ApplyStateEffect):
            source_skill_slot = (
                effect.source_ref.source_skill_slot
                if effect.source_ref is not None
                else None
            )
            removable = effect.removable
            for modifier in self._state_application_modifiers:
                override = modifier(context, effect)
                if override is not None:
                    removable = override
            instance = self._state_lifecycle.apply(
                context,
                state_id=effect.state_id,
                owner_id=effect.owner_id,
                source_id=effect.source_id,
                source_skill_id=effect.source_skill_id,
                source_skill_slot=source_skill_slot,
                expires_round=effect.expires_round,
                expires_phase=effect.expires_phase,
                trigger_round=effect.trigger_round,
                runtime_params=effect.runtime_params,
                priority=effect.priority,
                loss_conditions=effect.loss_conditions,
                continuous_damage_coefficient=effect.continuous_damage_coefficient,
                removable=removable,
                admission_group=effect.admission_group,
                admission_batch=effect.admission_batch,
                expires_action_end=effect.expires_action_end,
            )
            return ApplyStateEffectResult(
                effect=effect,
                state_instance=instance,
            )

        if isinstance(effect, RemoveStateEffect):
            removed = self._state_lifecycle.remove(context, effect.instance_id)
            return RemoveStateEffectResult(
                effect=effect,
                removed_state=removed,
            )

        if isinstance(effect, RecoverEffect):
            if self._recovery is None:
                return DeferredEffectResult(
                    effect=effect,
                    reason=self.RECOVERY_DEFERRED_REASON,
                )
            resolution = self._recovery.resolve(context, effect.to_request())
            return RecoverEffectResult(
                effect=effect,
                resolution=resolution,
            )

        raise TypeError(f"unsupported effect type: {type(effect).__name__}")
