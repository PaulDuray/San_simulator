from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum

from .damage_formula_policy_system import DamageFormulaPolicyResult
from .damage_modifiers import (
    DamageModifierKind,
    DamageModifierOperation,
    DamageModifierPhase,
)
from .damage_rule_models import RuleContributionSource
from .enums import DamageType, TroopType
from .numeric_validation import validate_nonnegative_finite, validate_probability
from .skill_runtime import SkillSlot
from .skill_runtime_registry import (
    PersistentSourceSkillGate,
    PersistentSourceSkillGateMode,
)
from .state_generation import (
    PersistentLifecycleWindow,
    StateApplicationGenerationId,
)
from .state_runtime_params import StateRuntimeParams
from .treatment_formula import TreatmentModifierSnapshot


def _validate_probability(val: float, name: str = "probability") -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f"{name} must be a float, got {type(val)}")
    if math.isnan(val) or math.isinf(val):
        raise ValueError(f"{name} must be a finite number")
    if not (0.0 <= float(val) <= 1.0):
        raise ValueError(f"{name} must be between 0.0 and 1.0, got {val}")
    return float(val)


class RecoveryModelKind(str, Enum):
    """
    Authoritative recovery calculation model kind (STAGE10.md §17, §29).
    - TREATMENT_AMOUNT: Ordinary FB1 treatment based on Rate × (TroopRecovery + Attr) × (1+进阶×0.02).
    - TRIGGER_DAMAGE_RATIO: Special recovery based on triggering damage loss ratio.
    - SPECIAL_RECOVERY_AMOUNT: Amount pre-resolved by a dedicated special-family owner.
    """

    TREATMENT_AMOUNT = "TREATMENT_AMOUNT"
    TRIGGER_DAMAGE_RATIO = "TRIGGER_DAMAGE_RATIO"
    SPECIAL_RECOVERY_AMOUNT = "SPECIAL_RECOVERY_AMOUNT"


@dataclass(frozen=True, slots=True)
class RecoveryPotencyContext:
    """
    Application-time frozen recovery potency facts (STAGE10.md §13.3, §29).

    Stage13-B3 ordinary-treatment lane snapshots every formula input needed by:
        CEIL((TroopRecovery + Attr) × Rate × (1 + 进阶数量 × 0.02))

    treatment_amount remains an explicit already-resolved compatibility/special-family lane.
    """

    heal_coefficient: float = 0.0
    ratio: float = 0.0
    treatment_amount: int = 0
    source_intellect: int | None = None
    source_command: int | None = None
    source_troops_at_application: int | None = None
    source_attribute_at_application: float | None = None
    treatment_modifier_snapshot: TreatmentModifierSnapshot = field(
        default_factory=TreatmentModifierSnapshot
    )

    def __post_init__(self) -> None:
        heal_coefficient = validate_nonnegative_finite(self.heal_coefficient, "heal_coefficient")
        ratio = validate_nonnegative_finite(self.ratio, "ratio")
        object.__setattr__(self, "heal_coefficient", heal_coefficient)
        object.__setattr__(self, "ratio", ratio)
        if isinstance(self.treatment_amount, bool) or not isinstance(self.treatment_amount, int):
            raise TypeError("treatment_amount must be an int")
        if self.treatment_amount < 0:
            raise ValueError("treatment_amount cannot be negative")
        if self.source_intellect is not None:
            if isinstance(self.source_intellect, bool) or not isinstance(self.source_intellect, int):
                raise TypeError("source_intellect must be an int or None")
            if self.source_intellect < 0:
                raise ValueError("source_intellect cannot be negative")
        if self.source_command is not None:
            if isinstance(self.source_command, bool) or not isinstance(self.source_command, int):
                raise TypeError("source_command must be an int or None")
            if self.source_command < 0:
                raise ValueError("source_command cannot be negative")
        if self.source_troops_at_application is not None:
            if (
                isinstance(self.source_troops_at_application, bool)
                or not isinstance(self.source_troops_at_application, int)
            ):
                raise TypeError("source_troops_at_application must be an int or None")
            if not 1 <= self.source_troops_at_application <= 10000:
                raise ValueError(
                    "source_troops_at_application must be within lookup-table range [1, 10000]"
                )
        if self.source_attribute_at_application is not None:
            attr = validate_nonnegative_finite(
                self.source_attribute_at_application,
                "source_attribute_at_application",
            )
            object.__setattr__(self, "source_attribute_at_application", attr)
        if not isinstance(self.treatment_modifier_snapshot, TreatmentModifierSnapshot):
            raise TypeError(
                "treatment_modifier_snapshot must be a TreatmentModifierSnapshot"
            )

    def frozen_treatment_attribute(self) -> float | None:
        """Return the application-time selected treatment attribute.

        New Stage13 callers should set source_attribute_at_application explicitly.
        source_intellect/source_command remain supported as typed legacy aliases.
        """
        if self.source_attribute_at_application is not None:
            return self.source_attribute_at_application
        if self.source_intellect is not None and self.source_command is not None:
            raise ValueError(
                "treatment formula requires exactly one selected source attribute"
            )
        if self.source_intellect is not None:
            return float(self.source_intellect)
        if self.source_command is not None:
            return float(self.source_command)
        return None


