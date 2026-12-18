from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from math import ceil, log2

from .attribute_system import AttributeSystem
from .context import BattleContext
from .events import EventType
from .damage_formula_context import DamageDefensePolicy, DamageFormulaContext
from .damage_formula_policy_system import DamageFormulaPolicyResult, DamageFormulaPolicySystem
from .damage_modifier_system import DamageModifierSystem
from .damage_modifiers import (
    DamageModifierContribution,
    DamageModifierKind,
    DamageModifierOperation,
    DamageModifierPhase,
    DamageModifierResult,
)
from .damage_pipeline_trace import (
    DamagePipelineTrace,
    FrozenApplicationTrace,
    StageEvaluationStatus,
)
from .damage_prevention_system import (
    DamageAllowedResult,
    DamagePreventedResult,
    DamagePreventionSystem,
)
from .damage_probability import resolve_probability
from .damage_rule_provider import (
    DamageRuleCollection,
    DamageRuleProvider,
    StateDamageRuleProvider,
)
from .damage_rule_models import RuleContributionSource
from .damage_state_rule_bindings import DEFAULT_STAGE8_STATE_RULE_BINDINGS
from .enums import (
    CalculationBasis,
    DamageCalculationBasis,
    DamageSourceType,
    DamageType,
    TroopType,
)
from .hit_resolution_system import (
    HitAllowedResult,
    HitPreventedResult,
    HitPreventionReason,
    HitResolutionSystem,
)
from .numeric_validation import validate_nonnegative_finite
from .stage10_state_params import (
    FrozenContinuousDamageBasis,
    FrozenSourceFormulaFacts,
)
from .stage11_state_runtime import (
    CriticalOutcome,
    Stage11DamageFamily,
)
from .state_generation import StateApplicationGenerationId
from .strategy_damage_formula import StrategyBaseDamageFormula
from .unit import UnitRuntime
from .weapon_damage_formula import WeaponBaseDamageFormula

# 承天靖世③：持有 cheng_tian_guard 的我军受到谋略伤害时，本次伤害改以
# 防守方统率参与属性对抗（判定概率 v4.60 起读状态参数 ChengTianGuardStateParams.chance，
# 由施加时的 effect_chance 冻结；缺省 0.35 与旧常量一致）。
CHENG_TIAN_GUARD_STATE_ID = "cheng_tian_guard"


def _validate_optional_state_id(value: str | None, field_name: str) -> None:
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


class InvalidDamageParticipantError(ValueError):
    """DamageRequest source/target is missing or already dead before rule discovery."""


@dataclass(frozen=True, slots=True)
class DamageRequest:
    """一次伤害结算请求。

    DamageType 决定使用基础兵刃伤害或基础谋略伤害；
    coefficient 只负责对基础伤害进行倍率缩放。
    """

    source_id: str
    target_id: str
    damage_type: DamageType
    source_type: DamageSourceType
    coefficient: float = 1.0
    source_skill_id: str | None = None
    source_state_id: str | None = None
    source_state_instance_id: str | None = None
    calculation_basis: DamageCalculationBasis = DamageCalculationBasis.LIVE_RUNTIME
    frozen_basis: FrozenContinuousDamageBasis | None = None
    source_generation_id: StateApplicationGenerationId | None = None
    stage11_family: Stage11DamageFamily | None = None
    # 固定基础伤害（本地口径 2026-11-14，铁索连环反馈）：跳过属性/兵力/等级
    # 公式，直接作为基础伤害进入后续乘区（普通增减伤/保底/士气/克制/浮动/
    # 最终乘区）。仅框架内部使用（chain_system）。
    fixed_base_damage: float | None = None
    # 数值来源（本地口径 2026-11-19，藤甲点燃）：属性/兵力/公式/克制/士气等
    # 数值管线改用该单位的实时状态计算；DamageResult.source_id 仍为
    # source_id（事件归属/善后归属不变）。仅框架内部使用。
    stat_source_id: str | None = None
    # 无视防御（本地口径 2026-11-22，承天靖世）：公式防御策略锁定为
    # IGNORE_RELEVANT_TARGET_DEFENSE（防方属性不参与基础伤害）。
    ignore_defense: bool = False
    # 攻方属性覆盖（2026-11-28 本地口径，attacker_attribute）：基础伤害
    # 公式的攻方属性改用该数值；防方仍按伤害类型取值。仅 LIVE_RUNTIME。
    source_offense_override: float | None = None
    # 无来源伤害（v4.79 本地口径，铁索连环传递伤害）：施加者阵亡后反馈
    # 照常。数值管线跳过全部来源侧步骤（会心/必中/看破/破阵/进阶增伤/
    # 保底/兵种克制/士气/虚弱/造成伤害增减/倒戈攻心），不可规避；抵御、
    # 目标侧增减伤与最终减伤照常。source_id 仅作占位（保持非空），事件
    # 归属 actor_id 为空、统计按 credit_owner 记账。仅框架内部使用。
    sourceless: bool = False
    credit_owner: str | None = None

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
        if self.fixed_base_damage is not None:
            fixed_base = validate_nonnegative_finite(
                self.fixed_base_damage, "fixed_base_damage"
            )
            object.__setattr__(self, "fixed_base_damage", fixed_base)
        if self.stat_source_id is not None:
            if not isinstance(self.stat_source_id, str) or not self.stat_source_id:
                raise ValueError("stat_source_id must be a non-empty string or None")
        _validate_optional_state_id(self.source_state_id, "source_state_id")
        _validate_optional_state_id(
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
            if self.source_type is not DamageSourceType.CONTINUOUS:
                raise ValueError("FROZEN_APPLICATION is only authorized for CONTINUOUS damage")
            if self.frozen_basis is None:
                raise ValueError("frozen_basis is required for FROZEN_APPLICATION")
            if not isinstance(self.frozen_basis, FrozenContinuousDamageBasis):
                raise TypeError("frozen_basis must be a FrozenContinuousDamageBasis")
            if self.source_generation_id is None:
                raise ValueError("source_generation_id is required for FROZEN_APPLICATION")
            if not isinstance(self.source_generation_id, StateApplicationGenerationId):
                raise TypeError("source_generation_id must be a StateApplicationGenerationId")
        else:
            if self.frozen_basis is not None:
                raise ValueError("frozen_basis must be None for LIVE_RUNTIME")
        if self.stage11_family is not None and not isinstance(
            self.stage11_family, Stage11DamageFamily
        ):
            raise TypeError("stage11_family must be a Stage11DamageFamily or None")


@dataclass(frozen=True, slots=True)
class DamageResult:
    source_id: str
    target_id: str
    damage_type: DamageType
    source_type: DamageSourceType
    coefficient: float
    base_damage: float
    scaled_damage: float
    final_damage: int
    source_skill_id: str | None = None
    prevented: bool = False
    prevented_by_state_id: str | None = None
    source_state_id: str | None = None
    source_state_instance_id: str | None = None
    calculation_basis: DamageCalculationBasis = DamageCalculationBasis.LIVE_RUNTIME
    source_generation_id: StateApplicationGenerationId | None = None
    critical_triggered: bool = False
    critical_state_id: str | None = None
    zeroed_by_state_id: str | None = None
    alert_consumed_instance_id: str | None = None
    pipeline_trace: DamagePipelineTrace | None = None
    # 本地扩展（2026-11-24）：伤害分担已在最终减伤阶段按条目位置拆出——
    # （分担者 unit_id, 分担量）。分区规划据此给分担者结算非伤害扣兵，
    # 不再按最终伤害二次拆分。
    shared_damage: tuple[str, int] | None = None
    # 无来源伤害（v4.79）：见 DamageRequest.sourceless。事件归属 actor_id
    # 为空，credit_owner 供框架统计记账（铁索连环传递伤害归施加者名下）。
    sourceless: bool = False
    credit_owner: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.damage_type, DamageType):
            raise TypeError("damage_type must be a DamageType")
        if not isinstance(self.source_type, DamageSourceType):
            raise TypeError("source_type must be a DamageSourceType")
        if self.credit_owner is not None and (
            not isinstance(self.credit_owner, str) or not self.credit_owner.strip()
        ):
            raise ValueError("credit_owner must be a non-empty string or None")
        _validate_optional_state_id(self.source_state_id, "source_state_id")
        _validate_optional_state_id(
            self.source_state_instance_id,
            "source_state_instance_id",
        )
        _validate_state_provenance_pair(
            self.source_state_id,
            self.source_state_instance_id,
        )
        if not isinstance(self.calculation_basis, DamageCalculationBasis):
            raise TypeError("calculation_basis must be a DamageCalculationBasis")
        if self.source_generation_id is not None and not isinstance(
            self.source_generation_id, StateApplicationGenerationId
        ):
            raise TypeError("source_generation_id must be a StateApplicationGenerationId or None")

    @property
    def requested_damage(self) -> int:
        """兼容旧调用方；正式字段为 final_damage。"""
        return self.final_damage


