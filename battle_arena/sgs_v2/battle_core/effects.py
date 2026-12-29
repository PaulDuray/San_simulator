from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .damage_system import DamageRequest
from .additive_damage import AdditiveDamageRequest, FinalAdditiveDamageRequest
from .enums import DamageCalculationBasis, DamageSourceType, DamageType
from .numeric_validation import validate_nonnegative_finite
from .operation_identity import SourceType
from .recovery_system import RecoveryRequest, RecoveryModifierPolicy
from .skill_runtime import SkillSlot
from .stage10_state_params import FrozenContinuousDamageBasis
from .stage11_state_runtime import Stage11DamageFamily
from .state_generation import StateApplicationGenerationId
from .state_loss import StateLossCondition
from .state_ordering import StatePriority
from .state_runtime_params import EmptyStateRuntimeParams, StateRuntimeParams

if TYPE_CHECKING:
    from .rule_intent import RuleIntentExecutionDescriptor


def _validate_optional_id(value: str | None, field_name: str) -> None:
    if value is None:
        return
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a str when provided")
    if not value.strip():
        raise ValueError(f"{field_name} cannot be empty or whitespace when provided")


def _validate_state_provenance_pair(
    source_state_id: str | None,
    source_state_instance_id: str | None,
) -> None:
    if (source_state_id is None) != (source_state_instance_id is None):
        raise ValueError(
            "source_state_id and source_state_instance_id must both be set or both be None"
        )


def _validate_execution_descriptor(descriptor: object) -> None:
    if descriptor is None:
        return
    if type(descriptor).__name__ != "RuleIntentExecutionDescriptor":
        raise TypeError(
            f"execution_descriptor must be a RuleIntentExecutionDescriptor or None, got {type(descriptor)}"
        )


@dataclass(frozen=True, slots=True)
class EffectSourceRef:
    """Stage9 canonical pre-operation effect provenance."""

    stage9_source_type: SourceType
    source_unit_id: str | None = None
    source_skill_id: str | None = None
    source_skill_slot: SkillSlot | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.stage9_source_type, SourceType):
            raise TypeError(
                f"stage9_source_type must be a SourceType, got {type(self.stage9_source_type)}"
            )
        _validate_optional_id(self.source_unit_id, "source_unit_id")
        _validate_optional_id(self.source_skill_id, "source_skill_id")
        if self.source_skill_slot is not None and not isinstance(self.source_skill_slot, SkillSlot):
            raise TypeError(
                f"source_skill_slot must be a SkillSlot or None, got {type(self.source_skill_slot)}"
            )
        if self.stage9_source_type == SourceType.ACTIVE_SKILL:
            if self.source_unit_id is None or not self.source_unit_id.strip():
                raise ValueError("source_unit_id is required for ACTIVE_SKILL EffectSourceRef")
            if self.source_skill_id is None or not self.source_skill_id.strip():
                raise ValueError("source_skill_id is required for ACTIVE_SKILL EffectSourceRef")


