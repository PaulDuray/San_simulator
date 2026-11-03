# -*- coding:utf-8 -*-
"""伤兵与治疗公式（2026-10 文档口径）的单元测试。"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config
from sgs_v2.battle_core.additive_treatment_formula import AdditiveTreatmentFormulaSystem
from sgs_v2.battle_core.recovery_system import RecoveryRequest, RecoverySystem
from sgs_v2.battle_core.stage9_integerization import ExactRatio
from sgs_v2.battle_core.treatment_formula import (
    TreatmentFormulaSystem,
    TreatmentModifierSnapshot,
)
from sgs_v2.battle_core.troop_system import TroopSystem
from sgs_v2.battle_core.unit import UnitRuntime


def _unit(troops=10000, max_troops=10000):
    return UnitRuntime(
        "u1",
        "单位",
        "T",
        max_troops=max_troops,
        troops=troops,
        attack=100,
        defense=100,
        speed=100,
    )


class WoundedTests(unittest.TestCase):
    def test_wounded_is_ninety_percent_floor(self) -> None:
        unit = _unit()
        result = TroopSystem().apply_damage(unit, 1001)
        self.assertEqual(result.actual_change, 1001)
        self.assertEqual(unit.wounded_troops, 900)

    def test_round_decay_is_ninety_percent_floor(self) -> None:
        unit = _unit()
        troop_system = TroopSystem()
        troop_system.apply_damage(unit, 1000)
        troop_system.apply_damage(unit, 500)
        self.assertEqual(unit.wounded_troops, 1350)
        troop_system.decay_wounded(unit)
        self.assertEqual(unit.wounded_troops, 1215)

    def test_direct_loss_enters_wounded_pool_completely(self) -> None:
        unit = _unit()
        troop_system = TroopSystem()
        result = troop_system.apply_direct_loss(unit, 1000)
        self.assertEqual(result.actual_change, 1000)
        # 非伤害扣兵在当回合 100% 进入伤兵池
        self.assertEqual(unit.wounded_troops, 1000)
        # 跨回合仍与其他伤兵一起 ×0.9
        troop_system.decay_wounded(unit)
        self.assertEqual(unit.wounded_troops, 900)


class TreatmentFormulaTests(unittest.TestCase):
    def setUp(self) -> None:
        self.formula = TreatmentFormulaSystem()

    def test_troop_recovery_uses_damage_piecewise_curve(self) -> None:
        self.assertEqual(self.formula.troop_recovery(1000), 100)
        self.assertEqual(self.formula.troop_recovery(2000), 200)
        self.assertEqual(self.formula.troop_recovery(2001), 197)
        self.assertEqual(self.formula.troop_recovery(10000), 429)

    def test_formula_multiplies_rate_and_advancement_then_ceils(self) -> None:
        result = self.formula.calculate(
            rate=1.5,
            source_troops=1000,
            source_attribute=50,
            modifiers=TreatmentModifierSnapshot(
                red_pool_multiplier=ExactRatio(110, 100)
            ),
        )
        self.assertEqual(result.troop_recovery_value, 100)
        self.assertEqual(result.nominal_recovery, 248)  # 150 × 1.5 × 1.1 = 247.5

    def test_negative_affecting_attribute_is_clamped_to_zero(self) -> None:
        result = self.formula.calculate(
            rate=1.0,
            source_troops=1000,
            source_attribute=-50,
        )
        self.assertEqual(result.source_attribute, 0.0)
        self.assertEqual(result.nominal_recovery, 100)

    def test_legacy_side_pools_are_ignored(self) -> None:
        result = self.formula.calculate(
            rate=1.0,
            source_troops=1000,
            source_attribute=0,
            modifiers=TreatmentModifierSnapshot(
                source_side_deltas=(ExactRatio(1, 2),),
                target_side_deltas=(ExactRatio(1, 2),),
            ),
        )
        self.assertEqual(result.nominal_recovery, 100)

    def test_additive_variable_is_folded_into_effective_rate(self) -> None:
        formula = AdditiveTreatmentFormulaSystem()
        result = formula.calculate(
            rate=1.5,
            source_troops=1000,
            source_attribute=50,
            modifiers=TreatmentModifierSnapshot(
                red_pool_multiplier=ExactRatio(110, 100)
            ),
            base_addition=30,
        )
        self.assertEqual(result.nominal_recovery, 297)  # 180 × 1.5 × 1.1


class RecoveryCapTests(unittest.TestCase):
    def test_recovery_is_capped_by_target_wounded_pool(self) -> None:
        config = parse_config(
            {
                "teams": [
                    {
                        "generals": [
                            {
                                "name": "甲",
                                "position": "COMMANDER",
                                "troops": 9000,
                                "attack": 100,
                                "defense": 100,
                                "speed": 100,
                            }
                        ]
                    },
                    {
                        "generals": [
                            {
                                "name": "乙",
                                "position": "COMMANDER",
                                "troops": 10000,
                                "attack": 100,
                                "defense": 100,
                                "speed": 100,
                            }
                        ]
                    },
                ]
            }
        )
        battle = build_battle(config, seed=1)
        target = battle.context.units["A1"]
        target.max_troops = 10000
        target.troops = 9000
        target.wounded_troops = 500
        target._wounded_pool_authoritative = True

        result = battle.systems.recovery_system.resolve(
            battle.context,
            RecoveryRequest(source_id="A1", target_id="A1", amount=1000),
        )
        self.assertEqual(result.modified_recovery, 500)
        self.assertEqual(result.troop_change.actual_change, 500)
        self.assertEqual(target.wounded_troops, 0)


if __name__ == "__main__":
    unittest.main()
