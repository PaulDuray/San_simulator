from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from enum import Enum

from .context import BattleContext
from .enums import DamageType
from .events import EventType
from .official_state_catalog import OfficialStateId
from . import special_state_query
from .stage11_state_params import (
    AlertStateParams,
    ARENA_STRATEGEM_DAMAGE_UP_STATE_ID,
    ARENA_STRATEGY_IMMUNITY_STATE_ID,
    CriticalStateParams,
    DamageReductionPierceStateParams,
    DisarmStateParams,
    EvasionStateParams,
    JIAN_XIONG_STATE_ID,
    JianXiongStateParams,
    LifeStealStateParams,
    ResistanceStateParams,
    Stage11TimedFlagParams,
    StunStateParams,
)
from .state_instance import StateInstance
from typing import TYPE_CHECKING

from .state_effectiveness import (
    InactivityCause,
    LocalRuleCauseRef,
    StateEffectivenessContribution,
    SuppressionCause,
)

if TYPE_CHECKING:
    from .state_effectiveness import StateEffectivenessPolicy
    from .state_lifecycle_system import StateLifecycleSystem


class ContractBoundaryViolation(RuntimeError):
    """Raised when frozen research explicitly forbids inventing a runtime answer."""


class Stage11DamageFamily(str, Enum):
    NORMAL_ATTACK = "NORMAL_ATTACK"
    ASSAULT_SKILL = "ASSAULT_SKILL"
    ACTIVE_SKILL = "ACTIVE_SKILL"
    PERIODIC_DAMAGE = "PERIODIC_DAMAGE"
    COUNTERATTACK = "COUNTERATTACK"
    CLEAVE = "CLEAVE"
    COMMAND_XIEFANWEI = "COMMAND_DAMAGE_XIEFANWEI"
    REACTION_YIZHIBAOYUAN = "TACTIC_REACTION_YIZHIBAOYUAN"
    EQUIPMENT_CAITA = "EQUIPMENT_TRAIT_CAITA"
    EQUIPMENT_CHONGZHEN = "EQUIPMENT_TRAIT_CHONGZHEN"
    EQUIPMENT_JINGJI = "EQUIPMENT_TRAIT_JINGJI"
    COUNTER_QILINGSANJUN = "COUNTERATTACK_QILINGSANJUN"


class SeeThroughEligibility(str, Enum):
    SUPPORTED_APPLICABLE = "SUPPORTED_APPLICABLE"
    SUPPORTED_NO_INVOCATION = "SUPPORTED_NO_INVOCATION"
    UNSUPPORTED_UNKNOWN = "UNSUPPORTED_UNKNOWN"


@dataclass(frozen=True, slots=True)
class CriticalOutcome:
    triggered: bool
    chance: float
    bonus: float
    state_id: str | None


@dataclass(frozen=True, slots=True)
class Stage11HitOutcome:
    prevented: bool
    prevented_by_state_id: str | None
    evasion_probability: float
    sure_hit: bool
    resistance_consumed_instance_id: str | None = None


def stage11_legacy_effectiveness_adapter(
    context: BattleContext,
    instance: StateInstance,
    _session,
) -> StateEffectivenessContribution:
    """Behavior-preserving Stage11 blockers expressed as Shared Foundation causes."""
    params = instance.runtime_params
    suppression: list[SuppressionCause] = []
    inactivity: list[InactivityCause] = []

    if bool(getattr(params, "is_suppressed", False)):
        suppression.append(
            SuppressionCause(
                "STAGE11_LEGACY_SUPPRESSED",
                LocalRuleCauseRef(f"{instance.instance_id}:is_suppressed"),
            )
        )

    if bool(getattr(params, "source_dependent", False)):
        source_id = instance.source_id
        source = context.units.get(source_id) if source_id is not None else None
        if source is None or not source.is_alive:
            inactivity.append(
                InactivityCause(
                    "STAGE11_SOURCE_DEPENDENCY_INACTIVE",
                    LocalRuleCauseRef(f"{instance.instance_id}:source_dependency"),
                )
            )

    if isinstance(params, (ResistanceStateParams, AlertStateParams)) and params.remaining_uses <= 0:
        inactivity.append(
            InactivityCause(
                "STAGE11_REMAINING_USES_DEPLETED",
                LocalRuleCauseRef(f"{instance.instance_id}:remaining_uses"),
            )
        )
    if isinstance(params, StunStateParams) and params.remaining_blocks <= 0:
        inactivity.append(
            InactivityCause(
                "STAGE11_REMAINING_BLOCKS_DEPLETED",
                LocalRuleCauseRef(f"{instance.instance_id}:remaining_blocks"),
            )
        )

    return StateEffectivenessContribution(
        suppression_causes=tuple(suppression),
        inactivity_causes=tuple(inactivity),
    )