@dataclass(frozen=True, slots=True)
class HistoricalDamageSourceRef:
    """
    Authoritative typed historical source reference (STAGE8_ADDENDUM §6, §8, STAGE10.md §5.1).
    Survives source unit death, preserving provenance for periodic continuous damage ticks.
    """

    source_unit_id: str
    source_skill_id: str | None = None
    source_skill_slot: SkillSlot | None = None
    source_state_id: str | None = None
    physical_state_instance_id: str | None = None
    application_generation_id: StateApplicationGenerationId | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.source_unit_id, str) or not self.source_unit_id.strip():
            raise ValueError("source_unit_id cannot be empty or whitespace")
        if self.source_skill_id is not None and (
            not isinstance(self.source_skill_id, str) or not self.source_skill_id.strip()
        ):
            raise ValueError("source_skill_id cannot be empty or whitespace when provided")
        if self.source_skill_slot is not None and not isinstance(self.source_skill_slot, SkillSlot):
            raise TypeError(
                f"source_skill_slot must be a SkillSlot or None, got {type(self.source_skill_slot)}"
            )
        if self.source_state_id is not None and (
            not isinstance(self.source_state_id, str) or not self.source_state_id.strip()
        ):
            raise ValueError("source_state_id cannot be empty or whitespace when provided")
        if self.physical_state_instance_id is not None and (
            not isinstance(self.physical_state_instance_id, str)
            or not self.physical_state_instance_id.strip()
        ):
            raise ValueError("physical_state_instance_id cannot be empty or whitespace when provided")
        if self.application_generation_id is not None and not isinstance(
            self.application_generation_id, StateApplicationGenerationId
        ):
            raise TypeError(
                f"application_generation_id must be a StateApplicationGenerationId or None, got {type(self.application_generation_id)}"
            )