@dataclass(frozen=True, slots=True)
class DamageEffect:
    source_id: str
    target_id: str
    damage_type: DamageType
    source_type: DamageSourceType
    coefficient: float = 1.0
    source_skill_id: str | None = None
    source_state_id: str | None = None
    source_state_instance_id: str | None = None
    source_ref: EffectSourceRef | None = None
    execution_descriptor: RuleIntentExecutionDescriptor | None = field(
        default=None, compare=False
    )
    calculation_basis: DamageCalculationBasis = DamageCalculationBasis.LIVE_RUNTIME
    frozen_basis: FrozenContinuousDamageBasis | None = None
    source_generation_id: StateApplicationGenerationId | None = None
    stage11_family: Stage11DamageFamily | None = None
    additive_damage: float = 0.0
    final_additive_damage: float = 0.0
    # 数值来源（藤甲点燃 2026-11-19）：数值管线用该单位，事件归属仍为 source_id。
    stat_source_id: str | None = None
    # 无视防御（承天靖世 2026-11-22）：基础伤害公式不取防方属性。
    ignore_defense: bool = False
    # 攻方属性覆盖（2026-11-28 本地口径，attacker_attribute）：基础伤害公式
    # 的攻方属性改用该数值；防方属性仍按伤害类型（兵刃统率/谋略智力）。
    source_offense_override: float | None = None
    # 固定基础伤害（v5.13 本地补丁）：非 None 时跳过属性/兵力/等级公式，
    # 直接以该数值作为基础伤害进乘区——持续伤害施加时记录的基础伤害数值
    #（乘区与增减伤实时、可会心；转移时原样跟随）与 cleave 派生共用本通道
    #（铁索反馈此前已在用）。
    fixed_base_damage: float | None = None
    # v5.40（持续伤害冻结数值通道）：见 DamageRequest 同名字段注记。
    # frozen_tick_damage = 这一笔伤害的冻结数值（施加时算出的单跳数字，
    # 立即结算时由调用方先乘好剩余跳数）；非 None 时跳过公式、普通池、
    # 进阶、保底、系数、士气、克制与随机浮动，只乘持有者当时的最终减伤；
    # 会心不掷，取 frozen_critical_* 的施加时判定结果。带冻结数值的请求
    # 同款跳过攻方存活校验。
    frozen_tick_damage: float | None = None
    frozen_pierce_rate: float | None = None
    frozen_critical_triggered: bool = False
    frozen_critical_state_id: str | None = None

    def __post_init__(self) -> None:
        if not self.source_id:
            raise ValueError("source_id cannot be empty")
        if not self.target_id:
            raise ValueError("target_id cannot be empty")
        if not isinstance(self.damage_type, DamageType):
            raise TypeError("damage_type must be a DamageType")
        if not isinstance(self.source_type, DamageSourceType):
            raise TypeError("source_type must be a DamageSourceType")
        coefficient = validate_nonnegative_finite(self.coefficient, "coefficient")
        object.__setattr__(self, "coefficient", coefficient)
        object.__setattr__(self, "additive_damage", validate_nonnegative_finite(
            self.additive_damage, "additive_damage"))
        object.__setattr__(self, "final_additive_damage", validate_nonnegative_finite(
            self.final_additive_damage, "final_additive_damage"))
        if self.stat_source_id is not None:
            if not isinstance(self.stat_source_id, str) or not self.stat_source_id:
                raise ValueError("stat_source_id must be a non-empty string or None")
        _validate_optional_id(self.source_state_id, "source_state_id")
        _validate_optional_id(
            self.source_state_instance_id,
            "source_state_instance_id",
        )
        _validate_state_provenance_pair(
            self.source_state_id,
            self.source_state_instance_id,
        )
        if not isinstance(self.calculation_basis, DamageCalculationBasis):
            raise TypeError("calculation_basis must be a DamageCalculationBasis")
        if self.calculation_basis is DamageCalculationBasis.FROZEN_APPLICATION:
            # v5.13（本地补丁）：FROZEN_APPLICATION 结算分支退役（同
            # DamageRequest 校验）——持续伤害改走 LIVE + fixed_base_damage。
            raise ValueError(
                "FROZEN_APPLICATION settlement is retired (v5.13): use "
                "LIVE_RUNTIME with fixed_base_damage instead"
            )
        else:
            if self.frozen_basis is not None:
                raise ValueError("frozen_basis must be None for LIVE_RUNTIME")
        if self.source_ref is not None:
            if not isinstance(self.source_ref, EffectSourceRef):
                raise TypeError("source_ref must be an EffectSourceRef or None")
            if self.source_ref.source_unit_id is not None and self.source_ref.source_unit_id != self.source_id:
                raise ValueError(
                    f"source_ref.source_unit_id '{self.source_ref.source_unit_id}' does not match source_id '{self.source_id}'"
                )
            if self.source_skill_id is not None and self.source_ref.source_skill_id is not None:
                if self.source_ref.source_skill_id != self.source_skill_id:
                    raise ValueError(
                        f"source_ref.source_skill_id '{self.source_ref.source_skill_id}' does not match source_skill_id '{self.source_skill_id}'"
                    )
        if self.frozen_tick_damage is not None:
            frozen_tick = validate_nonnegative_finite(
                self.frozen_tick_damage, "frozen_tick_damage"
            )
            object.__setattr__(self, "frozen_tick_damage", frozen_tick)
        if self.frozen_pierce_rate is not None:
            frozen_pierce = validate_probability(
                self.frozen_pierce_rate, "frozen_pierce_rate"
            )
            object.__setattr__(self, "frozen_pierce_rate", frozen_pierce)
        if self.frozen_critical_state_id is not None:
            if not isinstance(self.frozen_critical_state_id, str) or (
                not self.frozen_critical_state_id.strip()
            ):
                raise ValueError(
                    "frozen_critical_state_id must be a non-empty string or None"
                )
        _validate_execution_descriptor(self.execution_descriptor)

    def to_request(self) -> DamageRequest:
        request = AdditiveDamageRequest(
            source_id=self.source_id,
            target_id=self.target_id,
            damage_type=self.damage_type,
            source_type=self.source_type,
            coefficient=self.coefficient,
            additive_damage=self.additive_damage,
            source_skill_id=self.source_skill_id,
            source_state_id=self.source_state_id,
            source_state_instance_id=self.source_state_instance_id,
            calculation_basis=self.calculation_basis,
            frozen_basis=self.frozen_basis,
            source_generation_id=self.source_generation_id,
            stage11_family=self.stage11_family,
            stat_source_id=self.stat_source_id,
            ignore_defense=self.ignore_defense,
            source_offense_override=self.source_offense_override,
            fixed_base_damage=self.fixed_base_damage,
            frozen_tick_damage=self.frozen_tick_damage,
            frozen_pierce_rate=self.frozen_pierce_rate,
            frozen_critical_triggered=self.frozen_critical_triggered,
            frozen_critical_state_id=self.frozen_critical_state_id,
        )
        if self.final_additive_damage:
            from dataclasses import fields
            return FinalAdditiveDamageRequest(
                **{field.name: getattr(request, field.name) for field in fields(AdditiveDamageRequest)},
                final_additive_damage=self.final_additive_damage)
        return request


