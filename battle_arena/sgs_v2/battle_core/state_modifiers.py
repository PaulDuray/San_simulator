"""Typed additive modifiers backed by canonical state storage and effectiveness.

IDs below are internal Runtime representations, not official client state IDs.
Mutation, expiry, provider suppression and finalization remain existing owners.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .context import BattleContext
from .numeric_validation import validate_finite_number
from .skill_definition import SkillType
from .skill_runtime import SkillRuntime, SkillSlot
from .state_definition import StateDefinition
from .state_effectiveness import StateEffectivenessPolicy
from .state_application import ApplicationDisposition, StateCandidate, StateConflictDecision
from .state_instance import StateInstance
from .state_registry import StateRegistry
from .state_runtime_params import StateRuntimeParams
from .unit import UnitRuntime
from .enums import DamageType
from .damage_rule_provider import DamageRuleCollection, DamageRuleProvider, StateDamageRuleProvider
from .damage_rule_models import RuleContributionSource
from .damage_modifiers import DamageModifierContribution, DamageModifierKind, DamageModifierOperation, DamageModifierPhase
from .received_recovery_modifier import (
    RECEIVED_RECOVERY_BONUS_STATE_ID,
    SOURCE_RECOVERY_BONUS_STATE_ID,
    ReceivedRecoveryBonusParams,
)
from .action_start_recovery_damage import ACTION_START_RECOVERY_DAMAGE_STATE_ID, ActionStartRecoveryDamageParams
from .temporary_damage_pool import TEMPORARY_DAMAGE_POOL_STATE_ID, TemporaryDamagePoolParams

if TYPE_CHECKING:
    from .damage_system import DamageRequest

ATTRIBUTE_BONUS_STATE_ID = "runtime_attribute_bonus"
ACTIVATION_RATE_BONUS_STATE_ID = "runtime_activation_rate_bonus"
INCOMING_DAMAGE_REDUCTION_STATE_ID = "runtime_incoming_damage_reduction"


@dataclass(frozen=True, slots=True)
class IncomingDamageReductionParams(StateRuntimeParams):
    damage_type: DamageType
    rate: float

    def __post_init__(self) -> None:
        if not isinstance(self.damage_type, DamageType):
            raise TypeError("damage_type must be DamageType")
        object.__setattr__(self, "rate", validate_finite_number(self.rate, "rate", minimum=0, maximum=1))


@dataclass(frozen=True, slots=True)
class AttributeBonusParams(StateRuntimeParams):
    attribute: str
    amount: float
    mode: str = field(default="flat", kw_only=True)
    # percent 模式冻结的结算基数（2026-11-21 口径）：战前准备阶段施加冻结
    # 战前基础值（面板白值），战斗中施加冻结战斗基础值快照；None 回落动态基数。
    base_value: float | None = field(default=None, kw_only=True)

    def __post_init__(self) -> None:
        if self.attribute not in (
            "attack",
            "defense",
            "intelligence",
            "speed",
            "charisma",
            "politics",
        ):
            raise ValueError("unsupported attribute")
        object.__setattr__(self, "amount", validate_finite_number(self.amount, "amount"))
        if self.mode not in ("flat", "percent"):
            raise ValueError("attribute bonus mode must be flat or percent")
        if self.base_value is not None:
            object.__setattr__(
                self,
                "base_value",
                validate_finite_number(self.base_value, "base_value"),
            )


@dataclass(frozen=True, slots=True)
class ActivationRateBonusParams(StateRuntimeParams):
    skill_type: SkillType
    amount: float
    skill_slot: SkillSlot | None = field(default=None, kw_only=True)

    def __post_init__(self) -> None:
        if not isinstance(self.skill_type, SkillType) or self.skill_type not in (SkillType.ACTIVE, SkillType.ASSAULT):
            raise ValueError("activation bonus requires ACTIVE or ASSAULT")
        object.__setattr__(self, "amount", validate_finite_number(self.amount, "amount"))
        if self.skill_slot is not None and not isinstance(self.skill_slot, SkillSlot):
            raise TypeError("skill_slot must be SkillSlot or None")


def _validate_stack(params):
    if any(not isinstance(v, str) or not v.strip() for v in (params.stack_key, params.stack_group)):
        raise ValueError("bounded modifiers require stack key and group")
    if type(params.max_stacks) is not int or params.max_stacks < 1:
        raise ValueError("max_stacks must be a positive integer")


@dataclass(frozen=True, slots=True)
class BoundedAttributeBonusParams(AttributeBonusParams):
    stack_key: str
    stack_group: str
    max_stacks: int

    def __post_init__(self):
        AttributeBonusParams.__post_init__(self)
        _validate_stack(self)


@dataclass(frozen=True, slots=True)
class BoundedActivationRateBonusParams(ActivationRateBonusParams):
    stack_key: str
    stack_group: str
    max_stacks: int

    def __post_init__(self):
        ActivationRateBonusParams.__post_init__(self)
        _validate_stack(self)


MODIFIER_STATE_DEFINITIONS = (
    StateDefinition(TEMPORARY_DAMAGE_POOL_STATE_ID, "临时伤害抵挡兵池", runtime_params_type=TemporaryDamagePoolParams),
    StateDefinition(ACTION_START_RECOVERY_DAMAGE_STATE_ID, "行动开始恢复衍生伤害", runtime_params_type=ActionStartRecoveryDamageParams),
    StateDefinition(RECEIVED_RECOVERY_BONUS_STATE_ID, "受到治疗提升", runtime_params_type=ReceivedRecoveryBonusParams),
    # v5.35（装备特技扶危）：施疗侧恢复提升（同 ReceivedRecoveryBonusParams）。
    StateDefinition(SOURCE_RECOVERY_BONUS_STATE_ID, "造成的恢复效果提升", runtime_params_type=ReceivedRecoveryBonusParams),
    StateDefinition(INCOMING_DAMAGE_REDUCTION_STATE_ID, "受到伤害降低", runtime_params_type=IncomingDamageReductionParams),
    StateDefinition(ATTRIBUTE_BONUS_STATE_ID, "属性修饰", runtime_params_type=AttributeBonusParams),
    StateDefinition(ACTIVATION_RATE_BONUS_STATE_ID, "发动率修饰", runtime_params_type=ActivationRateBonusParams),
)


def _modifier_dimension(params):
    if isinstance(params, ActivationRateBonusParams):
        return (params.skill_type, params.skill_slot)
    return getattr(params, "attribute", getattr(params, "damage_type", None))


def modifier_conflict_rule(context: BattleContext, candidate: StateCandidate,
                           residents: tuple[StateInstance, ...]) -> StateConflictDecision | None:
    """Distinct provider/dimension contributions coexist; duplicates cannot stack.

    This is an internal additive-contribution policy, not a general rule for
    stacking arbitrary official game states.
    """
    if candidate.state_id not in (ATTRIBUTE_BONUS_STATE_ID, ACTIVATION_RATE_BONUS_STATE_ID, INCOMING_DAMAGE_REDUCTION_STATE_ID, RECEIVED_RECOVERY_BONUS_STATE_ID, SOURCE_RECOVERY_BONUS_STATE_ID, ACTION_START_RECOVERY_DAMAGE_STATE_ID):
        return None
    params = candidate.runtime_params_candidate
    dimension = _modifier_dimension(params)
    if isinstance(params, (BoundedAttributeBonusParams, BoundedActivationRateBonusParams)):
        matches = tuple(r for r in residents
            if (r.source_id, r.source_skill_id, r.source_skill_slot) ==
               (candidate.source_id, candidate.source_skill_id, candidate.source_skill_slot)
            and getattr(r.runtime_params, "stack_group", None) == params.stack_group
            and _modifier_dimension(r.runtime_params) == dimension)
        if any(r.runtime_params.stack_key == params.stack_key for r in matches):
            return StateConflictDecision(ApplicationDisposition.REJECT_CONFLICT, "MODIFIER_DUPLICATE_STACK")
        if len(matches) >= params.max_stacks:
            return StateConflictDecision(ApplicationDisposition.REJECT_CONFLICT, "MODIFIER_STACK_CAP")
        return StateConflictDecision(ApplicationDisposition.CREATE, "MODIFIER_STACK_CREATE")
    for resident in residents:
        resident_dimension = _modifier_dimension(resident.runtime_params)
        if (resident.source_id, resident.source_skill_id, resident.source_skill_slot, resident_dimension) == (
            candidate.source_id, candidate.source_skill_id, candidate.source_skill_slot, dimension,
        ):
            return StateConflictDecision(ApplicationDisposition.REJECT_CONFLICT, "MODIFIER_DUPLICATE_SOURCE")
    return StateConflictDecision(ApplicationDisposition.CREATE, "MODIFIER_DISTINCT_SOURCE_CREATE")


def register_modifier_state_definitions(registry: StateRegistry) -> None:
    for definition in MODIFIER_STATE_DEFINITIONS:
        try:
            resident = registry.get_definition(definition.state_id)
        except KeyError:
            registry.register_definition(definition)
        else:
            if resident != definition:
                raise ValueError(f"incompatible modifier schema: {definition.state_id}")


class StateModifierSupport:
    def __init__(self, state_effectiveness_policy: StateEffectivenessPolicy) -> None:
        self._policy = state_effectiveness_policy

    def modify_attribute(self, *, context: BattleContext, unit: UnitRuntime,
                         attribute: str, base_value: float) -> float:
        flat = 0.0
        percent_total = 0.0
        for item in self._policy.effective_instances(
            context, unit.unit_id, ATTRIBUTE_BONUS_STATE_ID
        ):
            params = item.runtime_params
            if isinstance(params, AttributeBonusParams) and params.attribute == attribute:
                if params.mode == "percent":
                    # percent 逐实例按各自冻结基数结算；未冻结（旧事件/纯引擎
                    # 用例）回落动态基数 base_value。
                    instance_base = (
                        base_value
                        if params.base_value is None
                        else params.base_value
                    )
                    percent_total += params.amount * instance_base
                else:
                    flat += params.amount
        # 通用特殊状态框架：attribute_up（ALL / 单属性）线性叠加（鸭子类型）。
        wanted = str(attribute).lower()
        for instance in context.states.states_of(unit.unit_id):
            effects = getattr(instance.runtime_params, "special_effects", None)
            if not effects:
                continue
            if not self._special_instance_effective(context, instance):
                continue
            for effect in effects:
                if getattr(effect, "kind", None) != "attribute_up":
                    continue
                effect_attribute = getattr(effect, "attribute", None)
                if effect_attribute is None:
                    continue
                if effect_attribute.upper() not in ("ALL", wanted.upper()):
                    continue
                fixed = getattr(effect, "fixed_deltas", None)
                if fixed:
                    # v4.87 龙胆口径：首层快照固定增量，逐属性按名查表。
                    percent_total += float(dict(fixed).get(wanted, 0.0))
                    continue
                percent_total += float(getattr(effect, "rate", 0.0) or 0.0) * float(
                    base_value
                )
        return float(base_value) + percent_total + flat

    def _special_instance_effective(self, context, instance) -> bool:
        checker = getattr(self._policy, "is_effective", None)
        if checker is not None:
            return bool(checker(context, instance))
        return bool(self._policy.evaluate_state(context, instance).effective)

    def activation_chance(self, context: BattleContext, runtime: SkillRuntime) -> float:
        bonus = sum(
            item.runtime_params.amount
            for item in self._policy.effective_instances(context, runtime.owner_id, ACTIVATION_RATE_BONUS_STATE_ID)
            if isinstance(item.runtime_params, ActivationRateBonusParams)
            and item.runtime_params.skill_type is runtime.definition.skill_type
            and (item.runtime_params.skill_slot is None or item.runtime_params.skill_slot is runtime.skill_slot)
        )
        return min(1.0, max(0.0, runtime.definition.activation_chance + bonus))


class IncomingDamageReductionProvider:
    """Compose typed effective target modifiers with the caller's rule provider.

    The canonical damage modifier system owns pooling, floors and pierce.
    """
    provider_key = "incoming_damage_reduction"

    def __init__(self, policy: StateEffectivenessPolicy, base_provider: DamageRuleProvider | None = None) -> None:
        self._policy = policy
        self._base = base_provider if base_provider is not None else StateDamageRuleProvider(())

    def collect(self, context: BattleContext, request: DamageRequest) -> DamageRuleCollection:
        base = self._base.collect(context, request)
        modifiers = list(base.modifier_contributions)
        for item in self._policy.effective_instances(context, request.target_id, INCOMING_DAMAGE_REDUCTION_STATE_ID):
            params = item.runtime_params
            if not isinstance(params, IncomingDamageReductionParams):
                raise TypeError("incoming reduction requires IncomingDamageReductionParams")
            if params.damage_type is not request.damage_type:
                continue
            origin = f"{self.provider_key}:{item.instance_id}"
            modifiers.append(DamageModifierContribution(
                phase=DamageModifierPhase.INCOMING,
                kind=DamageModifierKind.INCOMING_REDUCTION,
                operation=DamageModifierOperation.MULTIPLY_FACTOR,
                operand=1.0 - params.rate,
                source=RuleContributionSource(item.owner_id, item.source_id, item.source_skill_id,
                    item.state_id, item.instance_id, origin),
                order_key=origin, damage_types=frozenset({params.damage_type}),
            ))
        return DamageRuleCollection(base.prevention_contributions, base.hit_contributions,
                                    base.formula_policy_contributions, tuple(modifiers))