@dataclass(frozen=True, slots=True)
class FrozenSourceFormulaFacts:
    """
    Immutable source-side formula facts captured at state application/refresh (STAGE8_ADDENDUM §5.1).
    Replayed at tick time without accessing mutable live source UnitRuntime attributes.
    """

    source_troops_at_application: int
    source_combat_attribute_at_application: float
    source_level_at_application: int
    source_morale_at_application: int
    source_troop_type_at_application: TroopType | None = None
    source_advancement_stars_at_application: int = 0
    # v5.38（本地口径）：施加时来源的典藏 / 动态皮肤增量（各 +1，0–2）。
    # 与纯进阶数分开冻结：source_advancement_stars_at_application 保持
    # 0–5 的原口径（既有构造方与用例不变），tick 侧把两者相加得到施加
    # 时刻的有效进阶数（上限 7），用于持续伤害的进阶增伤。
    source_skin_advancement_stars_at_application: int = 0
    source_military_books_active_at_application: bool = False

    def __post_init__(self) -> None:
        if isinstance(self.source_troops_at_application, bool) or not isinstance(
            self.source_troops_at_application, int
        ):
            raise TypeError("source_troops_at_application must be an int")
        if self.source_troops_at_application < 0:
            raise ValueError("source_troops_at_application cannot be negative")
        val = validate_nonnegative_finite(
            self.source_combat_attribute_at_application,
            "source_combat_attribute_at_application",
        )
        object.__setattr__(self, "source_combat_attribute_at_application", float(val))
        if isinstance(self.source_level_at_application, bool) or not isinstance(
            self.source_level_at_application, int
        ):
            raise TypeError("source_level_at_application must be an int")
        if self.source_level_at_application < 1:
            raise ValueError("source_level_at_application must be >= 1")
        if isinstance(self.source_morale_at_application, bool) or not isinstance(
            self.source_morale_at_application, int
        ):
            raise TypeError("source_morale_at_application must be an int")
        if self.source_morale_at_application < 0:
            raise ValueError("source_morale_at_application cannot be negative")
        if self.source_troop_type_at_application is not None and not isinstance(
            self.source_troop_type_at_application, TroopType
        ):
            raise TypeError(
                f"source_troop_type_at_application must be a TroopType or None, got {type(self.source_troop_type_at_application)}"
            )
        if (
            isinstance(self.source_advancement_stars_at_application, bool)
            or not isinstance(self.source_advancement_stars_at_application, int)
        ):
            raise TypeError("source_advancement_stars_at_application must be an int")
        if not 0 <= self.source_advancement_stars_at_application <= 5:
            raise ValueError("source_advancement_stars_at_application must be within [0, 5]")
        if (
            isinstance(self.source_skin_advancement_stars_at_application, bool)
            or not isinstance(self.source_skin_advancement_stars_at_application, int)
        ):
            raise TypeError(
                "source_skin_advancement_stars_at_application must be an int"
            )
        if not 0 <= self.source_skin_advancement_stars_at_application <= 2:
            raise ValueError(
                "source_skin_advancement_stars_at_application must be within [0, 2]"
            )
        if not isinstance(self.source_military_books_active_at_application, bool):
            raise TypeError("source_military_books_active_at_application must be a bool")


@dataclass(frozen=True, slots=True)
class FrozenDamageModifierEntry:
    """
    Single locked modifier entry in an application-resolved modifier plan (STAGE8_ADDENDUM §5.4).
    """

    kind: DamageModifierKind
    operation: DamageModifierOperation
    operand: float
    order_key: str
    phase: DamageModifierPhase
    source: RuleContributionSource | None = None
    admitted: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.kind, DamageModifierKind):
            raise TypeError(f"kind must be a DamageModifierKind, got {type(self.kind)}")
        if not isinstance(self.operation, DamageModifierOperation):
            raise TypeError(f"operation must be a DamageModifierOperation, got {type(self.operation)}")
        operand = validate_nonnegative_finite(self.operand, "operand")
        object.__setattr__(self, "operand", float(operand))
        if not isinstance(self.order_key, str) or not self.order_key.strip():
            raise ValueError("order_key cannot be empty or whitespace")
        if not isinstance(self.phase, DamageModifierPhase):
            raise TypeError(f"phase must be a DamageModifierPhase, got {type(self.phase)}")
        if self.source is not None and not isinstance(self.source, RuleContributionSource):
            raise TypeError(f"source must be a RuleContributionSource or None, got {type(self.source)}")


