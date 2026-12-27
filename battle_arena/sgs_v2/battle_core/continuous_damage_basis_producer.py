from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from .attribute_system import AttributeSystem
from .damage_formula_context import DamageDefensePolicy, DamageFormulaContext
from .damage_formula_policy_system import DamageFormulaPolicyResult, DamageFormulaPolicySystem
from .damage_modifier_system import DamageModifierSystem
from .damage_rule_provider import (
    DamageRuleProvider,
    StateDamageRuleProvider,
)
from .damage_state_rule_bindings import DEFAULT_STAGE8_STATE_RULE_BINDINGS
from .enums import DamageSourceType, DamageType, TroopType
from .official_state_catalog import OfficialStateId
from .skill_runtime import SkillSlot
from .stage10_state_params import (
    FrozenContinuousDamageBasis,
    FrozenSourceFormulaFacts,
    HistoricalDamageSourceRef,
)
from .state_generation import StateApplicationGenerationId

if TYPE_CHECKING:
    from .context import BattleContext


# 持续伤害 damage_type 覆盖哨兵（本地口径，十面埋伏）：config 放行 DOT
# 状态写 ``"HIGHER_OF_ATTACK_AND_INTELLIGENCE"``，builder 把该字符串原样
# 存入 ``context.metadata["arena_dot_damage_types"]``；capture 时按攻方
# 武力/智力较高者动态路由（同叛逃默认路由），冻结基数走对应防方属性。
HIGHER_OF_ATTACK_AND_INTELLIGENCE = "HIGHER_OF_ATTACK_AND_INTELLIGENCE"


@dataclass(frozen=True, slots=True)
class ContinuousDamageApplicationRequest:
    """
    Request object for capturing immutable application-time facts for continuous damage states.
    """

    source_id: str
    target_id: str
    state_id: str
    application_generation_id: StateApplicationGenerationId
    coefficient: float = 1.0
    source_skill_id: str | None = None
    source_skill_slot: SkillSlot | None = None
    physical_state_instance_id: str | None = None


