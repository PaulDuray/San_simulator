# -*- coding:utf-8 -*-
"""伤害公式（2026-10 文档口径）的单元测试。"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config
from sgs_v2.battle_core.damage_modifier_system import DamageModifierSystem
from sgs_v2.battle_core.damage_modifiers import (
    DamageModifierContribution,
    DamageModifierKind,
    DamageModifierOperation,
    DamageModifierPhase,
)
from sgs_v2.battle_core.damage_rule_models import RuleContributionSource
from sgs_v2.battle_core.damage_system import DamageRequest, DamageSystem
from sgs_v2.battle_core.enums import DamageSourceType, DamageType
from sgs_v2.battle_core.weapon_damage_formula import WeaponBaseDamageFormula


def _run(*, atk_stats=None, def_stats=None, atk_skills=None, def_skills=None, seed=7):
    attacker = {
        "name": "攻击方",
        "position": "COMMANDER",
        "troops": 10000,
        "attack": 300,
        "defense": 150,
        "speed": 150,
        "intelligence": 100,
        "troop_type": "CAVALRY",
        "skills": atk_skills or [],
    }
    defender = {
        "name": "防守方",
        "position": "COMMANDER",
        "troops": 10000,
        "attack": 150,
        "defense": 100,
        "speed": 100,
        "intelligence": 100,
        "troop_type": "CAVALRY",
        "skills": def_skills or [],
    }
    attacker.update(atk_stats or {})
    defender.update(def_stats or {})
    config = parse_config(
        {
            "max_rounds": 1,
            "teams": [{"generals": [attacker]}, {"generals": [defender]}],
        }
    )
    battle = build_battle(config, seed=seed)
    battle.run()
    return battle


def _damage(battle, actor="A1"):
    return sum(
        int(event.payload.get("damage", 0) or 0)
        for event in battle.context.event_bus.history
        if event.event_type.name == "DAMAGE_DEALT" and event.actor_id == actor
    )


def _passive(states):
    return {
        "id": "formula_probe",
        "type": "PASSIVE",
        "target": "SELF",
        "apply_states": states,
    }


class ComponentFormulaTests(unittest.TestCase):
    def test_troop_damage_uses_documented_piecewise_curve(self) -> None:
        self.assertEqual(WeaponBaseDamageFormula.troop_damage(1000), 100)
        self.assertEqual(WeaponBaseDamageFormula.troop_damage(2000), 200)
        # 文档 >2000 使用 ceil((log2(N) - 9) * 100)
        self.assertEqual(WeaponBaseDamageFormula.troop_damage(2001), 197)
        self.assertEqual(WeaponBaseDamageFormula.troop_damage(5000), 329)
        self.assertEqual(WeaponBaseDamageFormula.troop_damage(10000), 429)

    def test_guaranteed_damage_caps_at_one_hundred(self) -> None:
        self.assertEqual(WeaponBaseDamageFormula.guaranteed_damage(200), 4)
        self.assertEqual(WeaponBaseDamageFormula.guaranteed_damage(2000), 40)
        self.assertEqual(WeaponBaseDamageFormula.guaranteed_damage(10000), 100)

    def test_level_scale_matches_document(self) -> None:
        self.assertEqual(WeaponBaseDamageFormula.level_scale(1), 1.0)
        self.assertEqual(WeaponBaseDamageFormula.level_scale(20), 1.0)
        self.assertEqual(WeaponBaseDamageFormula.level_scale(50), 1.6)
        self.assertAlmostEqual(WeaponBaseDamageFormula.level_scale(70), 2.0)


class PipelineFormulaTests(unittest.TestCase):
    def test_random_band_is_86_to_96_percent(self) -> None:
        battle = _run(atk_stats={"troops": 200})
        # base = 300×1.6 − 100×1.6 + 20 = 340；original = 340 + 4 = 344
        self.assertGreaterEqual(_damage(battle), 344 * 86 // 100)
        self.assertLessEqual(_damage(battle), -(-344 * 96 // 100))

    def test_morale_reduces_arithmetic_damage(self) -> None:
        baseline = _damage(_run(atk_stats={"troops": 200}))
        low = _damage(_run(atk_stats={"troops": 200, "morale": 50}))
        self.assertAlmostEqual(low / baseline, 0.65, delta=0.02)

    def test_guaranteed_damage_is_not_scaled_by_ordinary_pool(self) -> None:
        baseline = _damage(_run(atk_stats={"troops": 200}))
        buffed = _damage(
            _run(
                atk_stats={"troops": 200},
                atk_skills=[
                    _passive([{"state_id": "arena_outgoing_up", "rate": 0.2}])
                ],
            )
        )
        # 340×1.2 + 4 = 412，而不是 (340+4)×1.2 = 412.8
        self.assertAlmostEqual(buffed / baseline, 412 / 344, delta=0.01)

    def test_ordinary_reduction_is_capped_at_ninety_percent(self) -> None:
        battle = _run(
            atk_stats={"troops": 200},
            def_skills=[
                _passive(
                    [
                        {"state_id": "arena_incoming_down", "rate": 0.6, "stack_mode": "accumulate"},
                        {"state_id": "arena_incoming_down", "rate": 0.6, "stack_mode": "accumulate"},
                    ]
                )
            ],
        )
        baseline = _damage(_run(atk_stats={"troops": 200}))
        # 340×0.1 + 4 = 38（未封顶会是 17 + 4 = 21）
        self.assertAlmostEqual(_damage(battle) / baseline, 38 / 344, delta=0.01)

    def test_final_increases_are_summed(self) -> None:
        baseline = _damage(_run(atk_stats={"troops": 200}))
        battle = _run(
            atk_stats={"troops": 200},
            atk_skills=[
                _passive(
                    [
                        {"state_id": "arena_final_up", "rate": 0.2, "stack_mode": "accumulate"},
                        {"state_id": "arena_final_up", "rate": 0.2, "stack_mode": "accumulate"},
                    ]
                )
            ],
        )
        self.assertAlmostEqual(_damage(battle) / baseline, 1.4, delta=0.02)

    def test_final_reductions_add(self) -> None:
        baseline = _damage(_run(atk_stats={"troops": 200}))
        battle = _run(
            atk_stats={"troops": 200},
            atk_skills=[
                _passive(
                    [
                        {"state_id": "arena_final_down", "rate": 0.2, "stack_mode": "accumulate"},
                        {"state_id": "arena_final_down", "rate": 0.2, "stack_mode": "accumulate"},
                    ]
                )
            ],
        )
        self.assertAlmostEqual(_damage(battle) / baseline, 0.6, delta=0.02)

    def test_final_outgoing_and_incoming_directions(self) -> None:
        baseline = _damage(_run(atk_stats={"troops": 200}))
        cases = (
            (
                _run(
                    atk_stats={"troops": 200},
                    atk_skills=[_passive([{"state_id": "arena_final_up", "rate": 0.2, "stack_mode": "accumulate"}])],
                ),
                1.2,
            ),
            (
                _run(
                    atk_stats={"troops": 200},
                    atk_skills=[_passive([{"state_id": "arena_final_down", "rate": 0.2, "stack_mode": "accumulate"}])],
                ),
                0.8,
            ),
            (
                _run(
                    atk_stats={"troops": 200},
                    def_skills=[
                        _passive(
                            [{"state_id": "arena_final_incoming_up", "rate": 0.2}]
                        )
                    ],
                ),
                1.2,
            ),
            (
                _run(
                    atk_stats={"troops": 200},
                    def_skills=[
                        _passive(
                            [{"state_id": "arena_final_incoming_down", "rate": 0.2}]
                        )
                    ],
                ),
                0.8,
            ),
        )
        for battle, expected in cases:
            with self.subTest(expected=expected):
                self.assertAlmostEqual(
                    _damage(battle) / baseline, expected, delta=0.02
                )

    def test_final_outgoing_and_incoming_pools_combine(self) -> None:
        baseline = _damage(_run(atk_stats={"troops": 200}))
        battle = _run(
            atk_stats={"troops": 200},
            atk_skills=[
                _passive(
                    [
                        {"state_id": "arena_final_up", "rate": 0.2, "stack_mode": "accumulate"},
                        {"state_id": "arena_final_down", "rate": 0.1},
                    ]
                )
            ],
            def_skills=[
                _passive(
                    [
                        {"state_id": "arena_final_incoming_up", "rate": 0.2},
                        {"state_id": "arena_final_incoming_down", "rate": 0.1},
                    ]
                )
            ],
        )
        # (1 + 0.2 - 0.1) × (1 + 0.2) × (1 - 0.1) = 1.188
        self.assertAlmostEqual(_damage(battle) / baseline, 1.188, delta=0.02)

    def test_final_incoming_effects_multiply_individually(self) -> None:
        baseline = _damage(_run(atk_stats={"troops": 200}))
        battle = _run(
            atk_stats={"troops": 200},
            def_skills=[
                _passive(
                    [
                        {"state_id": "arena_final_incoming_up", "rate": 0.2,
                         "stack_mode": "instance"},
                        {"state_id": "arena_final_incoming_up", "rate": 0.3,
                         "stack_mode": "instance"},
                        {"state_id": "arena_final_incoming_down", "rate": 0.2,
                         "stack_mode": "instance"},
                        {"state_id": "arena_final_incoming_down", "rate": 0.1,
                         "stack_mode": "instance"},
                    ]
                )
            ],
        )
        # (1+0.2)×(1+0.3)×(1-0.2)×(1-0.1) = 1.1232
        self.assertAlmostEqual(_damage(battle) / baseline, 1.1232, delta=0.02)

    def test_final_parameters_are_absolute(self) -> None:
        baseline = _damage(_run(atk_stats={"troops": 200}))
        cases = (
            (
                _run(
                    atk_stats={"troops": 200},
                    atk_skills=[
                        _passive([{"state_id": "arena_final_up", "rate": -0.2}])
                    ],
                ),
                1.2,
            ),
            (
                _run(
                    atk_stats={"troops": 200},
                    atk_skills=[
                        _passive([{"state_id": "arena_final_down", "rate": -0.2}])
                    ],
                ),
                0.8,
            ),
            (
                _run(
                    atk_stats={"troops": 200},
                    def_skills=[
                        _passive(
                            [{"state_id": "arena_final_incoming_up", "rate": -0.2}]
                        )
                    ],
                ),
                1.2,
            ),
            (
                _run(
                    atk_stats={"troops": 200},
                    def_skills=[
                        _passive(
                            [{"state_id": "arena_final_incoming_down", "rate": -0.2}]
                        )
                    ],
                ),
                0.8,
            ),
        )
        for battle, expected in cases:
            with self.subTest(expected=expected):
                self.assertAlmostEqual(
                    _damage(battle) / baseline, expected, delta=0.02
                )

    def test_critical_bonus_joins_ordinary_increase_pool(self) -> None:
        baseline = _damage(_run(atk_stats={"troops": 200}))
        critical_only = _damage(
            _run(
                atk_stats={"troops": 200},
                atk_skills=[
                    _passive([{"state_id": "critical", "chance": 1.0}])
                ],
            )
        )
        self.assertAlmostEqual(critical_only / baseline, 2.0, delta=0.02)

        critical_plus_outgoing = _damage(
            _run(
                atk_stats={"troops": 200},
                atk_skills=[
                    _passive(
                        [
                            {"state_id": "critical", "chance": 1.0},
                            {"state_id": "arena_outgoing_up", "rate": 0.2},
                        ]
                    )
                ],
            )
        )
        # 会心 +100% 与普通增伤 +20% 相加 → ×2.2（而不是 ×2.4）
        self.assertAlmostEqual(
            critical_plus_outgoing / baseline, 2.2, delta=0.03
        )

    def test_final_contributions_use_absolute_magnitude(self) -> None:
        battle = _run(atk_stats={"troops": 200})
        source = RuleContributionSource(
            owner_id="A1",
            applied_by_unit_id=None,
            source_skill_id="probe",
            source_state_id=None,
            source_state_instance_id=None,
            origin_key="test",
        )
        request = DamageRequest(
            source_id="A1",
            target_id="B1",
            damage_type=DamageType.WEAPON,
            source_type=DamageSourceType.NORMAL_ATTACK,
            coefficient=1.0,
        )

        def contribution(kind, operand, order_key):
            return DamageModifierContribution(
                phase=DamageModifierPhase.SINGLE_HIT,
                kind=kind,
                operation=DamageModifierOperation.MULTIPLY_FACTOR,
                operand=operand,
                source=source,
                order_key=order_key,
            )

        system = DamageModifierSystem()
        # v5.24 攻方最终池改逐条应用（用户裁决，与防方对称）：两条
        # 「最终造成伤害增加」取绝对值后逐条相乘 1.3 × 1.2 = 1.56
        # （旧加总口径 1.5 为有意变化）。
        summed = system.resolve_final(
            battle.context,
            request,
            contributions=(
                contribution(DamageModifierKind.FINAL_INCREASE, 1.3, "a"),
                contribution(DamageModifierKind.FINAL_INCREASE, 0.8, "b"),
            ),
            floating_damage=100.0,
        )
        self.assertAlmostEqual(summed.output_damage, 156.0)
        # 最终造成伤害增加 1.3、最终造成伤害减少 0.8 → 1.3 × 0.8 = 1.04
        reduced = system.resolve_final(
            battle.context,
            request,
            contributions=(
                contribution(DamageModifierKind.FINAL_INCREASE, 1.3, "a"),
                contribution(DamageModifierKind.FINAL_REDUCTION, 0.8, "b"),
            ),
            floating_damage=100.0,
        )
        self.assertAlmostEqual(reduced.output_damage, 104.0)
        # 最终受到伤害增加 0.2、最终受到伤害减少 0.1 → 1.2 × 0.9 = 1.08
        incoming = system.resolve_final(
            battle.context,
            request,
            contributions=(
                contribution(DamageModifierKind.FINAL_INCOMING_INCREASE, 1.2, "a"),
                contribution(DamageModifierKind.FINAL_INCOMING_REDUCTION, 0.9, "b"),
            ),
            floating_damage=100.0,
        )
        self.assertAlmostEqual(incoming.output_damage, 108.0)

    def test_final_reduction_pierce_uses_aggregate_factor_without_touching_increase(
        self,
    ) -> None:
        battle = _run(atk_stats={"troops": 200})
        source = RuleContributionSource(
            owner_id="A1",
            applied_by_unit_id=None,
            source_skill_id="probe",
            source_state_id=None,
            source_state_instance_id=None,
            origin_key="test",
        )
        request = DamageRequest(
            source_id="A1",
            target_id="B1",
            damage_type=DamageType.WEAPON,
            source_type=DamageSourceType.NORMAL_ATTACK,
            coefficient=1.0,
        )

        def contribution(kind, operand, order_key):
            return DamageModifierContribution(
                phase=DamageModifierPhase.SINGLE_HIT,
                kind=kind,
                operation=DamageModifierOperation.MULTIPLY_FACTOR,
                operand=operand,
                source=source,
                order_key=order_key,
            )

        system = DamageModifierSystem()
        reduction = contribution(
            DamageModifierKind.FINAL_INCOMING_REDUCTION, 0.5, "reduction"
        )
        unpierced = system.resolve_final(
            battle.context,
            request,
            contributions=(reduction,),
            floating_damage=100.0,
        )
        self.assertAlmostEqual(unpierced.output_damage, 50.0)

        # 方案 A：50% 最终减伤乘数 + 50% 看破 -> 1 - 0.5 × 0.5 = 0.75。
        pierced = system.resolve_final(
            battle.context,
            request,
            contributions=(reduction,),
            floating_damage=100.0,
            pierce_rate=0.5,
        )
        self.assertAlmostEqual(pierced.output_damage, 75.0)

        # 最终受到伤害增加 1.2 不参与看破：1.2 × 0.75 = 0.9。
        incoming_increase = contribution(
            DamageModifierKind.FINAL_INCOMING_INCREASE, 1.2, "increase"
        )
        pierced_with_increase = system.resolve_final(
            battle.context,
            request,
            contributions=(incoming_increase, reduction),
            floating_damage=100.0,
            pierce_rate=0.5,
        )
        self.assertAlmostEqual(pierced_with_increase.output_damage, 90.0)

        # 没有最终受到伤害减少时，看破不改变最终受到伤害增加。
        increase_only = system.resolve_final(
            battle.context,
            request,
            contributions=(incoming_increase,),
            floating_damage=100.0,
            pierce_rate=0.5,
        )
        self.assertAlmostEqual(increase_only.output_damage, 120.0)

    def test_siege_is_countered_by_all_other_troops(self) -> None:
        neutral = _damage(
            _run(
                atk_stats={"troops": 200, "troop_type": "SHIELD"},
                def_stats={"troop_type": "SHIELD"},
            )
        )
        countered = _damage(
            _run(
                atk_stats={"troops": 200, "troop_type": "SHIELD"},
                def_stats={"troop_type": "SIEGE"},
            )
        )
        self.assertAlmostEqual(countered / neutral, 1.12, delta=0.02)

        reversed_battle = _damage(
            _run(
                atk_stats={"troops": 200, "troop_type": "SIEGE"},
                def_stats={"troop_type": "SHIELD"},
            )
        )
        self.assertAlmostEqual(reversed_battle / neutral, 0.88, delta=0.02)


class AdvancementFormulaTests(unittest.TestCase):
    def test_advancement_rate_matches_document(self) -> None:
        # 30 级及以下不生效；无进阶数据（0 星）也不生效
        self.assertEqual(DamageSystem._advancement_rate(30, 5), 0.0)
        self.assertEqual(DamageSystem._advancement_rate(50, 0), 0.0)
        # 50 级 5 进阶 → [2 + (50 − 30) / 20] × 5 / 100 = 0.15
        self.assertAlmostEqual(DamageSystem._advancement_rate(50, 5), 0.15)
        # 70 级 5 进阶 → [2 + (70 − 30) / 20] × 5 / 100 = 0.20
        self.assertAlmostEqual(DamageSystem._advancement_rate(70, 5), 0.20)

    def test_advancement_multipliers_use_level_and_stars(self) -> None:
        class _Stub:
            level = 50
            advancement_stars = 5

        stub = _Stub()
        self.assertAlmostEqual(
            DamageSystem._advancement_out_multiplier(stub), 1.15
        )
        self.assertAlmostEqual(
            DamageSystem._advancement_in_multiplier(stub), 0.85
        )


if __name__ == "__main__":
    unittest.main()