@dataclass(frozen=True, slots=True)
class FrozenContinuousDamageBasis:
    """
    Composition point for application-time frozen continuous damage facts (STAGE8_ADDENDUM §6, STAGE10.md §29).
    Replayed through DamageSystem on the authorized FROZEN_APPLICATION lane.
    """

    application_generation_id: StateApplicationGenerationId
    source_unit_id: str
    damage_type: DamageType
    coefficient: float = 1.0
    source_skill_id: str | None = None
    source_skill_slot: SkillSlot | None = None
    source_state_id: str | None = None
    physical_state_instance_id: str | None = None
    source_formula_facts: FrozenSourceFormulaFacts | None = None
    formula_policy_result: DamageFormulaPolicyResult | None = None
    locked_modifier_plan: tuple[FrozenDamageModifierEntry, ...] = ()
    locked_crit_context: object | None = None
    fixed_final_damage: int | None = None
    # v5.13（本地补丁）：施加时刻按双方实时属性/兵力跑基础公式得出的
    # 基础伤害数值（不含乘区与战法系数）。tick 时代入 fixed_base_damage
    # 通道代替基础伤害——乘区与增减伤全实时、可会心；被护卫转移时该值
    # 原样跟随（不按护卫者重算）。None 时 tick 退回 LIVE 公式实时计算
    # （producer 缺失 / 预备继承未捕获等边缘兜底）。
    base_damage_at_application: float | None = None
    # v5.40（本地口径）：施加时冻结的**完整单跳数值**——以持续伤害身份
    # 按施加时的双方属性/兵力、双方一般增减伤、施加方最终增伤、施加时
    # 虎嗔层数、进阶、士气、兵种克制走完整乘区到持有者最终减伤之前为止
    # （含施加时的看破穿透率与会心判定结果，见下）。tick 时代入
    # frozen_tick_damage 通道只乘持有者当时的最终减伤序列；None 时退回
    # base_damage_at_application（v5.13 记录值 + 全实时乘区）兜底。
    tick_damage_at_application: float | None = None
    # 施加时施加者对（持有者）最终减伤的看破穿透率（PERIODIC_DAMAGE
    # 家族的 see_through_rate）；tick 时按该值穿透，之后获得的看破不影响
    # 已施加状态。None = 施加时无看破（穿透率按 None/0 处理）。
    pierce_rate_at_application: float | None = None
    # 施加时会心/奇谋判定结果（判定一次；成功则之后每跳都带会心增伤，
    # 数值已烤进 tick_damage_at_application）。
    critical_at_application: bool = False
    critical_state_id_at_application: str | None = None
    historical_source: HistoricalDamageSourceRef | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.application_generation_id, StateApplicationGenerationId):
            raise TypeError(
                f"application_generation_id must be a StateApplicationGenerationId, got {type(self.application_generation_id)}"
            )
        if not isinstance(self.source_unit_id, str) or not self.source_unit_id.strip():
            raise ValueError("source_unit_id cannot be empty or whitespace")
        if not isinstance(self.damage_type, DamageType):
            raise TypeError(f"damage_type must be a DamageType, got {type(self.damage_type)}")
        coef = validate_nonnegative_finite(self.coefficient, "coefficient")
        object.__setattr__(self, "coefficient", coef)
        if self.source_skill_id is not None and (not isinstance(self.source_skill_id, str) or not self.source_skill_id.strip()):
            raise ValueError("source_skill_id cannot be empty or whitespace when provided")
        if self.source_skill_slot is not None and not isinstance(self.source_skill_slot, SkillSlot):
            raise TypeError(f"source_skill_slot must be a SkillSlot or None, got {type(self.source_skill_slot)}")
        if self.source_state_id is not None and (not isinstance(self.source_state_id, str) or not self.source_state_id.strip()):
            raise ValueError("source_state_id cannot be empty or whitespace when provided")
        if self.physical_state_instance_id is not None and (not isinstance(self.physical_state_instance_id, str) or not self.physical_state_instance_id.strip()):
            raise ValueError("physical_state_instance_id cannot be empty or whitespace when provided")
        if self.source_formula_facts is not None and not isinstance(
            self.source_formula_facts, FrozenSourceFormulaFacts
        ):
            raise TypeError(
                f"source_formula_facts must be a FrozenSourceFormulaFacts or None, got {type(self.source_formula_facts)}"
            )
        if self.formula_policy_result is not None and not isinstance(
            self.formula_policy_result, DamageFormulaPolicyResult
        ):
            raise TypeError(
                f"formula_policy_result must be a DamageFormulaPolicyResult or None, got {type(self.formula_policy_result)}"
            )
        try:
            plan = tuple(self.locked_modifier_plan)
        except TypeError as exc:
            raise TypeError("locked_modifier_plan must be an iterable") from exc
        for entry in plan:
            if not isinstance(entry, FrozenDamageModifierEntry):
                raise TypeError(
                    f"locked_modifier_plan must contain FrozenDamageModifierEntry, got {type(entry)}"
                )
        object.__setattr__(self, "locked_modifier_plan", plan)
        if self.fixed_final_damage is not None:
            if isinstance(self.fixed_final_damage, bool) or not isinstance(
                self.fixed_final_damage, int
            ):
                raise TypeError("fixed_final_damage must be an int or None")
            if self.fixed_final_damage < 0:
                raise ValueError("fixed_final_damage cannot be negative")
        # v5.40：施加时冻结数值字段校验（与 DamageRequest.frozen_tick_damage
        # 同口径：非负有限数；穿透率 [0,1]；会心状态 id 非空字符串或 None）。
        if self.tick_damage_at_application is not None:
            tick = validate_nonnegative_finite(
                self.tick_damage_at_application, "tick_damage_at_application"
            )
            object.__setattr__(self, "tick_damage_at_application", tick)
        if self.pierce_rate_at_application is not None:
            rate = validate_probability(
                self.pierce_rate_at_application, "pierce_rate_at_application"
            )
            object.__setattr__(self, "pierce_rate_at_application", rate)
        if self.critical_state_id_at_application is not None:
            if not isinstance(self.critical_state_id_at_application, str) or (
                not self.critical_state_id_at_application.strip()
            ):
                raise ValueError(
                    "critical_state_id_at_application must be a non-empty "
                    "string or None"
                )
        if self.historical_source is not None and not isinstance(
            self.historical_source, HistoricalDamageSourceRef
        ):
            raise TypeError(
                f"historical_source must be a HistoricalDamageSourceRef or None, got {type(self.historical_source)}"
            )
        if self.historical_source is None:
            object.__setattr__(
                self,
                "historical_source",
                HistoricalDamageSourceRef(
                    source_unit_id=self.source_unit_id,
                    source_skill_id=self.source_skill_id,
                    source_skill_slot=self.source_skill_slot,
                    source_state_id=self.source_state_id,
                    physical_state_instance_id=self.physical_state_instance_id,
                    application_generation_id=self.application_generation_id,
                ),
            )