class ContinuousDamageBasisProducer:
    """
    Stage8 application-time producer capturing immutable continuous damage facts (STAGE8_ADDENDUM §5, STAGE10.md §29).
    Captures:
    - Route selection (REBELLION dynamically selects WEAPON vs STRATEGY by comparing ATK vs INT at capture time)
    - Formula policy (REBELLION locks IGNORE_RELEVANT_TARGET_DEFENSE; others NORMAL)
    - Source formula facts (source troops, combat attribute, level, morale, troop type)
    - Ordered ordinary modifier plan (probabilistic decisions evaluated once at application time)
    - Historical source reference
    """

    def __init__(
        self,
        attribute_system: AttributeSystem | None = None,
        *,
        rule_provider: DamageRuleProvider | None = None,
        formula_policy_system: DamageFormulaPolicySystem | None = None,
        modifier_system: DamageModifierSystem | None = None,
        stage11_state_runtime=None,
        damage_system=None,
    ) -> None:
        self._attributes = attribute_system or AttributeSystem()
        self._rule_provider = (
            StateDamageRuleProvider(DEFAULT_STAGE8_STATE_RULE_BINDINGS)
            if rule_provider is None
            else rule_provider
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
        self._damage_system = damage_system

    def freeze_base_damage(
        self,
        context: BattleContext,
        basis: FrozenContinuousDamageBasis,
        *,
        target_id: str,
    ) -> FrozenContinuousDamageBasis:
        """v5.13（本地补丁）：施加时刻记录**基础伤害数值**。

        用施加时刻双方的实时属性 / 兵力跑一遍基础公式（属性项 + 兵力项，
        不含乘区与掷点），存入 ``basis.base_damage_at_application``。tick
        时代入 ``fixed_base_damage`` 通道代替基础伤害——乘区与增减伤全
        实时、可会心；被护卫转移时该值原样跟随（不按护卫者重算）。
        替代 2026-11-18 的「烤终段数字」口径（fixed_final_damage 施加时
        snapshot 整条管线回填——攻方乘区烤死、永不掷会心，v5.13 退役）。
        """

        if self._damage_system is None:
            return basis
        from .damage_system import DamageRequest

        # 本地口径（叛逃修复）：capture 已把无视防御锁进
        # ``basis.formula_policy_result``（IGNORE_RELEVANT_TARGET_DEFENSE），
        # 冻结基数必须同样消费——否则 v5.13 的基础公式会把防方属性烤进
        # 记录值，叛逃「无视防御」在施加时被静默丢弃。
        policy_result = basis.formula_policy_result
        ignore_defense = (
            policy_result is not None
            and policy_result.formula_context.defense_policy
            is DamageDefensePolicy.IGNORE_RELEVANT_TARGET_DEFENSE
        )
        request = DamageRequest(
            source_id=basis.source_unit_id,
            target_id=target_id,
            damage_type=basis.damage_type,
            source_type=DamageSourceType.CONTINUOUS,
            coefficient=basis.coefficient,
            source_skill_id=basis.source_skill_id,
            ignore_defense=ignore_defense,
        )
        try:
            base = self._damage_system.calculate_base_damage(
                context, request
            )
        except (NotImplementedError, KeyError, ValueError):
            # A malformed/legacy state without a usable source/target attribute
            # falls back to the live formula lane rather than breaking the
            # application itself.
            return basis
        return replace(
            basis,
            base_damage_at_application=max(0.0, float(base)),
        )

    def _route_higher_of(self, context: BattleContext, source) -> DamageType:
        """HIGHER_OF 路由（施加时刻）：攻方实时武力不低于智力走兵刃
        （防方按统率对抗），否则走谋略（防方按智力对抗）。

        叛逃（OfficialStateId.REBELLION）默认路由与 DOT 覆盖哨兵
        ``HIGHER_OF_ATTACK_AND_INTELLIGENCE``（十面埋伏口径）共用。
        """

        effective_atk = self._attributes.get_attack(context, source)
        effective_int = (
            self._attributes.get_intelligence(context, source)
            if source.intelligence is not None
            else 0.0
        )
        if effective_atk >= effective_int:
            return DamageType.WEAPON
        return DamageType.STRATEGY

    def capture(
        self,
        context: BattleContext,
        request: ContinuousDamageApplicationRequest,
    ) -> FrozenContinuousDamageBasis:
        source = context.get_unit(request.source_id)

        state_id_str = (
            request.state_id.value
            if isinstance(request.state_id, OfficialStateId)
            else str(request.state_id)
        )

        # 1. Route selection
        if state_id_str == OfficialStateId.ROUT.value:
            damage_type = DamageType.WEAPON
        elif state_id_str in (
            OfficialStateId.BURN.value,
            OfficialStateId.FLOOD.value,
            OfficialStateId.POISON.value,
            OfficialStateId.SANDSTORM.value,
        ):
            damage_type = DamageType.STRATEGY
        elif state_id_str == OfficialStateId.REBELLION.value:
            damage_type = self._route_higher_of(context, source)
        else:
            damage_type = DamageType.STRATEGY

        # 本地口径（2026-11-14）：框架可经 context.metadata 注册"战法:状态 →
        # 伤害类型"覆盖（如水淹七军的水攻为兵刃伤害），优先于默认路由。
        # v5.23（十面埋伏）：覆盖值也可以是哨兵
        # HIGHER_OF_ATTACK_AND_INTELLIGENCE——施加时刻按攻方武力/智力
        # 较高者动态选通道（同叛逃默认路由），冻结基数走对应防方属性。
        overrides = (getattr(context, "metadata", None) or {}).get(
            "arena_dot_damage_types"
        )
        if overrides:
            override_type = overrides.get(
                f"{request.source_skill_id}:{state_id_str}"
            )
            if override_type is not None:
                if override_type == HIGHER_OF_ATTACK_AND_INTELLIGENCE:
                    damage_type = self._route_higher_of(context, source)
                else:
                    damage_type = override_type

        # 2. Formula policy
        if (
            state_id_str == OfficialStateId.REBELLION.value
            or (
                self._stage11 is not None
                and self._stage11.break_formation_active(context, request.source_id)
            )
        ):
            formula_policy_result = DamageFormulaPolicyResult(
                formula_context=DamageFormulaContext(
                    defense_policy=DamageDefensePolicy.IGNORE_RELEVANT_TARGET_DEFENSE
                ),
                contributors=(),
            )
        else:
            ignore_rate = (
                0.0
                if self._stage11 is None
                else self._stage11.defense_pierce_rate(
                    context, request.source_id
                )
            )
            formula_policy_result = DamageFormulaPolicyResult(
                formula_context=DamageFormulaContext(
                    defense_policy=DamageDefensePolicy.NORMAL,
                    defense_ignore_rate=ignore_rate,
                ),
                contributors=(),
            )

        # 3. Source-side formula facts
        if damage_type is DamageType.WEAPON:
            combat_attribute = self._attributes.get_attack(context, source)
        else:
            combat_attribute = (
                self._attributes.get_intelligence(context, source)
                if source.intelligence is not None
                else 0.0
            )

        source_formula_facts = FrozenSourceFormulaFacts(
            source_troops_at_application=source.troops,
            source_combat_attribute_at_application=float(combat_attribute),
            source_level_at_application=source.level,
            source_morale_at_application=source.morale,
            source_troop_type_at_application=source.troop_type,
            source_advancement_stars_at_application=source.advancement_stars,
            # v5.38（本地口径）：典藏 / 动态增量单独冻结（各 +1，0–2），
            # tick 时与进阶数合并为施加时的有效进阶数；纯进阶数字段保持
            # 0–5 原口径（鸭子/旧构造方缺字段时按 0，行为不变）。
            source_skin_advancement_stars_at_application=(
                int(bool(getattr(source, "collection_skin", False)))
                + int(bool(getattr(source, "dynamic_skin", False)))
            ),
            source_military_books_active_at_application=source.military_books_active,
        )

        # 4. v5.13（本地补丁）：来源侧普通修饰计划与施加时会心掷点**退役**——
        # 原口径在施加时一次性掷点锁定（locked_modifier_plan /
        # locked_crit_context），新口径下 tick 走 LIVE 管线，乘区（含攻方
        # 增减伤）与会心/奇谋全部实时结算。结构字段保留传空（兼容旧数据）。

        # 5. Historical source reference
        historical_source = HistoricalDamageSourceRef(
            source_unit_id=request.source_id,
            source_skill_id=request.source_skill_id,
            source_skill_slot=request.source_skill_slot,
            source_state_id=request.state_id,
            physical_state_instance_id=request.physical_state_instance_id,
            application_generation_id=request.application_generation_id,
        )

        return FrozenContinuousDamageBasis(
            application_generation_id=request.application_generation_id,
            source_unit_id=request.source_id,
            damage_type=damage_type,
            coefficient=request.coefficient,
            source_skill_id=request.source_skill_id,
            source_skill_slot=request.source_skill_slot,
            source_state_id=request.state_id,
            physical_state_instance_id=request.physical_state_instance_id,
            source_formula_facts=source_formula_facts,
            formula_policy_result=formula_policy_result,
            locked_modifier_plan=(),
            locked_crit_context=None,
            historical_source=historical_source,
        )
