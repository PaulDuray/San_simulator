# -*- coding:utf-8 -*-
"""急救：默认治疗公式、施加时冻结，以及草船借箭的实际损兵比例例外。"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import StateSpec, parse_config
from battle_arena.custom_skills import CustomSkillError, build_apply_state_effect

from sgs_v2.battle_core.damage_aftermath_port import (
    DamageAftermathFact,
    DamageHitTopology,
)
from sgs_v2.battle_core.enums import DamageType
from sgs_v2.battle_core.operation_identity import SourceType
from sgs_v2.battle_core.recovery_opportunity_system import RecoveryOpportunitySystem
from sgs_v2.battle_core.stage9_integerization import ExactRatio
from sgs_v2.battle_core.treatment_formula import (
    TreatmentFormulaSystem,
    TreatmentModifierSnapshot,
)


def _config(*, first_aid_rate: float | None = 0.5) -> dict:
    state = {"state_id": "first_aid", "expires_round": 2}
    if first_aid_rate is not None:
        state["heal_coefficient"] = first_aid_rate
    return {
        "max_rounds": 1,
        "teams": [
            {
                "generals": [
                    {
                        "name": "来源",
                        "position": "COMMANDER",
                        "troops": 10000,
                        "attack": 100,
                        "defense": 300,
                        "speed": 100,
                        "intelligence": 100,
                        "inherent_skill": {
                            "id": "test_first_aid_skill",
                            "name": "急救测试",
                            "type": "PASSIVE",
                            "target": "SELF",
                            "apply_states": [state],
                        },
                    }
                ]
            },
            {
                "generals": [
                    {
                        "name": "目标",
                        "position": "COMMANDER",
                        "troops": 5000,
                        "attack": 100,
                        "defense": 100,
                        "speed": 100,
                        "intelligence": 100,
                    }
                ]
            },
        ],
    }


def _aftermath(*, loss: int = 1000) -> DamageAftermathFact:
    return DamageAftermathFact(
        damage_instance_id="first-aid-damage",
        target_id="B1",
        source_type=SourceType.NORMAL_ATTACK,
        damage_type=DamageType.WEAPON,
        assigned_target_damage=loss,
        actual_target_troop_loss=loss,
        target_troops_after=9000,
        target_defeated=False,
        hit_topology=DamageHitTopology.RESOLVED_HIT,
    )


class FirstAidRecoveryTests(unittest.TestCase):
    def _battle(self, *, source_defense: int = 300):
        battle = build_battle(parse_config(_config()), seed=1)
        source = battle.context.get_unit("A1")
        source.troops = 10000
        source.defense = source_defense
        source.advancement_stars = 2
        target = battle.context.get_unit("B1")
        target.max_troops = 10000
        target.troops = 9000
        target.wounded_troops = 1000
        target._wounded_pool_authoritative = True
        return battle

    def _apply_first_aid(
        self,
        battle,
        *,
        heal_coefficient: float = 0.6,
        attribute: str | None = "DEFENSE",
        recovery_model: str | None = None,
    ):
        state = StateSpec(
            "first_aid",
            expires_round=2,
            heal_coefficient=heal_coefficient,
            attribute=attribute,
            recovery_model=recovery_model,
        )
        battle.systems.effect_executor.execute(
            battle.context,
            build_apply_state_effect(
                state,
                owner_id="B1",
                source_id="A1",
                source_skill_id="test_first_aid",
            ),
        )
        instances = battle.context.states.find(
            owner_id="B1", state_id="first_aid"
        )
        self.assertEqual(len(instances), 1)
        return instances[0]

    def test_first_aid_defaults_to_treatment_formula_and_freezes_at_application(
        self,
    ) -> None:
        battle = self._battle()
        instance = self._apply_first_aid(battle)
        potency = instance.runtime_params.recovery_potency_context

        self.assertEqual(
            instance.runtime_params.recovery_model_kind.value,
            "TREATMENT_AMOUNT",
        )
        self.assertEqual(potency.heal_coefficient, 0.6)
        self.assertEqual(potency.source_troops_at_application, 10000)
        self.assertEqual(potency.source_attribute_at_application, 300)
        self.assertEqual(
            float(potency.treatment_modifier_snapshot.red_pool), 1.04
        )

        # 快照之后来源属性/兵力变化，不应改变本次急救的冻结值。
        source = battle.context.get_unit("A1")
        source.troops = 5000
        source.defense = 999
        self.assertEqual(potency.source_troops_at_application, 10000)
        self.assertEqual(potency.source_attribute_at_application, 300)

        aftermath = _aftermath()
        opportunity = RecoveryOpportunitySystem.make_first_aid_opportunity(
            instance, aftermath
        )
        result = battle.systems.recovery_opportunity_system.evaluate_and_resolve(
            battle.context, opportunity, aftermath_fact=aftermath
        )
        self.assertTrue(result.executed)
        expected = TreatmentFormulaSystem().calculate(
            rate=0.6,
            source_troops=10000,
            source_attribute=300,
            modifiers=TreatmentModifierSnapshot(
                red_pool_multiplier=ExactRatio(104, 100)
            ),
        ).nominal_recovery
        self.assertEqual(result.resolution.request.amount, expected)

    def test_first_aid_without_attribute_uses_zero_as_formula_attribute(self) -> None:
        battle = self._battle()
        instance = self._apply_first_aid(battle, heal_coefficient=0.5, attribute=None)
        potency = instance.runtime_params.recovery_potency_context
        self.assertEqual(potency.source_attribute_at_application, 0.0)

        aftermath = _aftermath()
        opportunity = RecoveryOpportunitySystem.make_first_aid_opportunity(
            instance, aftermath
        )
        result = battle.systems.recovery_opportunity_system.evaluate_and_resolve(
            battle.context, opportunity, aftermath_fact=aftermath
        )
        self.assertTrue(result.executed)
        expected = TreatmentFormulaSystem().calculate(
            rate=0.5,
            source_troops=10000,
            source_attribute=0,
            modifiers=TreatmentModifierSnapshot(
                red_pool_multiplier=ExactRatio(104, 100)
            ),
        ).nominal_recovery
        self.assertEqual(result.resolution.request.amount, expected)

    def test_damage_ratio_model_uses_actual_target_loss(self) -> None:
        battle = self._battle()
        instance = self._apply_first_aid(
            battle,
            heal_coefficient=0.28,
            attribute=None,
            recovery_model="DAMAGE_RATIO",
        )
        aftermath = _aftermath(loss=1000)
        opportunity = RecoveryOpportunitySystem.make_first_aid_opportunity(
            instance, aftermath
        )
        result = battle.systems.recovery_opportunity_system.evaluate_and_resolve(
            battle.context, opportunity, aftermath_fact=aftermath
        )
        self.assertTrue(result.executed)
        self.assertEqual(result.resolution.request.amount, 280)

    def test_damage_ratio_model_ceils_fractional_amount(self) -> None:
        battle = self._battle()
        instance = self._apply_first_aid(
            battle,
            heal_coefficient=0.28,
            attribute=None,
            recovery_model="DAMAGE_RATIO",
        )
        aftermath = _aftermath(loss=5)
        opportunity = RecoveryOpportunitySystem.make_first_aid_opportunity(
            instance, aftermath
        )
        result = battle.systems.recovery_opportunity_system.evaluate_and_resolve(
            battle.context, opportunity, aftermath_fact=aftermath
        )
        self.assertTrue(result.executed)
        # 5 × 28% = 1.4：治疗统一向上取整为 2（round 会得到 1）。
        self.assertEqual(result.resolution.request.amount, 2)

    def test_first_aid_without_rate_is_rejected(self) -> None:
        # v4.81：参数构建在施加期（统一执行路径），报错时机从构建挪到运行。
        battle = build_battle(
            parse_config(_config(first_aid_rate=None)), seed=1
        )
        with self.assertRaises(CustomSkillError):
            battle.run()


if __name__ == "__main__":
    unittest.main()