@dataclass(frozen=True, slots=True)
class ContinuousDamageStateParams(StateRuntimeParams):
    """
    Authoritative runtime parameters for continuous damage states (STAGE10.md §29).
    Covers BURN (690072), FLOOD (690073), POISON (690074), ROUT (690075),
    SANDSTORM (690076), REBELLION (690077).
    """

    application_generation_id: StateApplicationGenerationId | None = None
    lifecycle_window: PersistentLifecycleWindow | None = None
    frozen_damage_basis: FrozenContinuousDamageBasis | None = None
    source_skill_gate: PersistentSourceSkillGate = field(
        default_factory=PersistentSourceSkillGate.always_active
    )

    def __post_init__(self) -> None:
        if self.application_generation_id is not None and not isinstance(
            self.application_generation_id, StateApplicationGenerationId
        ):
            raise TypeError(
                f"application_generation_id must be a StateApplicationGenerationId or None, got {type(self.application_generation_id)}"
            )
        if self.lifecycle_window is not None and not isinstance(
            self.lifecycle_window, PersistentLifecycleWindow
        ):
            raise TypeError(
                f"lifecycle_window must be a PersistentLifecycleWindow or None, got {type(self.lifecycle_window)}"
            )
        if self.frozen_damage_basis is not None and not isinstance(
            self.frozen_damage_basis, FrozenContinuousDamageBasis
        ):
            raise TypeError(
                f"frozen_damage_basis must be a FrozenContinuousDamageBasis or None, got {type(self.frozen_damage_basis)}"
            )
        if not isinstance(self.source_skill_gate, PersistentSourceSkillGate):
            raise TypeError(
                f"source_skill_gate must be a PersistentSourceSkillGate, got {type(self.source_skill_gate)}"
            )