@dataclass(frozen=True, slots=True)
class ApplyStateEffect:
    state_id: str
    owner_id: str
    source_id: str | None = None
    source_skill_id: str | None = None
    expires_round: int | None = None
    expires_phase: str | None = None
    trigger_round: int | None = None
    runtime_params: StateRuntimeParams = field(
        default_factory=EmptyStateRuntimeParams
    )
    source_ref: EffectSourceRef | None = None
    execution_descriptor: RuleIntentExecutionDescriptor | None = field(
        default=None, compare=False
    )
    priority: str = "NORMAL"
    loss_conditions: tuple[StateLossCondition, ...] = ()
    # 持续伤害系数：actions/缘分路径的 DOT 在 apply() 捕获冻结基数时使用
    # （与 ApplyStateSkillEffectSpec.continuous_damage_coefficient 对应；
    # “预备”路径的系数在 payload_params 内单独携带，不走此字段）。
    continuous_damage_coefficient: float | None = None
    # 状态自身的固有可移除性（None = 按来源战法类型推导）。
    removable: bool | None = None
    # 施加组标签 / 批次（2026-11-26）：同一次施加里属于"同一个状态"的多个
    # 申请共享，拦截/净化/转移按组整体处理。见 StateInstance 同名字段。
    admission_group: str | None = None
    admission_batch: int | None = None
    # v5.35（奸雄装备特技）：「到持有者本人行动结束到期」——与
    # expires_round / expires_phase 互斥；经 StateLifetimeDomain.HOLDER_ACTION_END
    # 落地，由引擎在持有者 UNIT_ACTION_END 结算移除。
    expires_action_end: bool = False

    def __post_init__(self) -> None:
        if not self.state_id:
            raise ValueError("state_id cannot be empty")
        if not self.owner_id:
            raise ValueError("owner_id cannot be empty")
        if self.source_id == "":
            raise ValueError("source_id cannot be empty when provided")
        if self.source_skill_id == "":
            raise ValueError("source_skill_id cannot be empty when provided")
        if self.expires_action_end:
            if self.expires_round is not None or self.expires_phase is not None:
                raise ValueError(
                    "expires_action_end cannot be combined with round/phase expiry"
                )
        if self.admission_group is not None and (
            not isinstance(self.admission_group, str) or not self.admission_group.strip()
        ):
            raise ValueError("admission_group must be a nonblank str or None")
        if self.continuous_damage_coefficient is not None:
            from .numeric_validation import validate_nonnegative_finite

            object.__setattr__(
                self,
                "continuous_damage_coefficient",
                validate_nonnegative_finite(
                    self.continuous_damage_coefficient,
                    "continuous_damage_coefficient",
                ),
            )
        object.__setattr__(self, "priority", StatePriority.parse(self.priority).name)
        try:
            conditions = tuple(self.loss_conditions)
        except TypeError as exc:
            raise TypeError("loss_conditions must be iterable") from exc
        for condition in conditions:
            if not isinstance(condition, StateLossCondition):
                raise TypeError(
                    "loss_conditions must contain StateLossCondition values"
                )
        object.__setattr__(self, "loss_conditions", conditions)
        if self.source_ref is not None:
            if not isinstance(self.source_ref, EffectSourceRef):
                raise TypeError("source_ref must be an EffectSourceRef or None")
            if self.source_id is not None and self.source_ref.source_unit_id is not None:
                if self.source_ref.source_unit_id != self.source_id:
                    raise ValueError(
                        f"source_ref.source_unit_id '{self.source_ref.source_unit_id}' does not match source_id '{self.source_id}'"
                    )
            if self.source_skill_id is not None and self.source_ref.source_skill_id is not None:
                if self.source_ref.source_skill_id != self.source_skill_id:
                    raise ValueError(
                        f"source_ref.source_skill_id '{self.source_ref.source_skill_id}' does not match source_skill_id '{self.source_skill_id}'"
                    )
        _validate_execution_descriptor(self.execution_descriptor)


