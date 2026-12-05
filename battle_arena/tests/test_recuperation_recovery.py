# -*- coding:utf-8 -*-
"""休整：默认治疗公式与施加时冻结。"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import StateSpec, parse_config
from battle_arena.custom_skills import CustomSkillError, build_apply_state_effect

from sgs_v2.battle_core.recovery_opportunity_system import RecoveryOpportunitySystem
from sgs_v2.battle_core.stage9_integerization import ExactRatio
from sgs_v2.battle_core.treatment_formula import (
    TreatmentFormulaSystem,
    TreatmentModifierSnapshot,
)


def _config(
    *, skill_rate: float | None = None, include_skill: bool = False
) -> dict:
    first = {
        "name": "来源",
        "position": "COMMANDER",
        "troops": 10000,
        "attack": 100,
        "defense": 300,
        "speed": 100,
        "intelligence": 100,
    }
    if include_skill or skill_rate is not None:
        state = {"state_id": "recuperation", "expires_round": 2}
        if skill_rate is not None:
            state["heal_coefficient"] = skill_rate
        first["inherent_skill"] = {
            "id": "test_recuperation_skill",
            "name": "休整测试",
            "type": "PASSIVE",
            "target": "SELF",
            "apply_states": [state],
        }
    return {
        "max_rounds": 1,
        "teams": [
            {"generals": [first]},
            {
                "generals": [
                    {
                        "name": "目标",
                        "position": "COMMANDER",
                        "troops": 9000,
                        "attack": 100,
                        "defense": 100,
                        "speed": 100,
                        "intelligence": 100,
                    }
                ]
            },
        ],
    }


class RecuperationRecoveryTests(unittest.TestCase):
    def _battle(self):
        battle = build_battle(parse_config(_config()), seed=1)
        source = battle.context.get_unit("A1")
        source.troops = 10000
        source.defense = 300
        source.advancement_stars = 2
        target = battle.context.get_unit("B1")
        target.max_troops = 10000
        target.troops = 9000
        target.wounded_troops = 1000
        target._wounded_pool_authoritative = True
        return battle

    def _apply_recuperation(
        self,
        battle,
        *,
        rate: float = 0.5,
        attribute: str | None = "DEFENSE",
    ):
        battle.systems.effect_executor.execute(
            battle.context,
            build_apply_state_effect(
                StateSpec(
                    "recuperation",
                    expires_round=2,
                    heal_coefficient=rate,
                    attribute=attribute,
                ),
                owner_id="B1",
                source_id="A1",
                source_skill_id="test_recuperation",
            ),
        )
        instances = battle.context.states.find(
            owner_id="B1", state_id="recuperation"
        )
        self.assertEqual(len(instances), 1)
        return instances[0]

    def test_recuperation_defaults_to_treatment_formula_and_freezes_at_application(
        self,
    ) -> None:
        battle = self._battle()
        instance = self._apply_recuperation(battle)
        potency = instance.runtime_params.recovery_potency_context

        self.assertEqual(
            instance.runtime_params.recovery_model_kind.value,
            "TREATMENT_AMOUNT",
        )
        self.assertEqual(potency.heal_coefficient, 0.5)
        self.assertEqual(potency.source_troops_at_application, 10000)
        self.assertEqual(potency.source_attribute_at_application, 300)
        self.assertEqual(
            float(potency.treatment_modifier_snapshot.red_pool), 1.04
        )

        source = battle.context.get_unit("A1")
        source.troops = 5000
        source.defense = 999
        self.assertEqual(potency.source_troops_at_application, 10000)
        self.assertEqual(potency.source_attribute_at_application, 300)

        opportunity = RecoveryOpportunitySystem.make_recuperation_opportunity(
            instance
        )
        result = battle.systems.recovery_opportunity_system.evaluate_and_resolve(
            battle.context, opportunity
        )
        self.assertTrue(result.executed)
        expected = TreatmentFormulaSystem().calculate(
            rate=0.5,
            source_troops=10000,
            source_attribute=300,
            modifiers=TreatmentModifierSnapshot(
                red_pool_multiplier=ExactRatio(104, 100)
            ),
        ).nominal_recovery
        self.assertEqual(result.resolution.request.amount, expected)

    def test_recuperation_without_attribute_uses_zero(self) -> None:
        battle = self._battle()
        instance = self._apply_recuperation(battle, attribute=None)
        potency = instance.runtime_params.recovery_potency_context
        self.assertEqual(potency.source_attribute_at_application, 0.0)

    def test_recuperation_without_rate_is_rejected(self) -> None:
        # v4.81：参数构建在施加期（统一执行路径），报错时机从构建挪到运行。
        battle = build_battle(
            parse_config(_config(include_skill=True)), seed=1
        )
        with self.assertRaises(CustomSkillError):
            battle.run()


if __name__ == "__main__":
    unittest.main()