@dataclass(frozen=True, slots=True)
class PreparedStateParams(StateRuntimeParams):
    """“X（预备）”状态的运行参数（战前施加、指定回合行动开始时转换）。

    通用规则（STAGE：预备状态转换）：战前准备阶段施加的 ``X（预备）``
    在 ``convert_round`` 回合的持有者行动开始时转换为正式状态
    ``target_state_id``（如 flood），并继承施加时冻结的伤害等参数；
    若该时刻预备状态已被移除，则不获得正式状态。

    ``payload_params`` 携带正式状态的运行参数（如 ContinuousDamageStateParams，
    其中 lifecycle_window 只承载持续回合数，转换时由引擎按行动顺序重算）。
    ``payload_coefficient`` 保存持续伤害系数，供转换前捕获冻结基数使用。
    """

    target_state_id: str = ""
    convert_round: int = 1
    payload_params: StateRuntimeParams | None = None
    payload_coefficient: float | None = None
    payload_duration_rounds: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.target_state_id, str) or not self.target_state_id.strip():
            raise ValueError("target_state_id cannot be empty or whitespace")
        object.__setattr__(self, "target_state_id", self.target_state_id.strip())
        if isinstance(self.convert_round, bool) or not isinstance(self.convert_round, int):
            raise TypeError("convert_round must be an int")
        if self.convert_round < 1:
            raise ValueError("convert_round must be >= 1")
        if self.payload_params is not None and not isinstance(
            self.payload_params, StateRuntimeParams
        ):
            raise TypeError(
                "payload_params must be a StateRuntimeParams, got "
                f"{type(self.payload_params).__name__}"
            )
        if self.payload_coefficient is not None:
            coef = validate_nonnegative_finite(
                self.payload_coefficient, "payload_coefficient"
            )
            object.__setattr__(self, "payload_coefficient", coef)
        if self.payload_duration_rounds is not None:
            if isinstance(self.payload_duration_rounds, bool) or not isinstance(
                self.payload_duration_rounds, int
            ):
                raise TypeError("payload_duration_rounds must be an int or None")
            if self.payload_duration_rounds < 1:
                raise ValueError("payload_duration_rounds must be >= 1")