class Stage11StateRuntime:
    """Read/arbitration façade for Stage11 states.

    StateRegistry remains physical storage. StateLifecycleSystem remains the only
    physical mutation owner; this class only asks that owner to replace/remove
    typed instances after a gameplay decision.
    """

    def __init__(
        self,
        lifecycle: "StateLifecycleSystem",
        state_effectiveness_policy: "StateEffectivenessPolicy | None" = None,
    ) -> None:
        if not hasattr(lifecycle, "update_runtime_params") or not hasattr(lifecycle, "remove"):
            raise TypeError("lifecycle must provide StateLifecycleSystem mutation seams")
        self._lifecycle = lifecycle
        self._state_effectiveness_policy = state_effectiveness_policy

    @staticmethod
    def _ordered(instances: list[StateInstance] | tuple[StateInstance, ...]) -> tuple[StateInstance, ...]:
        return tuple(sorted(instances, key=lambda item: (item.applied_round, item.instance_id)))

    def instances(
        self, context: BattleContext, owner_id: str, state_id: OfficialStateId | str
    ) -> tuple[StateInstance, ...]:
        sid = state_id.value if isinstance(state_id, OfficialStateId) else state_id
        return self._ordered(context.states.find(owner_id=owner_id, state_id=sid))

    def is_effective(self, context: BattleContext, instance: StateInstance) -> bool:
        if self._state_effectiveness_policy is not None:
            return self._state_effectiveness_policy.evaluate_state(
                context, instance
            ).effective

        # Explicit legacy compatibility path for isolated non-production tests.
        params = instance.runtime_params
        if bool(getattr(params, "is_suppressed", False)):
            return False
        if bool(getattr(params, "source_dependent", False)):
            source_id = instance.source_id
            if source_id is None:
                return False
            source = context.units.get(source_id)
            if source is None or not source.is_alive:
                return False
        if isinstance(params, ResistanceStateParams) and params.remaining_uses <= 0:
            return False
        if isinstance(params, AlertStateParams) and params.remaining_uses <= 0:
            return False
        if isinstance(params, StunStateParams) and params.remaining_blocks <= 0:
            return False
        return True

    def effective_instances(
        self, context: BattleContext, owner_id: str, state_id: OfficialStateId | str
    ) -> tuple[StateInstance, ...]:
        return tuple(
            item for item in self.instances(context, owner_id, state_id)
            if self.is_effective(context, item)
        )

    def has_effective(
        self, context: BattleContext, owner_id: str, state_id: OfficialStateId | str
    ) -> bool:
        return bool(self.effective_instances(context, owner_id, state_id))

    @staticmethod
    def _roll(context: BattleContext, probability: float) -> bool:
        if probability <= 0.0:
            return False
        if probability >= 1.0:
            return True
        return context.random.chance(probability)

    def _replace(self, context: BattleContext, instance: StateInstance, params) -> StateInstance:
        return self._lifecycle.update_runtime_params(
            context, instance.instance_id, params
        )

    def _consume_resistance(
        self, context: BattleContext, instance: StateInstance
    ) -> None:
        params = instance.runtime_params
        if not isinstance(params, ResistanceStateParams):
            raise TypeError("690083 RESISTANCE requires ResistanceStateParams")
        if params.remaining_uses <= 0:
            return
        new_uses = params.remaining_uses - 1
        self._publish_consumed(context, instance, new_uses)
        if new_uses == 0:
            self._lifecycle.remove(context, instance.instance_id, reason="CONSUMED")
        else:
            self._replace(
                context, instance,
                dataclasses.replace(params, remaining_uses=new_uses),
            )

    @staticmethod
    def _publish_consumed(
        context: BattleContext,
        instance: StateInstance,
        remaining_uses: int,
    ) -> None:
        context.event_bus.publish(
            event_type=EventType.STATE_USE_CONSUMED,
            phase=context.current_phase,
            round_no=context.current_round,
            actor_id=instance.source_id,
            target_id=instance.owner_id,
            payload={
                "state_id": instance.state_id,
                "state_instance_id": instance.instance_id,
                "consumed_uses": 1,
                "remaining_uses": remaining_uses,
            },
        )

    def resolve_hit(
        self,
        context: BattleContext,
        *,
        source_id: str,
        target_id: str,
        sourceless: bool = False,
        phase: str = "full",
        damage_type: DamageType | None = None,
    ) -> Stage11HitOutcome:
        # 无来源伤害（v4.79 铁索传递）：不读必中、不掷规避（不可规避）；
        # 抵御照常消耗并抵挡。
        # v5.09（护卫，本地补丁）：phase 拆段——"evasion" 只做 sure_hit+
        # 规避掷点（不碰抵御）；"no_evasion" 跳过规避掷点（抵御与 sure_hit
        # 语义照常）；"full" 维持原行为。damage_system 用两段编排表达
        # 「规避 → 护卫转移 → 抵御」的防御顺序。
        # v5.35（荣光，本地补丁）：damage_type 参数供谋略限定的概率免伤
        # （arena_strategy_immunity）掷点；None 时跳过（旧调用方兼容）。
        if phase not in ("full", "evasion", "no_evasion"):
            raise ValueError("phase must be 'full' | 'evasion' | 'no_evasion'")
        sure_hit = (
            False
            if sourceless
            else self.has_effective(
                context, source_id, OfficialStateId.SURE_HIT
            )
        )
        evasion_probability = 0.0
        if phase != "no_evasion" and not sure_hit and not sourceless:
            complement = 1.0
            hit_charged: list[StateInstance] = []
            for inst in self.effective_instances(
                context, target_id, OfficialStateId.EVASION
            ):
                params = inst.runtime_params
                if not isinstance(params, EvasionStateParams):
                    raise TypeError("690082 EVASION requires EvasionStateParams")
                complement *= 1.0 - params.probability
                if params.consume_on_hit:
                    hit_charged.append(inst)
            evasion_probability = 1.0 - complement
            rolled = self._roll(context, evasion_probability)
            # v5.10（垒实迎击，本地补丁）：一次性规避（consume_on_hit）
            # 掷点后必定消耗——无论规避成败；必中 / 无来源 / no_evasion
            # 阶段不掷点，也就不消耗（保留到下次）。
            for inst in hit_charged:
                self._lifecycle.remove(
                    context, inst.instance_id, reason="CONSUMED"
                )
            if rolled:
                return Stage11HitOutcome(
                    prevented=True,
                    prevented_by_state_id=OfficialStateId.EVASION.value,
                    evasion_probability=evasion_probability,
                    sure_hit=False,
                )
            # v5.35（荣光，本地补丁）：谋略限定的概率免伤（与规避同待遇——
            # 必中 / 无来源 / no_evasion 阶段不掷点；规避先掷，未规避才轮到
            # 本掷点）。多实例按补集叠乘（与规避同法）；命中后 prevented_by
            # 带本状态 id，damage_system 按 IMMUNITY_LIKE 归因。
            if damage_type is DamageType.STRATEGY:
                immunity_complement = 1.0
                for inst in self.effective_instances(
                    context, target_id, ARENA_STRATEGY_IMMUNITY_STATE_ID
                ):
                    chance = float(
                        getattr(inst.runtime_params, "chance", 0.0) or 0.0
                    )
                    immunity_complement *= 1.0 - min(1.0, max(0.0, chance))
                immunity_probability = 1.0 - immunity_complement
                if self._roll(context, immunity_probability):
                    return Stage11HitOutcome(
                        prevented=True,
                        prevented_by_state_id=ARENA_STRATEGY_IMMUNITY_STATE_ID,
                        evasion_probability=evasion_probability,
                        sure_hit=False,
                    )
        if phase == "evasion":
            return Stage11HitOutcome(
                prevented=False,
                prevented_by_state_id=None,
                evasion_probability=evasion_probability,
                sure_hit=sure_hit,
            )

        resistance = self.effective_instances(
            context, target_id, OfficialStateId.BARRIER
        )
        if resistance:
            instance = resistance[0]
            self._consume_resistance(context, instance)
            if not sure_hit:
                return Stage11HitOutcome(
                    prevented=True,
                    prevented_by_state_id=OfficialStateId.BARRIER.value,
                    evasion_probability=evasion_probability,
                    sure_hit=False,
                    resistance_consumed_instance_id=instance.instance_id,
                )
            return Stage11HitOutcome(
                prevented=False,
                prevented_by_state_id=None,
                evasion_probability=evasion_probability,
                sure_hit=True,
                resistance_consumed_instance_id=instance.instance_id,
            )

        return Stage11HitOutcome(
            prevented=False,
            prevented_by_state_id=None,
            evasion_probability=evasion_probability,
            sure_hit=sure_hit,
        )

    def resolve_critical(
        self,
        context: BattleContext,
        *,
        source_id: str,
        damage_type: DamageType,
    ) -> CriticalOutcome:
        state_id = (
            OfficialStateId.CRITICAL
            if damage_type is DamageType.WEAPON
            else OfficialStateId.STRATEGY_CRITICAL
        )
        if damage_type is DamageType.ATTRIBUTELESS:
            # 无属性伤害（2026-11-28 本地口径）既非兵刃也非谋略：
            # 不参与会心/奇谋。
            return CriticalOutcome(False, 0.0, 0.0, None)
        instances = self.effective_instances(context, source_id, state_id)
        if not instances:
            return CriticalOutcome(False, 0.0, 0.0, None)

        chance = 0.0
        bonus_increment = 0.0
        for inst in instances:
            params = inst.runtime_params
            if not isinstance(params, CriticalStateParams):
                raise TypeError(f"{state_id.value} requires CriticalStateParams")
            chance_inst = params.chance
            if params.round_decay > 0.0:
                # v5.35 玉玺（符命自立）：按获得回合（applied_round）逐回合
                # 线性衰减，与框架 arena 增减伤 round_decay 同语义。
                elapsed = max(0, context.current_round - inst.applied_round)
                fraction = 1.0 - params.round_decay * elapsed
                # 衰减份额 ≤ 1e-9 视为归零（「直至第 8 回合降至 0」的精确
                # 归零；否则 1/7 这类衰减步长会留下浮点残差）。
                chance_inst = (
                    0.0 if fraction <= 1e-9 else chance_inst * fraction
                )
            chance += chance_inst
            bonus_increment += params.bonus
        chance = min(chance, 1.0)
        # 基础会心伤害 +100% 只计一次，各实例的 bonus 为叠加增量
        # （2026-11-25 语义修正：旧口径每个实例 bonus=1.0，多状态并存时
        # 会心伤害被重复相加成 +200%）。锦帆百翎：甘宁自身 1 + 0.3，
        # 友军 1 + 0.15（+锦帆军 0.06 概率状态 bonus=0）。
        critical_bonus = 1.0 + bonus_increment
        # v5.35（契约 C4，长虑）：奇谋伤害提高（arena_strategem_damage_up）
        # ——rate 为相对加成，乘在持有者造成的奇谋会心伤害倍率上（只在
        # 谋略会心分支；rate 多实例求和后一次性相乘，如 0.10 → ×1.10）。
        if state_id is OfficialStateId.STRATEGY_CRITICAL:
            strategem_total = 0.0
            for inst in self.effective_instances(
                context, source_id, ARENA_STRATEGEM_DAMAGE_UP_STATE_ID
            ):
                strategem_total += float(
                    getattr(inst.runtime_params, "rate", 0.0) or 0.0
                )
            critical_bonus *= 1.0 + max(0.0, strategem_total)
        return CriticalOutcome(
            triggered=self._roll(context, chance),
            chance=chance,
            bonus=critical_bonus,
            state_id=state_id.value,
        )

    def break_formation_active(self, context: BattleContext, source_id: str) -> bool:
        return self.has_effective(
            context, source_id, OfficialStateId.DEFENSE_PIERCE
        )

    def defense_pierce_rate(self, context: BattleContext, source_id: str) -> float:
        """部分破阵：累加来源当前生效的按比例无视防御状态。

        通用特殊状态框架：``pierce_on_damage`` 原语（择时口径）按次掷骰——
        每次伤害结算独立判定冻结的 ``chance``，成功贡献冻结的 ``rate``
        （概率/幅度均在施加时按施加者属性冻结）。
        """

        total = 0.0
        for instance in self.effective_instances(
            context, source_id, "defense_pierce_rate"
        ):
            total += float(
                getattr(instance.runtime_params, "rate", 0.0) or 0.0
            )
        for instance in context.states.states_of(source_id):
            effects = getattr(instance.runtime_params, "special_effects", None)
            if not effects:
                continue
            if not self.is_effective(context, instance):
                continue
            for effect in effects:
                if getattr(effect, "kind", None) != "pierce_on_damage":
                    continue
                chance = self._pierce_chance(context, source_id, effect)
                if chance >= 1.0 or self._roll(context, chance):
                    # 幅度已在施加时冻结（rate_scaling）。
                    total += float(getattr(effect, "rate", 0.0) or 0.0)
        return max(0.0, min(1.0, total))

    @staticmethod
    def _pierce_chance(context: BattleContext, source_id: str, effect) -> float:
        """破阵按次概率：``chance × ((属性 + a) / b) × c``（判定时实时）。

        本地补丁（2026-11-28，v4.61）：属性读**实时值**——战斗登记了
        AttributeSystem（框架键 ``arena_attribute_system``）时经它读取含
        状态修正的值，未登记时回退基础值；缩放后执行 ``chance_floor`` /
        ``chance_cap``。
        """

        chance = float(getattr(effect, "chance", 0.0) or 0.0)
        attribute = getattr(effect, "chance_scaling_attribute", None)
        if attribute:
            unit = context.units.get(source_id)
            value = 0.0
            if unit is not None:
                system = (getattr(context, "metadata", None) or {}).get(
                    "arena_attribute_system"
                )
                live = (
                    system.get_attribute(context, unit, str(attribute).lower())
                    if system is not None
                    else None
                )
                value = float(
                    live
                    if live is not None
                    else (getattr(unit, str(attribute).lower(), 0.0) or 0.0)
                )
            a = float(getattr(effect, "chance_scaling_a", 0.0) or 0.0)
            b = float(getattr(effect, "chance_scaling_b", 1.0) or 1.0)
            c_raw = getattr(effect, "chance_scaling_c", 1.0)
            c = 1.0 if c_raw is None else float(c_raw)
            if c != 0:
                if b <= 0:
                    b = 1.0
                chance *= max(0.0, ((value + a) / b) * c)
            # c=0（2026-12-20 用户口径）：scaling 不生效，不缩放直接读
            # 原值（倍率按恒等 1，不再把 0 强转为 1 后参与缩放）。
        floor = getattr(effect, "chance_floor", None)
        cap = getattr(effect, "chance_cap", None)
        if floor is not None:
            chance = max(float(floor), chance)
        if cap is not None:
            chance = min(float(cap), chance)
        return max(0.0, min(1.0, chance))

    def weakness_active(self, context: BattleContext, source_id: str) -> bool:
        return self.has_effective(
            context, source_id, OfficialStateId.WEAKNESS
        )

    def weakness_blocks(self, context: BattleContext, source_id: str) -> bool:
        """虚弱归零裁决（v5.39 P2）：True = 本次伤害归零。

        无虚弱实例时不掷任何骰（随机流与旧版一致）；首实例参数不带
        ``block_probability``（旧版 Stage11TimedFlagParams）时恒 True
        （零随机消耗，行为与旧版 weakness_active 完全一致）；带概率时
        多实例取第一个有效实例（与恐惧 / 缴械口径一致，不叠乘），
        >= 1.0 恒归零、<= 0 恒不归零（零随机消耗），其余掷
        ``context.random.chance``。
        """

        instances = self.effective_instances(
            context, source_id, OfficialStateId.WEAKNESS
        )
        if not instances:
            return False
        probability = getattr(
            instances[0].runtime_params, "block_probability", None
        )
        if probability is None:
            return True
        return self._roll(context, float(probability))

    def healing_block_active(self, context: BattleContext, target_id: str) -> bool:
        if self.has_effective(
            context, target_id, OfficialStateId.HEALING_BAN
        ):
            return True
        # 通用特殊状态框架：control 原语（生效即禁疗，概率已在施加时结算）。
        return special_state_query.special_control_blocks(
            context, self, target_id, "HEALING_BAN"
        )

    def disarm_blocks(self, context: BattleContext, actor_id: str) -> bool:
        instances = self.effective_instances(
            context, actor_id, OfficialStateId.DISARM
        )
        if instances:
            instance = instances[0]
            params = instance.runtime_params
            if not isinstance(params, DisarmStateParams):
                raise TypeError("690102 DISARM requires DisarmStateParams")
            return self._roll(context, params.block_probability)
        # 通用特殊状态框架：control 原语（生效即缴械）。
        return special_state_query.special_control_blocks(
            context, self, actor_id, "DISARM"
        )

    def stun_blocks(self, context: BattleContext, owner_id: str) -> bool:
        """震慑裁决：官方震慑（含生效性判定）或特殊状态 control 原语。"""

        if self.effective_instances(
            context, owner_id, OfficialStateId.STUN
        ):
            return True
        return special_state_query.special_control_blocks(
            context, self, owner_id, "STUN"
        )

    def has_special_control(
        self, context: BattleContext, owner_id: str, control_type: str
    ) -> bool:
        """特殊状态 control 原语查询（不含官方状态）。"""

        return special_state_query.special_control_blocks(
            context, self, owner_id, control_type
        )

    def see_through_rate(
        self,
        context: BattleContext,
        source_id: str,
        family: Stage11DamageFamily,
    ) -> float | None:
        instances = self.effective_instances(
            context, source_id, OfficialStateId.DAMAGE_REDUCTION_PIERCE
        )
        if not instances:
            return None
        if len(instances) != 1:
            raise ContractBoundaryViolation(
                "690221 multiple active instances lack frozen generic composition semantics"
            )
        params = instances[0].runtime_params
        if not isinstance(params, DamageReductionPierceStateParams):
            raise TypeError(
                "690221 DAMAGE_REDUCTION_PIERCE requires DamageReductionPierceStateParams"
            )
        eligibility = self.see_through_eligibility(family)
        if eligibility is SeeThroughEligibility.UNSUPPORTED_UNKNOWN:
            raise ContractBoundaryViolation(
                f"Damage family {family.value} is UNSUPPORTED_UNKNOWN for State 690221"
            )
        if eligibility is SeeThroughEligibility.SUPPORTED_NO_INVOCATION:
            return None
        return params.rate

    @staticmethod
    def see_through_eligibility(
        family: Stage11DamageFamily,
    ) -> SeeThroughEligibility:
        if family in {
            Stage11DamageFamily.NORMAL_ATTACK,
            Stage11DamageFamily.ASSAULT_SKILL,
            Stage11DamageFamily.ACTIVE_SKILL,
            Stage11DamageFamily.PERIODIC_DAMAGE,
            Stage11DamageFamily.COMMAND_XIEFANWEI,
            Stage11DamageFamily.REACTION_YIZHIBAOYUAN,
        }:
            return SeeThroughEligibility.SUPPORTED_APPLICABLE
        if family in {
            Stage11DamageFamily.EQUIPMENT_CAITA,
            Stage11DamageFamily.EQUIPMENT_CHONGZHEN,
            Stage11DamageFamily.EQUIPMENT_JINGJI,
            Stage11DamageFamily.COUNTER_QILINGSANJUN,
        }:
            return SeeThroughEligibility.SUPPORTED_NO_INVOCATION
        return SeeThroughEligibility.UNSUPPORTED_UNKNOWN

    @staticmethod
    def alert_threshold(max_carry_troops: int) -> float:
        """Canonical 690099 threshold: max(100, 6% of maximum carrying troops).

        The comparison is inclusive at the call site: candidate_damage >= threshold
        triggers ALERT. This helper deliberately avoids integerizing the 6% boundary.
        """
        if isinstance(max_carry_troops, bool) or not isinstance(max_carry_troops, int):
            raise TypeError("max_carry_troops must be an int")
        if max_carry_troops <= 0:
            raise ValueError("max_carry_troops must be > 0")
        return max(100.0, max_carry_troops * 6 / 100)

    def alert_candidates(
        self, context: BattleContext, target_id: str
    ) -> tuple[tuple[StateInstance, float], ...]:
        """持有者当前生效的警戒实例及其减伤率。

        本地口径（2026-11-24）：警戒并入最终减伤阶段，按条目顺序与 6% 阈值在
        ``DamageModifierSystem.resolve_final`` 里逐条判定；本方法只做读取。
        """
        rows: list[tuple[StateInstance, float]] = []
        for instance in self.effective_instances(
            context, target_id, OfficialStateId.VIGILANCE
        ):
            params = instance.runtime_params
            if not isinstance(params, AlertStateParams):
                raise TypeError("690099 ALERT requires AlertStateParams")
            rate = params.reduction_rate.numerator / params.reduction_rate.denominator
            rows.append((instance, float(rate)))
        return tuple(rows)

    def consume_alert_use(self, context: BattleContext, instance: StateInstance) -> None:
        """消耗一层警戒（该警戒条目在最终减伤阶段生效时由伤害管线调用）。

        v5.24：事件仍即时发布（消费者与测试依赖不变）；「警戒消耗」的
        战报行改由渲染器从 DAMAGE_DEALT payload 的 ``final_modifiers``
        派生（``alert_consumed`` 详情由 damage_resolution 附加）——行序
        天然紧跟伤害行（此前消耗事件在伤害结算中途发布、恒在伤害行前）。
        """
        params = instance.runtime_params
        if not isinstance(params, AlertStateParams):
            raise TypeError("690099 ALERT requires AlertStateParams")
        new_uses = params.remaining_uses - 1
        self._publish_consumed(context, instance, new_uses)
        if new_uses == 0:
            self._lifecycle.remove(context, instance.instance_id, reason="CONSUMED")
        else:
            self._replace(
                context,
                instance,
                dataclasses.replace(params, remaining_uses=new_uses),
            )

    def lifesteal_instances(
        self, context: BattleContext, source_id: str, damage_type: DamageType
    ) -> tuple[StateInstance, ...]:
        if damage_type is DamageType.ATTRIBUTELESS:
            # 无属性伤害（2026-11-28 本地口径）既非兵刃也非谋略：
            # 不吃倒戈/攻心。
            return ()
        sid = (
            OfficialStateId.WEAPON_LIFESTEAL
            if damage_type is DamageType.WEAPON
            else OfficialStateId.STRATEGY_LIFESTEAL
        )
        result = self.effective_instances(context, source_id, sid)
        for item in result:
            if not isinstance(item.runtime_params, LifeStealStateParams):
                raise TypeError(f"{sid.value} requires LifeStealStateParams")
        return result

    def jian_xiong_instances(
        self, context: BattleContext, source_id: str
    ) -> tuple[StateInstance, ...]:
        """乱世奸雄：持有者造成伤害后治疗状态施加者，与伤害类型无关。"""

        result = self.effective_instances(context, source_id, JIAN_XIONG_STATE_ID)
        for item in result:
            if not isinstance(item.runtime_params, JianXiongStateParams):
                raise TypeError(f"{JIAN_XIONG_STATE_ID} requires JianXiongStateParams")
        return result

    def maintain_action_start(
        self, context: BattleContext, owner_id: str
    ) -> None:
        """Advance generic holder-action-start clocks.

        STUN has its own opportunity-consumption clock and is handled by
        consume_stun_natural_action().
        """
        for instance in tuple(context.states.states_of(owner_id)):
            params = instance.runtime_params
            if isinstance(params, StunStateParams):
                continue
            remaining = getattr(params, "remaining_action_starts", None)
            if remaining is None:
                continue
            if remaining <= 1:
                self._lifecycle.remove(context, instance.instance_id)
                continue
            self._replace(
                context,
                instance,
                dataclasses.replace(params, remaining_action_starts=remaining - 1),
            )

    def consume_stun_natural_action(
        self, context: BattleContext, owner_id: str
    ) -> bool:
        instances = self.instances(context, owner_id, OfficialStateId.STUN)
        if not instances:
            # 通用特殊状态框架：control 原语震慑无机会时钟，生效即阻挡。
            return special_state_query.special_control_blocks(
                context, self, owner_id, "STUN"
            )
        instance = instances[0]
        params = instance.runtime_params
        if not isinstance(params, StunStateParams):
            raise TypeError("690111 STUN requires StunStateParams")
        if params.remaining_blocks <= 0:
            self._lifecycle.remove(context, instance.instance_id)
            return False
        if not self.is_effective(context, instance):
            return False
        self._replace(
            context,
            instance,
            dataclasses.replace(params, remaining_blocks=params.remaining_blocks - 1),
        )
        return True