@dataclass(frozen=True, slots=True)
class RemoveStateEffect:
    """Direct lifecycle removal intent.

    This effect removes the instance without consulting ``StateRemovalPolicy``;
    it is reserved for engine-internal infrastructure paths (role split,
    periodic support, reactions). Gameplay dispel/cleanse/transition/transfer
    must go through ``StateRemovalCoordinator`` instead.
    """

    instance_id: str
    execution_descriptor: RuleIntentExecutionDescriptor | None = field(
        default=None, compare=False
    )

    def __post_init__(self) -> None:
        if not self.instance_id:
            raise ValueError("instance_id cannot be empty")
        _validate_execution_descriptor(self.execution_descriptor)


@dataclass(frozen=True, slots=True)
class RecoverEffect:
    """Stage 7 正式恢复意图合同；Effect 本身保持纯数据、无副作用。"""

    source_id: str | None
    target_id: str
    amount: int
    modifier_policy: RecoveryModifierPolicy = field(default=RecoveryModifierPolicy.NONE, kw_only=True)
    source_skill_id: str | None = None
    source_state_id: str | None = None
    source_state_instance_id: str | None = None
    execution_descriptor: RuleIntentExecutionDescriptor | None = field(
        default=None, compare=False
    )

    def __post_init__(self) -> None:
        _validate_optional_id(self.source_id, "source_id")
        if not isinstance(self.target_id, str):
            raise TypeError("target_id must be a str")
        if not self.target_id.strip():
            raise ValueError("target_id cannot be empty or whitespace")
        _validate_optional_id(self.source_skill_id, "source_skill_id")
        _validate_optional_id(self.source_state_id, "source_state_id")
        _validate_optional_id(
            self.source_state_instance_id,
            "source_state_instance_id",
        )
        _validate_state_provenance_pair(
            self.source_state_id,
            self.source_state_instance_id,
        )
        if isinstance(self.amount, bool) or not isinstance(self.amount, int):
            raise TypeError("amount must be an int")
        if self.amount < 0:
            raise ValueError("amount must be >= 0")
        if not isinstance(self.modifier_policy, RecoveryModifierPolicy):
            raise TypeError("modifier_policy must be RecoveryModifierPolicy")
        _validate_execution_descriptor(self.execution_descriptor)

    def to_request(self) -> RecoveryRequest:
        return RecoveryRequest(
            source_id=self.source_id,
            target_id=self.target_id,
            amount=self.amount,
            modifier_policy=self.modifier_policy,
            source_skill_id=self.source_skill_id,
            source_state_id=self.source_state_id,
            source_state_instance_id=self.source_state_instance_id,
        )


Effect = DamageEffect | ApplyStateEffect | RemoveStateEffect | RecoverEffect