@dataclass(frozen=True, slots=True)
class FirstAidStateParams(StateRuntimeParams):
    """
    Authoritative runtime parameters for FIRST_AID state (690078, STAGE10.md §29).

    Evaluated as an after-damage reaction recovery opportunity. The default
    TREATMENT_AMOUNT lane snapshots ``(heal_coefficient, source troops, impact attribute,
    advancement multiplier)`` at application time; TRIGGER_DAMAGE_RATIO keeps
    the explicit ``ratio`` lane for skills such as 草船借箭.
    """

    probability: float = 1.0
    recovery_model_kind: RecoveryModelKind = RecoveryModelKind.TREATMENT_AMOUNT
    treatment_attribute: str | None = None
    application_generation_id: StateApplicationGenerationId | None = None
    lifecycle_window: PersistentLifecycleWindow | None = None
    recovery_potency_context: RecoveryPotencyContext | None = None
    source_skill_gate: PersistentSourceSkillGate = field(
        default_factory=PersistentSourceSkillGate.query_skill_runtime
    )

    def __post_init__(self) -> None:
        prob = _validate_probability(self.probability, "probability")
        object.__setattr__(self, "probability", prob)
        if not isinstance(self.recovery_model_kind, RecoveryModelKind):
            raise TypeError(
                f"recovery_model_kind must be a RecoveryModelKind, got {type(self.recovery_model_kind)}"
            )
        if self.treatment_attribute is not None:
            if (
                not isinstance(self.treatment_attribute, str)
                or not self.treatment_attribute.strip()
            ):
                raise ValueError(
                    "treatment_attribute cannot be empty or whitespace"
                )
            object.__setattr__(
                self,
                "treatment_attribute",
                self.treatment_attribute.strip().upper(),
            )
        if self.application_generation_id is not None and not isinstance(
            self.application_generation_id, StateApplicationGenerationId
        ):
            raise TypeError(
                f"application_generation_id must be a StateApplicationGenerationId or None, got {type(self.application_generation_id)}"
            )
        if self.lifecycle_window is not None and not isinstance(
            self.lifecycle_window, PersistentLifecycleWindow
        ):
            raise TypeError(
                f"lifecycle_window must be a PersistentLifecycleWindow or None, got {type(self.lifecycle_window)}"
            )
        if self.recovery_potency_context is not None and not isinstance(
            self.recovery_potency_context, RecoveryPotencyContext
        ):
            raise TypeError(
                f"recovery_potency_context must be a RecoveryPotencyContext or None, got {type(self.recovery_potency_context)}"
            )
        if not isinstance(self.source_skill_gate, PersistentSourceSkillGate):
            raise TypeError(
                f"source_skill_gate must be a PersistentSourceSkillGate, got {type(self.source_skill_gate)}"
            )


@dataclass(frozen=True, slots=True)
class RecuperationStateParams(StateRuntimeParams):
    """
    Authoritative runtime parameters for RECUPERATION state (690079, STAGE10.md §29).

    Evaluated as a turn-based action-start recovery opportunity. It uses the
    same application-time ordinary treatment snapshot as FIRST_AID.
    """

    probability: float = 1.0
    recovery_model_kind: RecoveryModelKind = RecoveryModelKind.TREATMENT_AMOUNT
    treatment_attribute: str | None = None
    application_generation_id: StateApplicationGenerationId | None = None
    lifecycle_window: PersistentLifecycleWindow | None = None
    recovery_potency_context: RecoveryPotencyContext | None = None
    source_skill_gate: PersistentSourceSkillGate = field(
        default_factory=PersistentSourceSkillGate.query_skill_runtime
    )

    def __post_init__(self) -> None:
        prob = _validate_probability(self.probability, "probability")
        object.__setattr__(self, "probability", prob)
        if not isinstance(self.recovery_model_kind, RecoveryModelKind):
            raise TypeError(
                f"recovery_model_kind must be a RecoveryModelKind, got {type(self.recovery_model_kind)}"
            )
        if self.treatment_attribute is not None:
            if (
                not isinstance(self.treatment_attribute, str)
                or not self.treatment_attribute.strip()
            ):
                raise ValueError(
                    "treatment_attribute cannot be empty or whitespace"
                )
            object.__setattr__(
                self,
                "treatment_attribute",
                self.treatment_attribute.strip().upper(),
            )
        if self.application_generation_id is not None and not isinstance(
            self.application_generation_id, StateApplicationGenerationId
        ):
            raise TypeError(
                f"application_generation_id must be a StateApplicationGenerationId or None, got {type(self.application_generation_id)}"
            )
        if self.lifecycle_window is not None and not isinstance(
            self.lifecycle_window, PersistentLifecycleWindow
        ):
            raise TypeError(
                f"lifecycle_window must be a PersistentLifecycleWindow or None, got {type(self.lifecycle_window)}"
            )
        if self.recovery_potency_context is not None and not isinstance(
            self.recovery_potency_context, RecoveryPotencyContext
        ):
            raise TypeError(
                f"recovery_potency_context must be a RecoveryPotencyContext or None, got {type(self.recovery_potency_context)}"
            )
        if not isinstance(self.source_skill_gate, PersistentSourceSkillGate):
            raise TypeError(
                f"source_skill_gate must be a PersistentSourceSkillGate, got {type(self.source_skill_gate)}"
            )
