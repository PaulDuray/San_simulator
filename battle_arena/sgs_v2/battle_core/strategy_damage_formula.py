from __future__ import annotations

from .context import BattleContext
from .damage_formula_context import DamageDefensePolicy, DamageFormulaContext
from .unit import UnitRuntime
from .weapon_damage_formula import WeaponBaseDamageFormula


class StrategyBaseDamageFormula(WeaponBaseDamageFormula):
    """基础谋略伤害。

    与基础兵刃伤害共享同一套等级系数、兵力伤害与基础伤害下限；
    属性对抗改为攻击者智力 vs 防守者智力。士气、兵种克制、随机浮动与
    增减伤由 ``DamageSystem`` 统一结算。
    """

    def calculate(
        self,
        context: BattleContext,
        source: UnitRuntime,
        target: UnitRuntime,
        *,
        formula_context: DamageFormulaContext | None = None,
        target_defense_override: float | None = None,
        source_offense_override: float | None = None,
    ) -> int:
        formula_context = formula_context or DamageFormulaContext()
        if source_offense_override is None and source.intelligence is None:
            raise NotImplementedError(
                "strategy base damage requires an intelligence value for source"
            )
        if (
            formula_context.defense_policy is DamageDefensePolicy.NORMAL
            and target.intelligence is None
        ):
            raise NotImplementedError(
                "strategy base damage requires an intelligence value for target"
            )
        return super().calculate(
            context,
            source,
            target,
            formula_context=formula_context,
            target_defense_override=target_defense_override,
            source_offense_override=source_offense_override,
        )

    def _source_combat_attribute(
        self,
        context: BattleContext,
        source: UnitRuntime,
    ) -> float:
        return self._attributes.get_intelligence(context, source)

    def _target_combat_attribute(
        self,
        context: BattleContext,
        target: UnitRuntime,
    ) -> float:
        return self._attributes.get_intelligence(context, target)