# 目标侧最终减伤条目（本地口径 2026-11-24）：冻结快照（DOT 施加时）不计入这些
# 条目；DOT 触发结算时按这组类型取实时条目。
_TARGET_SIDE_FINAL_KINDS = frozenset(
    {
        DamageModifierKind.FINAL_INCOMING_INCREASE,
        DamageModifierKind.FINAL_INCOMING_REDUCTION,
        DamageModifierKind.FINAL_INCOMING_DEFERRAL,
        DamageModifierKind.FINAL_INCOMING_SHARE,
    }
)


def _application_sequence(instance) -> int:
    """状态施加顺序（与引擎 ``state_ordering`` 的回退口径一致）。"""
    if instance.application_sequence:
        return int(instance.application_sequence)
    value = instance.instance_id
    if value.startswith("state-"):
        value = value[6:]
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


class DamageSystem:
    """统一计算理论伤害；不直接改变目标兵力。"""

    def __init__(
        self,
        attribute_system: AttributeSystem,
        *,
        weapon_troop_function_table: Mapping[int, int] | None = None,
        weapon_random_percent_range: tuple[int, int] = (86, 96),
        weapon_low_damage_floor_range: tuple[int, int] = (5, 15),
        strategy_troop_function_table: Mapping[int, int] | None = None,
        strategy_random_percent_range: tuple[int, int] = (86, 96),
        strategy_low_damage_floor_range: tuple[int, int] = (5, 15),
        rule_provider: DamageRuleProvider | None = None,
        prevention_system: DamagePreventionSystem | None = None,
        hit_resolution_system: HitResolutionSystem | None = None,
        formula_policy_system: DamageFormulaPolicySystem | None = None,
        modifier_system: DamageModifierSystem | None = None,
        stage11_state_runtime=None,
    ) -> None:
        self._attributes = attribute_system
        self._weapon_formula = WeaponBaseDamageFormula(
            attribute_system,
            troop_function_table=weapon_troop_function_table,
            random_percent_range=weapon_random_percent_range,
            low_damage_floor_range=weapon_low_damage_floor_range,
        )
        self._strategy_formula = StrategyBaseDamageFormula(
            attribute_system,
            troop_function_table=strategy_troop_function_table,
            random_percent_range=strategy_random_percent_range,
            low_damage_floor_range=strategy_low_damage_floor_range,
        )
        self._rule_provider = (
            StateDamageRuleProvider(DEFAULT_STAGE8_STATE_RULE_BINDINGS)
            if rule_provider is None
            else rule_provider
        )
        self._prevention = (
            DamagePreventionSystem() if prevention_system is None else prevention_system
        )
        self._hit = (
            HitResolutionSystem()
            if hit_resolution_system is None
            else hit_resolution_system
        )
        self._formula_policy = (
            DamageFormulaPolicySystem()
            if formula_policy_system is None
            else formula_policy_system
        )
        self._modifiers = (
            DamageModifierSystem() if modifier_system is None else modifier_system
        )
        self._stage11 = stage11_state_runtime
        # Stage9 状态运行时（伤害分担读取用；由 BattleSystems 事后绑定，
        # 本地口径 2026-11-24）。
        self._stage9 = None
        # 伤害率加成解析器（v4.79 本地口径，虎嗔 damage_rate_taken_up）：
        # 框架注入 ``(context, request) -> float``，返回目标侧"受到伤害时
        # 伤害率提高"的加成总量；与伤害率加减后统一缩放（再照常乘会心 /
        # 增减伤）。None = 无加成（引擎单测兜底）。
        self._damage_rate_bonus_resolver = None
        # v5.09（护卫）：伤害目标重定向器（builder 注入；None = 不转移）。
        self._target_redirector = None

    def bind_stage9_state_runtime(self, state_runtime) -> None:
        """绑定 Stage9 状态运行时，供最终减伤阶段读取目标的伤害分担状态。"""
        self._stage9 = state_runtime

    def set_damage_rate_bonus_resolver(self, resolver) -> None:
        """注入伤害率加成解析器（builder 装配时调用；None 取消）。"""
        self._damage_rate_bonus_resolver = resolver

    def set_damage_target_redirector(self, redirector) -> None:
        """注入伤害目标重定向器（v5.09 护卫；builder 装配时调用，None 取消）。

        ``redirector(context, request) -> str | None``：返回非空且异于当前
        目标的 unit id 时，calculate 在原目标规避失效后把目标替换为该 id
        并整体重走结算（新伤害事件，单跳）。
        """
        self._target_redirector = redirector

    def _resolve_damage_rate_bonus(
        self, context: BattleContext, request: DamageRequest
    ) -> float:
        if self._damage_rate_bonus_resolver is None:
            return 0.0
        return float(self._damage_rate_bonus_resolver(context, request))

    def weapon_troop_function(self, troops: int) -> int:
        """暴露兵刃 F(N) 便于查表回归测试。"""
        return self._weapon_formula.troop_function(troops)

    def strategy_troop_function(self, troops: int) -> int:
        """暴露谋略 F(N) 便于查表回归测试。"""
        return self._strategy_formula.troop_function(troops)

    def calculate(
        self,
        context: BattleContext,
        request: DamageRequest,
        *,
        snapshot_only: bool = False,
        _escort_consumed: bool = False,
    ) -> DamageResult:
        attribution_source_id = request.source_id
        if (
            request.stat_source_id is not None
            and request.stat_source_id != request.source_id
        ):
            # 数值来源改写（藤甲点燃 2026-11-19）：规则收集、公式、士气、
            # 克制、看破/穿透/突击等数值管线按 stat_source_id 的实时状态计算；
            # 事件与善后归属仍走 attribution_source_id（见各 DamageResult 构造）。
            request = replace(request, source_id=request.stat_source_id)
        source, target = self._validate_participants(context, request)
        rules = self._rule_provider.collect(context, request)
        if not isinstance(rules, DamageRuleCollection):
            raise TypeError("DamageRuleProvider.collect() must return DamageRuleCollection")

        prevention_result = (
            DamageAllowedResult(())
            if snapshot_only
            else self._prevention.resolve(rules)
        )
        if isinstance(prevention_result, DamagePreventedResult):
            trace = self._early_trace(
                request,
                prevention_result=prevention_result,
                hit_result=None,
            )
            return self._prevented_result(
                request,
                trace,
                prevention_result.decisive_source.source_state_id,
                attribution_source_id=attribution_source_id,
            )
        if not isinstance(prevention_result, DamageAllowedResult):
            raise TypeError("DamagePreventionSystem returned an invalid result")

        critical = (
            CriticalOutcome(False, 0.0, 0.0, None)
            if (
                request.sourceless
                or (
                    request.calculation_basis is DamageCalculationBasis.FROZEN_APPLICATION
                    and request.frozen_basis is not None
                    and request.frozen_basis.fixed_final_damage is not None
                )
            )
            else self._resolve_stage11_critical(context, request)
        )

        hit_result = (
            HitAllowedResult(())
            if (snapshot_only or request.sourceless)
            else self._hit.resolve(context, request, rules)
        )
        if isinstance(hit_result, HitPreventedResult):
            trace = self._early_trace(
                request,
                prevention_result=prevention_result,
                hit_result=hit_result,
            )
            prevented_by_state_id = (
                None
                if hit_result.decisive_source is None
                else hit_result.decisive_source.source_state_id
            )
            return self._prevented_result(
                request,
                trace,
                prevented_by_state_id,
                critical=critical,
                attribution_source_id=attribution_source_id,
            )

        if self._stage11 is not None and not snapshot_only:
            # v5.09（护卫，本地补丁）：防御顺序 = 规避 → 护卫转移 → 抵御。
            # 先按原目标掷规避（phase="evasion"）；规避失效且护卫有效则把
            # 目标替换为护卫来源并**整体重走 calculate**（视作一次新的伤害
            # 事件：规则收集/预防/会心/命中/规避/抵御全按新目标），单跳由
            # _escort_consumed 保证；护卫无效（或无重定向器）则以
            # phase="no_evasion" 对原目标继续抵御——两段合计与原单次 full
            # 调用的 RNG 消费逐位一致（规避只掷一次、抵御无掷点）。
            # 快照（snapshot_only）不转移（预估口径）。
            if _escort_consumed:
                stage11_hit = self._stage11.resolve_hit(
                    context,
                    source_id=request.source_id,
                    target_id=request.target_id,
                    sourceless=request.sourceless,
                    phase="full",
                )
            else:
                stage11_hit = self._stage11.resolve_hit(
                    context,
                    source_id=request.source_id,
                    target_id=request.target_id,
                    # 无来源伤害：不读必中、不掷规避，抵御照常（stage11 内部分支）。
                    sourceless=request.sourceless,
                    phase="evasion",
                )
                if not stage11_hit.prevented and (
                    self._target_redirector is not None
                ):
                    escort_target_id = self._target_redirector(
                        context, request
                    )
                    if (
                        escort_target_id
                        and escort_target_id != request.target_id
                    ):
                        return self.calculate(
                            context,
                            replace(request, target_id=escort_target_id),
                            snapshot_only=False,
                            _escort_consumed=True,
                        )
                if not stage11_hit.prevented:
                    stage11_hit = self._stage11.resolve_hit(
                        context,
                        source_id=request.source_id,
                        target_id=request.target_id,
                        sourceless=request.sourceless,
                        phase="no_evasion",
                    )
            if stage11_hit.prevented:
                reason = (
                    HitPreventionReason.EVASION_LIKE
                    if stage11_hit.prevented_by_state_id == "evasion"
                    else HitPreventionReason.IMMUNITY_LIKE
                )
                stage11_hit_result = HitPreventedResult(
                    reason=reason,
                    contributors=(),
                    decisive_source=None,
                )
                trace = self._early_trace(
                    request,
                    prevention_result=prevention_result,
                    hit_result=stage11_hit_result,
                )
                return self._prevented_result(
                    request,
                    trace,
                    stage11_hit.prevented_by_state_id,
                    critical=critical,
                    attribution_source_id=attribution_source_id,
                )

        if request.calculation_basis is DamageCalculationBasis.FROZEN_APPLICATION:
            return self._calculate_frozen_application(
                context,
                request,
                source,
                target,
                rules,
                prevention_result=prevention_result,
                hit_result=hit_result,
                critical=critical,
                attribution_source_id=attribution_source_id,
            )

        # v5.11（持节镇西，本地补丁）：伤害前事件——命中判定（抵御/规避/
        # 护卫转移）全部通过之后、算术公式读属性之前派发。触发器在此施加
        # 的属性 buff 经 push 重算同步进明文存储，本次伤害公式随即读到
        # 新值（"每次造成/受到伤害前属性提高"口径）。dot 冻结基座走上方
        # FROZEN_APPLICATION 分支（其防方属性每跳实时读，攻方冻结口径下
        # 攻侧 buff 不改当次数值但照常叠层）——冻结基座内部自行派发。
        # snapshot_only 纯预演不派发（无副作用）。
        if not snapshot_only:
            context.event_bus.publish(
                event_type=EventType.BEFORE_DAMAGE,
                phase=context.current_phase,
                round_no=context.current_round,
                actor_id=request.source_id,
                target_id=request.target_id,
                payload={
                    "source_id": request.source_id,
                    "target_id": request.target_id,
                    "damage_type": (
                        request.damage_type.value
                        if hasattr(request.damage_type, "value")
                        else str(request.damage_type)
                    ),
                    "source_type": (
                        request.source_type.value
                        if hasattr(request.source_type, "value")
                        else str(request.source_type or "")
                    ),
                    "source_skill_id": request.source_skill_id,
                    "source_state_id": request.source_state_id,
                    "is_periodic": False,
                },
            )

        formula_policy_result = self._formula_policy.resolve(request, rules)
        if getattr(request, "ignore_defense", False):
            # 本地口径（承天靖世）：无视防御，公式不取防方属性。
            formula_policy_result = DamageFormulaPolicyResult(
                DamageFormulaContext(
                    defense_policy=DamageDefensePolicy.IGNORE_RELEVANT_TARGET_DEFENSE
                ),
                formula_policy_result.contributors,
            )
        if (
            self._stage11 is not None
            and not request.sourceless
            and self._stage11.break_formation_active(
                context, request.source_id
            )
        ):
            formula_policy_result = DamageFormulaPolicyResult(
                DamageFormulaContext(
                    defense_policy=DamageDefensePolicy.IGNORE_RELEVANT_TARGET_DEFENSE
                ),
                formula_policy_result.contributors,
            )
        formula_context = formula_policy_result.formula_context
        if (
            self._stage11 is not None
            and not request.sourceless
            and formula_context.defense_policy
            is DamageDefensePolicy.NORMAL
        ):
            # 无来源伤害不读施加者的看破 / 破阵（来源侧数值）。
            ignore_rate = self._stage11.defense_pierce_rate(
                context, request.source_id
            )
            if ignore_rate > 0.0:
                formula_context = DamageFormulaContext(
                    defense_policy=DamageDefensePolicy.NORMAL,
                    defense_ignore_rate=ignore_rate,
                )
        formula = self._formula_for(request.damage_type)

        if request.fixed_base_damage is not None:
            # 固定基础伤害（铁索连环反馈）：跳过属性/兵力/等级公式。
            base_raw = float(request.fixed_base_damage)
        elif request.damage_type is DamageType.WEAPON:
            base_raw = self._calculate_weapon_base_damage(
                context, source, target, formula_context=formula_context,
                source_offense_override=request.source_offense_override,
            )
        elif request.damage_type is DamageType.STRATEGY:
            base_raw = self._calculate_strategy_base_damage(
                context, source, target, formula_context=formula_context,
                source_offense_override=request.source_offense_override,
            )
        elif request.damage_type is DamageType.ATTRIBUTELESS:
            # 无属性伤害（2026-11-28 本地口径）：基础伤害只有兵力伤害。
            base_raw = float(self._calculate_attributeless_base_damage(source))
        else:
            raise ValueError(f"unsupported damage type: {request.damage_type}")

        base_damage, addition = self._split_additive_basis(base_raw)
        # 无来源伤害（v4.79）：不读施加者的看破（来源侧数值）。
        pierce_rate = (
            None
            if request.sourceless
            else self._stage11_pierce_rate(context, request)
        )

        ordinary = self._modifiers.resolve_ordinary(
            context,
            request,
            rules,
            base_damage,
            extra_increase=critical.bonus if critical.triggered else 0.0,
            pierce_rate=pierce_rate,
        )
        # 无来源伤害：无施加者进阶增伤与保底伤害；目标进阶减伤照常。
        advancement = (
            1.0
            if request.sourceless
            else (
                self._advancement_out_multiplier(source)
                * self._advancement_in_multiplier(target)
            )
        )
        guaranteed = (
            0 if request.sourceless else formula.guaranteed_damage(source.troops)
        )
        original_damage = ceil(ordinary.output_damage * advancement + guaranteed)
        # 伤害率加成（v4.79 虎嗔 damage_rate_taken_up）：与伤害率**加减**
        # 后统一缩放，再照常进会心 / 增减伤乘区（用户口径 2026-12-03：
        # 原伤害率 100% + 两层 60% → 160%，而不是 100% × 1.6）。
        # 快照（DOT 施加时冻结，2026-11-18 口径）不计加成：冻结数字保持
        # 原始系数，跳伤结算时按当时层数重放（否则冻结一次、结算一次双重
        # 放大）。
        rate_bonus = (
            0.0 if snapshot_only else self._resolve_damage_rate_bonus(context, request)
        )
        scaled_damage = (
            original_damage * (request.coefficient + rate_bonus) + addition
        )
        # 无来源伤害：无施加者兵种克制与士气（保留伤害浮动）。
        counter_multiplier = (
            1.0
            if request.sourceless
            else (
                self._builtin_counter_multiplier(source.troop_type, target.troop_type)
                * self._modifiers.resolve_counter(context, request, rules)
            )
        )
        arithmetic_damage = ceil(
            scaled_damage
            * (1.0 if request.sourceless else self._morale_multiplier(source.morale))
            * counter_multiplier
        )
        random_percent = context.random.randint(*formula.random_percent_range)
        floating_damage = ceil(arithmetic_damage * random_percent / 100)

        zeroed_by = None
        alert_consumed = None
        shared_pair = None
        final_applied = ()
        current = floating_damage
        if (
            self._stage11 is not None
            and not request.sourceless
            and self._stage11.weakness_active(context, request.source_id)
        ):
            current = 0.0
            zeroed_by = "weakness"
        else:
            snapshot_contributions = None
            if snapshot_only:
                # 冻结快照（DOT 施加时，2026-11-18 口径）：目标侧最终减伤条目
                # （增伤 / 降低 / 延后 / 分担拆分）不计入冻结数字，警戒也不在
                # 施加时消耗——全部延迟到触发结算、确认伤害真实发生后，按实时
                # 状态逐条结算。
                snapshot_contributions = tuple(
                    item
                    for item in rules.modifier_contributions
                    if item.kind not in _TARGET_SIDE_FINAL_KINDS
                )
            final_result, alert_consumed, shared_pair = self._final_stage(
                context,
                request,
                rules,
                floating_damage,
                pierce_rate=pierce_rate,
                snapshot_only=snapshot_only,
                contributions=snapshot_contributions,
            )
            current = final_result.output_damage
            final_applied = final_result.applied_modifiers

        final_damage = 0 if current <= 0.0 else ceil(current)
        modifier_result = DamageModifierResult(
            input_damage=base_damage,
            output_damage=current,
            applied_modifiers=ordinary.applied_modifiers + final_applied,
        )
        trace = DamagePipelineTrace(
            prevention_status=StageEvaluationStatus.EXECUTED,
            prevention_result=prevention_result,
            hit_status=StageEvaluationStatus.EXECUTED,
            hit_result=hit_result,
            formula_policy_status=StageEvaluationStatus.EXECUTED,
            formula_policy_result=formula_policy_result,
            modifier_status=StageEvaluationStatus.EXECUTED,
            modifier_result=modifier_result,
            calculation_basis=DamageCalculationBasis.LIVE_RUNTIME,
            frozen_application_trace=None,
        )
        return DamageResult(
            source_id=attribution_source_id,
            target_id=request.target_id,
            damage_type=request.damage_type,
            source_type=request.source_type,
            coefficient=request.coefficient,
            base_damage=base_damage,
            scaled_damage=scaled_damage,
            final_damage=final_damage,
            source_skill_id=request.source_skill_id,
            source_state_id=request.source_state_id,
            source_state_instance_id=request.source_state_instance_id,
            pipeline_trace=trace,
            calculation_basis=request.calculation_basis,
            source_generation_id=request.source_generation_id,
            critical_triggered=critical.triggered,
            critical_state_id=critical.state_id,
            zeroed_by_state_id=zeroed_by,
            alert_consumed_instance_id=alert_consumed,
            shared_damage=shared_pair,
            sourceless=request.sourceless,
            credit_owner=request.credit_owner,
        )

    def _local_target_side_entries(self, context, request, consumed, shared):
        """最终减伤阶段的引擎本地目标侧条目（本地口径 2026-11-24）。

        - 警戒：条件条目——走到它时当前伤害值 ≥ 持有者最大兵力 6% 才生效，
          生效即消耗 1 层，每次伤害最多消耗 1 层；并入最终减伤乘积后一并
          被看破穿透（阈值判定值里，比它优先级高的减伤已按看破折算）。
        - 伤害分担：拆分条目——走到它时按当前伤害值拆出分担比例，分担量经
          ``shared`` 交给分区规划，由分担者按非伤害扣兵结算。
        """
        entries: list[DamageModifierContribution] = []
        target_id = request.target_id
        if self._stage11 is not None:
            threshold = self._stage11.alert_threshold(
                context.get_unit(target_id).max_troops
            )
            for instance, rate in self._stage11.alert_candidates(context, target_id):
                def include_if(value, _threshold=threshold, _consumed=consumed):
                    return not _consumed and value >= _threshold

                def on_applied(ctx, _instance=instance, _consumed=consumed):
                    _consumed.append(_instance.instance_id)
                    self._stage11.consume_alert_use(ctx, _instance)

                entries.append(
                    DamageModifierContribution(
                        phase=DamageModifierPhase.SINGLE_HIT,
                        kind=DamageModifierKind.FINAL_INCOMING_REDUCTION,
                        operation=DamageModifierOperation.MULTIPLY_FACTOR,
                        operand=1.0 - rate,
                        source=RuleContributionSource(
                            owner_id=target_id,
                            applied_by_unit_id=instance.source_id or None,
                            source_skill_id=instance.source_skill_id or None,
                            source_state_id=instance.state_id,
                            source_state_instance_id=instance.instance_id,
                            origin_key=f"alert:{instance.instance_id}",
                            source_skill_type=instance.source_skill_type or None,
                            application_sequence=_application_sequence(instance),
                        ),
                        order_key=f"alert:{instance.instance_id}",
                        include_if=include_if,
                        on_applied=on_applied,
                    )
                )
        stage9 = self._stage9
        if stage9 is not None:
            share = stage9.get_operational_damage_share(context, target_id)
            if share is not None:
                params = share.runtime_params
                ratio = params.ratio.numerator / params.ratio.denominator
                # v4.96（肉身铁壁）：承担的兵刃伤害额外降低——施加时冻结
                # 的 weapon_share_reduction 只作用于兵刃伤害。
                weapon_reduction = getattr(
                    params, "weapon_share_reduction", None
                )
                if (
                    weapon_reduction is not None
                    and request.damage_type is DamageType.WEAPON
                ):
                    reduction = (
                        weapon_reduction.numerator
                        / weapon_reduction.denominator
                    )
                    ratio = ratio * (1.0 - reduction)
                sharer_id = stage9.share_sharer_id(context, share)

                def on_share(ctx, amount, _sharer=sharer_id, _sink=shared):
                    _sink.append((_sharer, float(amount)))

                entries.append(
                    DamageModifierContribution(
                        phase=DamageModifierPhase.SINGLE_HIT,
                        kind=DamageModifierKind.FINAL_INCOMING_SHARE,
                        operation=DamageModifierOperation.MULTIPLY_FACTOR,
                        operand=1.0 - ratio,
                        source=RuleContributionSource(
                            owner_id=target_id,
                            applied_by_unit_id=share.source_id or None,
                            source_skill_id=share.source_skill_id or None,
                            source_state_id=share.state_id,
                            source_state_instance_id=share.instance_id,
                            origin_key=f"share:{share.instance_id}",
                            source_skill_type=share.source_skill_type or None,
                            application_sequence=_application_sequence(share),
                        ),
                        order_key=f"share:{share.instance_id}",
                        on_applied=on_share,
                    )
                )
        return tuple(entries)

    def _final_stage(
        self,
        context,
        request,
        rules,
        base_value,
        *,
        pierce_rate=None,
        snapshot_only=False,
        contributions=None,
    ):
        """最终增减伤阶段：规则贡献 + 引擎本地目标侧条目（警戒 / 分担）。

        返回（最终增减伤结果, 消耗的警戒实例 id, 已拆出的分担（分担者, 分担量））。
        冻结快照（``snapshot_only``）不参与警戒与分担。
        """
        consumed: list[str] = []
        shared: list[tuple[str, float]] = []
        extra = (
            ()
            if snapshot_only
            else self._local_target_side_entries(context, request, consumed, shared)
        )
        if contributions is None:
            contributions = (
                tuple(rules.modifier_contributions) if rules is not None else ()
            )
        result = self._modifiers.resolve_final(
            context,
            request,
            rules,
            base_value,
            contributions=tuple(contributions) + extra,
            pierce_rate=pierce_rate,
        )
        shared_pair = None
        if shared and shared[0][1] > 0.0:
            shared_pair = (shared[0][0], ceil(shared[0][1]))
        return result, (consumed[0] if consumed else None), shared_pair

    def _calculate_frozen_application(
        self,
        context: BattleContext,
        request: DamageRequest,
        source: UnitRuntime,
        target: UnitRuntime,
        rules: DamageRuleCollection,
        *,
        prevention_result,
        hit_result,
        critical: CriticalOutcome,
        attribution_source_id: str | None = None,
    ) -> DamageResult:
        frozen_basis = request.frozen_basis
        assert frozen_basis is not None
        # v5.11（持节镇西，本地补丁）：冻结基座路径同样派发伤害前事件
        #（用户口径含持续伤害）——攻方数值冻结口径下攻侧 buff 不改当次
        # 跳数值但照常叠层；防方属性每跳实时读，受击侧 buff 即时生效。
        context.event_bus.publish(
            event_type=EventType.BEFORE_DAMAGE,
            phase=context.current_phase,
            round_no=context.current_round,
            actor_id=request.source_id,
            target_id=request.target_id,
            payload={
                "source_id": request.source_id,
                "target_id": request.target_id,
                "damage_type": (
                    request.damage_type.value
                    if hasattr(request.damage_type, "value")
                    else str(request.damage_type)
                ),
                "source_type": (
                    request.source_type.value
                    if hasattr(request.source_type, "value")
                    else str(request.source_type or "")
                ),
                "source_skill_id": request.source_skill_id,
                "source_state_id": request.source_state_id,
                "is_periodic": True,
            },
        )
        if frozen_basis.fixed_final_damage is not None:
            # DOT 触发结算（2026-11-18 口径）：冻结数字只含施加时快照（不含
            # 目标侧最终减伤条目、未消耗警戒）。这里按持有者当前实时状态对
            # 目标侧最终减伤逐条结算（含延后 / 分担拆分；看破按触发时实时
            # 穿透最终减伤），警戒也在序列中按“走到它时的伤害值”判定阈值
            # （2026-11-24 统一口径）；被规避/抵御时整段不执行。
            fixed = frozen_basis.fixed_final_damage
            current = float(fixed)
            # 伤害率加成（v4.79 虎嗔）：冻结数字不含加成（快照不烤入），
            # 按**烘焙系数**（施加时的单跳系数；settle_dot 一次结算 N 跳时
            # request.coefficient = N×系数）重放为按当前层数的有效伤害率
            # ——后施加的虎嗔也放大既有持续伤害、被移除后不再放大。
            rate_bonus = self._resolve_damage_rate_bonus(context, request)
            bake_coefficient = float(
                getattr(frozen_basis, "coefficient", 0.0) or 0.0
            )
            if rate_bonus != 0.0 and bake_coefficient > 0:
                current *= (bake_coefficient + rate_bonus) / bake_coefficient
            alert_consumed = None
            shared_pair = None
            final_applied: tuple = ()
            if self._stage11 is not None:
                pierce_rate = self._stage11_pierce_rate(context, request)
                incoming_contributions = tuple(
                    item
                    for item in rules.modifier_contributions
                    if item.kind in _TARGET_SIDE_FINAL_KINDS
                )
                final_result, alert_consumed, shared_pair = self._final_stage(
                    context,
                    request,
                    rules,
                    current,
                    pierce_rate=pierce_rate,
                    contributions=incoming_contributions,
                )
                current = final_result.output_damage
                final_applied = final_result.applied_modifiers
            final_damage = 0 if current <= 0.0 else ceil(current)
            frozen_trace = FrozenApplicationTrace(
                application_generation_id=request.source_generation_id
                or frozen_basis.application_generation_id,
                formula_policy_result=frozen_basis.formula_policy_result,
                source_formula_facts=frozen_basis.source_formula_facts,
                coefficient=request.coefficient,
                locked_modifier_plan=frozen_basis.locked_modifier_plan,
                locked_crit_context=frozen_basis.locked_crit_context,
            )
            trace = DamagePipelineTrace(
                prevention_status=StageEvaluationStatus.EXECUTED,
                prevention_result=prevention_result,
                hit_status=StageEvaluationStatus.EXECUTED,
                hit_result=hit_result,
                formula_policy_status=StageEvaluationStatus.NOT_EVALUATED,
                formula_policy_result=None,
                modifier_status=StageEvaluationStatus.EXECUTED,
                modifier_result=DamageModifierResult(
                    input_damage=float(fixed),
                    output_damage=current,
                    applied_modifiers=final_applied,
                ),
                calculation_basis=DamageCalculationBasis.FROZEN_APPLICATION,
                frozen_application_trace=frozen_trace,
            )
            return DamageResult(
                source_id=attribution_source_id,
                target_id=request.target_id,
                damage_type=request.damage_type,
                source_type=request.source_type,
                coefficient=request.coefficient,
                base_damage=float(fixed),
                scaled_damage=float(fixed),
                final_damage=final_damage,
                source_skill_id=request.source_skill_id,
                source_state_id=request.source_state_id,
                source_state_instance_id=request.source_state_instance_id,
                pipeline_trace=trace,
                calculation_basis=request.calculation_basis,
                source_generation_id=request.source_generation_id,
                critical_triggered=False,
                alert_consumed_instance_id=alert_consumed,
                shared_damage=shared_pair,
                sourceless=request.sourceless,
                credit_owner=request.credit_owner,
            )
        formula_policy_result = frozen_basis.formula_policy_result or DamageFormulaPolicyResult(
            DamageFormulaContext(), ()
        )
        formula_context = formula_policy_result.formula_context
        if (
            self._stage11 is not None
            and formula_context.defense_policy
            is DamageDefensePolicy.NORMAL
        ):
            ignore_rate = self._stage11.defense_pierce_rate(
                context, request.source_id
            )
            if ignore_rate > 0.0:
                formula_context = DamageFormulaContext(
                    defense_policy=DamageDefensePolicy.NORMAL,
                    defense_ignore_rate=ignore_rate,
                )
        if frozen_basis.source_formula_facts is None:
            raise ValueError("FROZEN_APPLICATION requires source_formula_facts in basis")
        facts = frozen_basis.source_formula_facts
        formula = self._formula_for(request.damage_type)

        base_damage = self._calculate_base_damage_from_frozen_facts(
            context,
            facts,
            target,
            request.damage_type,
            formula_context,
        )
        guaranteed = formula.guaranteed_damage(facts.source_troops_at_application)

        locked = self._frozen_plan_contributions(
            frozen_basis.locked_modifier_plan, request
        )
        dynamic_incoming = tuple(
            contribution
            for contribution in rules.modifier_contributions
            if contribution.phase is DamageModifierPhase.INCOMING
        )
        pierce_rate = self._stage11_pierce_rate(context, request)
        ordinary = self._modifiers.resolve_ordinary(
            context,
            request,
            rules,
            base_damage,
            contributions=locked + dynamic_incoming,
            extra_increase=critical.bonus if critical.triggered else 0.0,
            pierce_rate=pierce_rate,
        )
        advancement = (
            self._frozen_advancement_out_multiplier(facts)
            * self._advancement_in_multiplier(target)
        )
        original_damage = ceil(ordinary.output_damage * advancement + guaranteed)
        # 伤害率加成（v4.79 虎嗔）：与 LIVE 路径同口径（加减后统一缩放）。
        # 该路径的 request.coefficient 可能是 N 跳合计（settle_dot 一次结算
        # 剩余跳数），加成按跳数同倍放大（每跳各吃一份）。
        rate_bonus = self._resolve_damage_rate_bonus(context, request)
        bake_coefficient = float(
            getattr(frozen_basis, "coefficient", 0.0) or 0.0
        )
        if rate_bonus != 0.0 and bake_coefficient > 0 and request.coefficient > 0:
            rate_bonus *= request.coefficient / bake_coefficient
        scaled_damage = original_damage * (request.coefficient + rate_bonus)
        counter_multiplier = (
            self._builtin_counter_multiplier(
                facts.source_troop_type_at_application, target.troop_type
            )
            * self._modifiers.resolve_counter(context, request, rules)
        )
        arithmetic_damage = ceil(
            scaled_damage
            * self._morale_multiplier(facts.source_morale_at_application)
            * counter_multiplier
        )
        random_percent = context.random.randint(*formula.random_percent_range)
        floating_damage = ceil(arithmetic_damage * random_percent / 100)

        zeroed_by = None
        alert_consumed = None
        shared_pair = None
        final_applied = ()
        current = floating_damage
        if self._stage11 is not None and self._stage11.weakness_active(
            context, request.source_id
        ):
            current = 0.0
            zeroed_by = "weakness"
        else:
            final_result, alert_consumed, shared_pair = self._final_stage(
                context,
                request,
                rules,
                floating_damage,
                pierce_rate=pierce_rate,
            )
            current = final_result.output_damage
            final_applied = final_result.applied_modifiers

        final_damage = 0 if current <= 0.0 else ceil(current)
        modifier_result = DamageModifierResult(
            input_damage=base_damage,
            output_damage=current,
            applied_modifiers=ordinary.applied_modifiers + final_applied,
        )
        frozen_trace = FrozenApplicationTrace(
            application_generation_id=request.source_generation_id
            or frozen_basis.application_generation_id,
            formula_policy_result=formula_policy_result,
            source_formula_facts=facts,
            coefficient=request.coefficient,
            locked_modifier_plan=frozen_basis.locked_modifier_plan,
            locked_crit_context=frozen_basis.locked_crit_context,
        )
        trace = DamagePipelineTrace(
            prevention_status=StageEvaluationStatus.EXECUTED,
            prevention_result=prevention_result,
            hit_status=StageEvaluationStatus.EXECUTED,
            hit_result=hit_result,
            formula_policy_status=StageEvaluationStatus.NOT_EVALUATED,
            formula_policy_result=None,
            modifier_status=StageEvaluationStatus.NOT_EVALUATED,
            modifier_result=None,
            calculation_basis=DamageCalculationBasis.FROZEN_APPLICATION,
            frozen_application_trace=frozen_trace,
        )
        return DamageResult(
            source_id=attribution_source_id,
            target_id=request.target_id,
            damage_type=request.damage_type,
            source_type=request.source_type,
            coefficient=request.coefficient,
            base_damage=base_damage,
            scaled_damage=scaled_damage,
            final_damage=final_damage,
            source_skill_id=request.source_skill_id,
            source_state_id=request.source_state_id,
            source_state_instance_id=request.source_state_instance_id,
            pipeline_trace=trace,
            calculation_basis=request.calculation_basis,
            source_generation_id=request.source_generation_id,
            critical_triggered=critical.triggered,
            critical_state_id=critical.state_id,
            zeroed_by_state_id=zeroed_by,
            alert_consumed_instance_id=alert_consumed,
            shared_damage=shared_pair,
            sourceless=request.sourceless,
            credit_owner=request.credit_owner,
        )

    def _formula_for(self, damage_type: DamageType):
        if damage_type is DamageType.WEAPON:
            return self._weapon_formula
        if damage_type is DamageType.STRATEGY:
            return self._strategy_formula
        if damage_type is DamageType.ATTRIBUTELESS:
            # 无属性伤害：借用兵刃公式对象，仅取与类型无关的保底
            # （MIN(兵力/50, 100)）与浮动区间（86%~96%）。
            return self._weapon_formula
        raise ValueError(f"unsupported damage type: {damage_type}")

    @staticmethod
    def _split_additive_basis(value) -> tuple[float, float]:
        """拆分 ``AdditiveDamageSystem`` 的 ``base × 系数 + 加法`` 基座。"""

        addition = float(getattr(value, "addition", 0.0) or 0.0)
        return float(value), addition

    @staticmethod
    def _morale_multiplier(morale: int) -> float:
        """文档士气减伤：``(100 − 士气) × 0.7%``；无士气数据时为 0。"""

        return 1.0 - 0.007 * max(0, 100 - morale)

    @staticmethod
    def _builtin_counter_multiplier(
        source_type: TroopType | None,
        target_type: TroopType | None,
    ) -> float:
        """引擎内置的枪↔骑克制；其余克制由框架以 COUNTER 阶段登记。"""

        if source_type is TroopType.SPEAR and target_type is TroopType.CAVALRY:
            return 1.12
        if source_type is TroopType.CAVALRY and target_type is TroopType.SPEAR:
            return 0.88
        return 1.0

    @staticmethod
    def _frozen_plan_contributions(
        plan,
        request: DamageRequest,
    ) -> tuple[DamageModifierContribution, ...]:
        """把冻结修正计划还原为贡献对象，供普通增减伤池复用。"""

        contributions: list[DamageModifierContribution] = []
        for item in plan:
            if not item.admitted:
                continue
            source = item.source or RuleContributionSource(
                owner_id=request.source_id,
                applied_by_unit_id=None,
                source_skill_id=request.source_skill_id,
                source_state_id=request.source_state_id,
                source_state_instance_id=request.source_state_instance_id,
                origin_key=f"frozen:{item.order_key}",
            )
            contributions.append(
                DamageModifierContribution(
                    phase=item.phase,
                    kind=item.kind,
                    operation=item.operation,
                    operand=item.operand,
                    source=source,
                    order_key=item.order_key,
                    probability=1.0,
                )
            )
        return tuple(contributions)

    @staticmethod
    def _advancement_rate(level: int, stars: int) -> float:
        """文档进阶增伤/减伤幅度。

        ``[2 + (等级 − 30) / 20] × 进阶数量 / 100``；仅在武将 30 级后生效，
        无进阶数据（``stars == 0``）时为 0，对应进阶增减伤倍率恒为 1。
        """

        if stars <= 0 or level <= 30:
            return 0.0
        return (2.0 + (level - 30) / 20.0) * stars / 100.0

    @classmethod
    def _advancement_out_multiplier(cls, source: UnitRuntime) -> float:
        return 1.0 + cls._advancement_rate(source.level, source.advancement_stars)

    @classmethod
    def _advancement_in_multiplier(cls, target: UnitRuntime) -> float:
        return 1.0 - cls._advancement_rate(target.level, target.advancement_stars)

    @classmethod
    def _frozen_advancement_out_multiplier(
        cls,
        facts: FrozenSourceFormulaFacts,
    ) -> float:
        return 1.0 + cls._advancement_rate(
            facts.source_level_at_application,
            facts.source_advancement_stars_at_application,
        )

    def _resolve_stage11_critical(
        self,
        context: BattleContext,
        request: DamageRequest,
    ) -> CriticalOutcome:
        if self._stage11 is None:
            return CriticalOutcome(False, 0.0, 0.0, None)
        if request.calculation_basis is DamageCalculationBasis.FROZEN_APPLICATION:
            basis = request.frozen_basis
            if basis is not None and isinstance(
                basis.locked_crit_context, CriticalOutcome
            ):
                return basis.locked_crit_context
            return CriticalOutcome(False, 0.0, 0.0, None)
        if request.source_type is DamageSourceType.CONTINUOUS:
            # Stage10 continuous damage must never reroll crit at tick time.
            return CriticalOutcome(False, 0.0, 0.0, None)
        if request.damage_type is DamageType.ATTRIBUTELESS:
            # 无属性伤害既非兵刃也非谋略：不参与会心/奇谋。
            return CriticalOutcome(False, 0.0, 0.0, None)
        return self._stage11.resolve_critical(
            context,
            source_id=request.source_id,
            damage_type=request.damage_type,
        )

    def _stage11_pierce_rate(
        self,
        context: BattleContext,
        request: DamageRequest,
    ) -> float | None:
        if self._stage11 is None:
            return None
        family = request.stage11_family
        if family is None:
            if request.source_type is DamageSourceType.NORMAL_ATTACK:
                family = Stage11DamageFamily.NORMAL_ATTACK
            elif request.source_type is DamageSourceType.CONTINUOUS:
                family = Stage11DamageFamily.PERIODIC_DAMAGE
            elif request.source_type is DamageSourceType.COUNTER:
                family = Stage11DamageFamily.COUNTERATTACK
            else:
                family = Stage11DamageFamily.ACTIVE_SKILL
        return self._stage11.see_through_rate(
            context,
            request.source_id,
            family,
        )

    def _early_trace(
        self,
        request: DamageRequest,
        *,
        prevention_result,
        hit_result,
    ) -> DamagePipelineTrace:
        frozen_trace = None
        if request.calculation_basis is DamageCalculationBasis.FROZEN_APPLICATION:
            basis = request.frozen_basis
            assert basis is not None
            frozen_trace = FrozenApplicationTrace(
                application_generation_id=request.source_generation_id
                or basis.application_generation_id,
                formula_policy_result=basis.formula_policy_result,
                source_formula_facts=basis.source_formula_facts,
                coefficient=request.coefficient,
                locked_modifier_plan=basis.locked_modifier_plan,
                locked_crit_context=basis.locked_crit_context,
            )
        return DamagePipelineTrace(
            prevention_status=StageEvaluationStatus.EXECUTED,
            prevention_result=prevention_result,
            hit_status=(
                StageEvaluationStatus.EXECUTED
                if hit_result is not None
                else StageEvaluationStatus.NOT_EVALUATED
            ),
            hit_result=hit_result,
            formula_policy_status=StageEvaluationStatus.NOT_EVALUATED,
            formula_policy_result=None,
            modifier_status=StageEvaluationStatus.NOT_EVALUATED,
            modifier_result=None,
            calculation_basis=request.calculation_basis,
            frozen_application_trace=frozen_trace,
        )

    @staticmethod
    def _validate_participants(
        context: BattleContext,
        request: DamageRequest,
    ) -> tuple[UnitRuntime, UnitRuntime]:
        try:
            source = context.get_unit(request.source_id)
        except KeyError as exc:
            raise InvalidDamageParticipantError(
                f"damage source does not exist: {request.source_id}"
            ) from exc
        try:
            target = context.get_unit(request.target_id)
        except KeyError as exc:
            raise InvalidDamageParticipantError(
                f"damage target does not exist: {request.target_id}"
            ) from exc

        if (
            request.calculation_basis is DamageCalculationBasis.LIVE_RUNTIME
            and not request.sourceless
        ):
            # 无来源伤害（v4.79）：source_id 仅是占位（可能是已阵亡的施加者），
            # 不做存活校验；目标照常校验。
            if source.troops <= 0:
                raise InvalidDamageParticipantError(
                    f"damage source is dead: {request.source_id}"
                )
        if target.troops <= 0:
            raise InvalidDamageParticipantError(
                f"damage target is dead: {request.target_id}"
            )
        return source, target

    @staticmethod
    def _prevented_result(
        request: DamageRequest,
        trace: DamagePipelineTrace,
        prevented_by_state_id: str | None,
        *,
        critical: CriticalOutcome | None = None,
        attribution_source_id: str | None = None,
    ) -> DamageResult:
        return DamageResult(
            source_id=(
                request.source_id
                if attribution_source_id is None
                else attribution_source_id
            ),
            target_id=request.target_id,
            damage_type=request.damage_type,
            source_type=request.source_type,
            coefficient=request.coefficient,
            base_damage=0,
            scaled_damage=0,
            final_damage=0,
            source_skill_id=request.source_skill_id,
            prevented=True,
            prevented_by_state_id=prevented_by_state_id,
            source_state_id=request.source_state_id,
            source_state_instance_id=request.source_state_instance_id,
            pipeline_trace=trace,
            calculation_basis=request.calculation_basis,
            source_generation_id=request.source_generation_id,
            critical_triggered=False if critical is None else critical.triggered,
            critical_state_id=None if critical is None else critical.state_id,
            sourceless=request.sourceless,
            credit_owner=request.credit_owner,
        )

    def _calculate_base_damage_from_frozen_facts(
        self,
        context: BattleContext,
        frozen_facts: FrozenSourceFormulaFacts,
        target: UnitRuntime,
        damage_type: DamageType,
        formula_context: DamageFormulaContext,
    ) -> int:
        """冻结基座只固定来源信息；基础伤害仍按文档公式实时计算。"""

        formula = self._formula_for(damage_type)
        offense = frozen_facts.source_combat_attribute_at_application

        if formula_context.defense_policy is DamageDefensePolicy.IGNORE_RELEVANT_TARGET_DEFENSE:
            defense = 0.0
        else:
            if damage_type is DamageType.WEAPON:
                defense = self._attributes.get_defense(context, target)
            else:
                if target.intelligence is None:
                    raise NotImplementedError(
                        "strategy base damage requires an intelligence value for target"
                    )
                defense = self._attributes.get_intelligence(context, target)
            defense *= 1.0 - formula_context.defense_ignore_rate

        attribute_damage = (
            offense * formula.level_scale(frozen_facts.source_level_at_application)
            - defense * formula.level_scale(target.level)
        )
        return max(
            0,
            ceil(
                attribute_damage
                + formula.troop_damage(frozen_facts.source_troops_at_application)
            ),
        )

    def _calculate_weapon_base_damage(
        self,
        context: BattleContext,
        source: UnitRuntime,
        target: UnitRuntime,
        *,
        formula_context: DamageFormulaContext | None = None,
        source_offense_override: float | None = None,
    ) -> int:
        if (
            formula_context is None
            or (
                formula_context.defense_policy is DamageDefensePolicy.NORMAL
                and formula_context.defense_ignore_rate <= 0.0
            )
        ) and source_offense_override is None:
            return self._weapon_formula.calculate(context, source, target)
        return self._weapon_formula.calculate(
            context,
            source,
            target,
            formula_context=formula_context,
            source_offense_override=source_offense_override,
        )

    @staticmethod
    def _calculate_attributeless_base_damage(source: UnitRuntime) -> int:
        """无属性伤害的基础伤害（2026-11-28 用户口径）：只有兵力伤害。

        兵力 ≤2000 时 = 兵力 / 2；>2000 时 = ceil(log2(兵力) × 100)。
        """

        troops = int(source.troops)
        if troops <= 2000:
            return ceil(troops / 2)
        return ceil(log2(troops) * 100)

    def _calculate_strategy_base_damage(
        self,
        context: BattleContext,
        source: UnitRuntime,
        target: UnitRuntime,
        *,
        formula_context: DamageFormulaContext | None = None,
        source_offense_override: float | None = None,
    ) -> int:
        target_defense_override: float | None = None
        if formula_context is None or formula_context.defense_policy is not (
            DamageDefensePolicy.IGNORE_RELEVANT_TARGET_DEFENSE
        ):
            # v4.60：只认生效中的守护实例（被伪报压制的守护不生效），
            # 判定概率读状态参数 chance（多实例取最高），缺省 0.35。
            guard_instances = self._stage11.effective_instances(
                context, target.unit_id, CHENG_TIAN_GUARD_STATE_ID
            )
            if guard_instances:
                chance = 0.0
                for instance in guard_instances:
                    params = instance.runtime_params
                    chance = max(
                        chance,
                        float(getattr(params, "chance", 0.35) or 0.0),
                    )
                # 无条件消耗一次随机数：不同 chance 配置下随机数序列保持
                # 一致（0 概率恒不命中，但浮动等后续随机数不错位）。
                if context.random.random() < chance:
                    target_defense_override = self._attributes.get_defense(
                        context, target
                    )
        if (
            formula_context is None
            or (
                formula_context.defense_policy is DamageDefensePolicy.NORMAL
                and formula_context.defense_ignore_rate <= 0.0
            )
        ) and source_offense_override is None:
            return self._strategy_formula.calculate(
                context,
                source,
                target,
                target_defense_override=target_defense_override,
            )
        return self._strategy_formula.calculate(
            context,
            source,
            target,
            formula_context=formula_context,
            target_defense_override=target_defense_override,
            source_offense_override=source_offense_override,
        )
