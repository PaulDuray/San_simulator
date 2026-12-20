# -*- coding:utf-8 -*-
"""目标扩展、内政属性与属性影响（scaling）的测试。"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import (
    AttributeScaling,
    ConfigError,
    parse_attribute_scaling,
    parse_config,
)
from battle_arena.custom_skills import build_skill_plan
from battle_arena.state_effect_gate import ARENA_EFFECT_CHANCES_KEY
from battle_arena.targeting import parse_arena_target, select_targets


def general(name, position, **overrides):
    base = {
        "name": name,
        "position": position,
        "troops": 1000,
        "attack": 200,
        "defense": 100,
        "speed": 100,
        "intelligence": 100,
    }
    base.update(overrides)
    return base


def tactical_config(skill: dict | None = None) -> dict:
    return {
        "max_rounds": 1,
        "teams": [
            {"generals": [general("甲", "COMMANDER", skills=[skill] if skill else [])]},
            {
                "generals": [
                    general(
                        "乙",
                        "COMMANDER",
                        defense=200,
                        intelligence=80,
                        troops=900,
                        troop_type="CAVALRY",
                        aptitudes={"CAVALRY": "S"},
                    ),
                    general(
                        "丙",
                        "DEPUTY_1",
                        defense=120,
                        intelligence=120,
                        troops=700,
                        troop_type="CAVALRY",
                        aptitudes={"CAVALRY": "A"},
                    ),
                    general(
                        "丁",
                        "DEPUTY_2",
                        defense=60,
                        intelligence=160,
                        troops=500,
                        troop_type="CAVALRY",
                        aptitudes={"CAVALRY": "B"},
                    ),
                ]
            },
        ],
    }


def battle_for(skill: dict | None = None, *, seed: int = 1):
    return build_battle(tactical_config(skill), seed=seed)


def selected_id(skill_target: str, *, seed: int = 1) -> str:
    battle = battle_for(seed=seed)
    actor = battle.context.get_unit("A1")
    spec = parse_arena_target(skill_target)
    assert spec is not None
    selected = select_targets(battle.context, actor, spec)
    return selected[0].unit_id if selected else ""


def success_skill(**overrides) -> dict:
    skill = {
        "id": "tactic",
        "type": "ACTIVE",
        "activation_chance": 1.0,
        "target": "SINGLE_DETERMINISTIC_ENEMY",
        "damage": {"type": "WEAPON", "coefficient": 1.0},
    }
    skill.update(overrides)
    return skill


class TargetExtensionTests(unittest.TestCase):
    def test_all_single_modes_map_to_fixed_all_with_arena_spec(self) -> None:
        for name, engine_name in (
            ("ALL_SINGLE_ENEMY", "FIXED_ALL_ENEMIES"),
            ("ALL_SINGLE_ALLY", "FIXED_ALL_ALLIES"),
            ("ALL_SINGLE_TEAM", "FIXED_ALL_TEAM"),
        ):
            raw = tactical_config(
                {
                    "id": "aoe",
                    "type": "ACTIVE",
                    "target": name,
                    "apply_states": [{"state_id": "disarm", "chance": 0.5}],
                }
            )
            skill = parse_config(raw).teams[0].generals[0].skills[0]
            # v4.81：简写条目翻译成 group 动作（lowered_actions），
            # 目标名原样保留（ALL_SINGLE_* 由 arena 目标层展开为全体）。
            plan = build_skill_plan(skill)
            group = plan.lowered_actions[0]
            self.assertEqual(group.target_mode, name)
            spec = parse_arena_target(name)
            self.assertIsNotNone(spec)
            self.assertTrue(spec.selects_all)

    def test_selects_lowest_defense_enemy(self) -> None:
        self.assertEqual(selected_id("SINGLE_LOWEST_DEFENSE_ENEMY"), "B3")

    def test_target_criterion_aliases(self) -> None:
        spec = parse_arena_target("SINGLE_LOWEST_COMMAND_ENEMY")
        self.assertIsNotNone(spec)
        self.assertEqual(spec.criterion, "DEFENSE")
        plural = parse_arena_target("SINGLE_LOWEST_DEFENSE_ENEMIES")
        self.assertIsNotNone(plural)
        self.assertEqual(plural.side, "ENEMY")

    def test_selects_highest_intelligence_team(self) -> None:
        self.assertEqual(selected_id("SINGLE_HIGHEST_INTELLIGENCE_TEAM"), "A1")

    def test_selects_highest_troops_enemy(self) -> None:
        self.assertEqual(selected_id("SINGLE_HIGHEST_TROOPS_ENEMY"), "B1")

    def test_selects_lowest_aptitude_enemy(self) -> None:
        self.assertEqual(selected_id("SINGLE_LOWEST_APTITUDE_ENEMY"), "B3")

    def test_selects_highest_combat_total_enemy(self) -> None:
        self.assertEqual(
            selected_id("SINGLE_HIGHEST_COMBAT_TOTAL_ENEMY"), "B1"
        )

    def test_selects_by_charisma_and_politics(self) -> None:
        raw = tactical_config()
        for index, value in enumerate((50, 180, 90)):
            raw["teams"][1]["generals"][index]["charisma"] = value
            raw["teams"][1]["generals"][index]["politics"] = 200 - value
        battle = build_battle(raw, seed=1)
        actor = battle.context.get_unit("A1")
        charisma = parse_arena_target("SINGLE_HIGHEST_CHARISMA_ENEMY")
        politics = parse_arena_target("SINGLE_HIGHEST_POLITICS_ENEMY")
        assert charisma is not None and politics is not None
        self.assertEqual(
            select_targets(battle.context, actor, charisma)[0].unit_id, "B2"
        )
        self.assertEqual(
            select_targets(battle.context, actor, politics)[0].unit_id, "B1"
        )

    def test_ties_are_broken_by_random_choice(self) -> None:
        raw = tactical_config()
        raw["teams"][1]["generals"][1]["defense"] = 60
        raw["teams"][1]["generals"][2]["defense"] = 60
        battle = build_battle(raw, seed=1)
        actor = battle.context.get_unit("A1")
        spec = parse_arena_target("SINGLE_LOWEST_DEFENSE_ENEMY")
        assert spec is not None

        class LastChoice:
            def choice(self, values):
                return values[-1]

        battle.context.random = LastChoice()
        selected = select_targets(battle.context, actor, spec)
        self.assertEqual(selected[0].unit_id, "B3")

    def test_all_single_enemy_rolls_state_chance_per_target(self) -> None:
        skill = {
            "id": "aoe",
            "type": "ACTIVE",
            "activation_chance": 1.0,
            "target": "ALL_SINGLE_ENEMY",
            "apply_states": [
                {"state_id": "disarm", "chance": 0.5, "expires_round": 2}
            ],
        }
        battle = battle_for(skill)
        values = iter([0.9, 0.1, 0.9])
        battle.context.random.chance = lambda probability: next(values) < probability
        battle.run()
        applied = [
            event.payload.get("owner_id")
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("source_skill_id") == "aoe"
            and event.payload.get("state_id") == "disarm"
        ]
        # 三个目标各掷一次：B1 失败、B2 成功、B3 失败。
        self.assertEqual(applied, ["B2"])

    def test_all_single_team_includes_self(self) -> None:
        battle = battle_for()
        actor = battle.context.get_unit("A1")
        spec = parse_arena_target("ALL_SINGLE_TEAM")
        assert spec is not None
        self.assertEqual(
            [unit.unit_id for unit in select_targets(battle.context, actor, spec)],
            ["A1"],
        )


class AttributeExtensionTests(unittest.TestCase):
    def test_scaling_formula_uses_attribute_plus_a_over_b_times_c(self) -> None:
        scaling = AttributeScaling(
            attribute="INTELLIGENCE", a=50, b=50, c=1
        )
        self.assertAlmostEqual(scaling.factor(100), 3.0)
        self.assertAlmostEqual(scaling.factor(50), 2.0)

    def test_scaling_a_keeps_decimals_and_can_be_negative(self) -> None:
        # 2026-11-17：a 支持小数，不再向上取整。
        self.assertEqual(
            AttributeScaling(attribute="INTELLIGENCE", a=1.2, b=10).a, 1.2
        )
        self.assertEqual(
            AttributeScaling(attribute="INTELLIGENCE", a=-1.2, b=10).a, -1.2
        )
        self.assertEqual(
            AttributeScaling(attribute="INTELLIGENCE", a=-5, b=10).factor(3),
            0.0,
        )

    def test_scaling_rejects_invalid_b_and_allows_c0(self) -> None:
        with self.assertRaises(ValueError):
            AttributeScaling(attribute="INTELLIGENCE", a=1, b=0)
        with self.assertRaises(ValueError):
            AttributeScaling(attribute="INTELLIGENCE", a=1, b=-1)
        # c=0 合法（2026-12-20 用户口径）：该 scaling 不生效（不缩放直接
        # 读原始值），构造器放行；求值语义见 tests/test_scaling_c0.py。
        scaling = AttributeScaling(attribute="INTELLIGENCE", a=1, b=10, c=0)
        self.assertEqual(scaling.c, 0.0)

    def test_scaling_parser_accepts_case_insensitive_a_b_c(self) -> None:
        scaling = parse_attribute_scaling(
            {"attribute": "INT", "A": 1.2, "B": 10, "C": 2}, "$.scaling"
        )
        assert scaling is not None
        self.assertEqual(scaling.attribute, "INTELLIGENCE")
        self.assertEqual(scaling.a, 1.2)
        self.assertEqual(scaling.b, 10.0)
        self.assertEqual(scaling.c, 2.0)
        self.assertAlmostEqual(scaling.factor(8), 1.84)

    def test_scaling_parser_requires_a_and_b(self) -> None:
        with self.assertRaisesRegex(ConfigError, r"\.a: 必填"):
            parse_attribute_scaling({"attribute": "INTELLIGENCE"}, "$.scaling")
        with self.assertRaisesRegex(ConfigError, r"\.b: 必填"):
            parse_attribute_scaling(
                {"attribute": "INTELLIGENCE", "a": 1}, "$.scaling"
            )

    def test_scaling_parser_rejects_legacy_fields(self) -> None:
        with self.assertRaisesRegex(ConfigError, "coefficient/reference"):
            parse_attribute_scaling(
                {
                    "attribute": "INTELLIGENCE",
                    "coefficient": 0.2,
                    "reference": 100,
                },
                "$.scaling",
            )

    def test_scaling_parser_c_defaults_to_one_and_rejects_invalid_b(self) -> None:
        scaling = parse_attribute_scaling(
            {"attribute": "INTELLIGENCE", "a": 0, "b": 50}, "$.scaling"
        )
        assert scaling is not None
        self.assertEqual(scaling.c, 1.0)
        with self.assertRaisesRegex(ConfigError, r"\.b: 必须大于 0"):
            parse_attribute_scaling(
                {"attribute": "INTELLIGENCE", "a": 0, "b": 0}, "$.scaling"
            )
        with self.assertRaisesRegex(ConfigError, r"\.b: 必须大于 0"):
            parse_attribute_scaling(
                {"attribute": "INTELLIGENCE", "a": 0, "b": -1}, "$.scaling"
            )
        # c=0 合法（2026-12-20 用户口径）：该 scaling 不生效（不缩放直接
        # 读原始值），解析层放行、语义见 tests/test_scaling_c0.py。
        scaling_c0 = parse_attribute_scaling(
            {"attribute": "INTELLIGENCE", "a": 0, "b": 50, "c": 0},
            "$.scaling",
        )
        assert scaling_c0 is not None
        self.assertEqual(scaling_c0.c, 0.0)

    def test_charisma_and_politics_parse(self) -> None:
        raw = tactical_config()
        raw["teams"][0]["generals"][0]["charisma"] = 123
        raw["teams"][0]["generals"][0]["politics"] = 88
        parsed = parse_config(raw)
        self.assertEqual(parsed.teams[0].generals[0].charisma, 123.0)
        self.assertEqual(parsed.teams[0].generals[0].politics, 88.0)

    def test_state_magnitude_output_scaling_is_retired(self) -> None:
        # v4.81：状态条目的旧通道 output_scaling 退役（解析期报错）；
        # 幅度缩放写 rate_scaling（行为见 test_native_state_rate_scaling）。
        skill = success_skill(
            damage=None,
            apply_states=[
                {
                    "state_id": "arena_outgoing_up",
                    "rate": 0.2,
                    "expires_round": 2,
                    "output_scaling": {
                        "attribute": "INTELLIGENCE",
                        "a": 0,
                        "b": 100,
                        "c": 1,
                    },
                }
            ],
        )
        raw = tactical_config(skill)
        with self.assertRaisesRegex(ConfigError, "旧通道 scaling / output_scaling"):
            parse_config(raw)

    def test_passive_damage_scales_when_resolved_in_pre_battle(self) -> None:
        skill = {
            "id": "passive_damage",
            "type": "PASSIVE",
            "target": "SELF",
            "damage": {
                "type": "WEAPON",
                "coefficient": 1.0,
                "scaling": {
                    "attribute": "INTELLIGENCE",
                    "a": 100,
                    "b": 100,
                    "c": 1,
                },
            },
        }
        raw = tactical_config(skill)
        raw["teams"][0]["generals"][0]["intelligence"] = 100
        battle = build_battle(raw, seed=1)
        battle.run()
        # v4.81：缩放在动作执行器结算时按实时属性求值——从伤害事件读系数。
        hits = [
            event for event in battle.context.event_bus.history
            if event.event_type.name == "DAMAGE_DEALT"
            and event.payload.get("source_skill_id") == "passive_damage"
        ]
        self.assertTrue(hits)
        self.assertAlmostEqual(hits[0].payload.get("coefficient"), 2.0)

    def test_passive_apply_chance_is_scaled_when_state_is_applied(self) -> None:
        skill = {
            "id": "passive_scaled",
            "type": "PASSIVE",
            "target": "SELF",
            "apply_states": [
                {
                    "state_id": "arena_outgoing_up",
                    "rate": 0.2,
                    "chance": 0.5,
                    "expires_round": 2,
                    "chance_scaling": {
                        "attribute": "INTELLIGENCE",
                        "a": 0,
                        "b": 100,
                        "c": 1,
                    },
                }
            ],
        }
        raw = tactical_config(skill)
        raw["teams"][0]["generals"][0]["intelligence"] = 150
        battle = build_battle(raw, seed=1)
        rolled: list[float] = []
        original_chance = battle.context.random.chance

        def recording_chance(prob):
            rolled.append(float(prob))
            return original_chance(prob)

        battle.context.random.chance = recording_chance
        battle.run()
        # v4.81：施加概率在动作执行器按实时属性求值（0.5 × 150/100 = 0.75）。
        self.assertIn(0.75, rolled)

    def test_skill_level_scaling_fills_effect_defaults(self) -> None:
        raw = tactical_config(
            {
                "id": "skill_scaled",
                "type": "ACTIVE",
                "target": "SINGLE_DETERMINISTIC_ENEMY",
                "scaling": {
                    "attribute": "INTELLIGENCE",
                    "a": 10,
                    "b": 100,
                    "c": 1,
                },
                "damage": {"type": "WEAPON", "coefficient": 1.0},
                "apply_states": [
                    {"state_id": "disarm", "chance": 0.5, "expires_round": 2}
                ],
            }
        )
        skill = parse_config(raw).teams[0].generals[0].skills[0]
        # v4.81：战法级 scaling 只填伤害条目（状态旧通道退役）。
        self.assertIsNotNone(skill.damages[0].scaling)
        self.assertIsNone(skill.states[0].scaling)

    def test_damage_scaling_multiplies_coefficient(self) -> None:
        raw = tactical_config()
        raw["teams"][0]["generals"][0]["intelligence"] = 200
        raw["teams"][0]["generals"][0]["skills"] = [
            success_skill(
                damage={
                    "type": "WEAPON",
                    "coefficient": 1.0,
                    "scaling": {
                        "attribute": "INTELLIGENCE",
                        "a": 0,
                        "b": 100,
                        "c": 1,
                    },
                }
            )
        ]
        battle = build_battle(raw, seed=1)
        battle.run()
        hits = [
            event for event in battle.context.event_bus.history
            if event.event_type.name == "DAMAGE_DEALT"
            and event.payload.get("source_skill_id") == "tactic"
        ]
        self.assertTrue(hits)
        self.assertAlmostEqual(hits[0].payload.get("coefficient"), 2.0)

    def test_state_chance_scaling_is_applied(self) -> None:
        skill = success_skill(
            damage=None,
            apply_states=[
                {
                    "state_id": "disarm",
                    "chance": 0.5,
                    "expires_round": 2,
                    "chance_scaling": {
                        "attribute": "INTELLIGENCE",
                        "a": 100,
                        "b": 100,
                        "c": 1,
                    },
                }
            ],
        )
        raw = tactical_config(skill)
        raw["teams"][0]["generals"][0]["intelligence"] = 100
        battle = build_battle(raw, seed=1)
        rolled: list[float] = []
        original_chance = battle.context.random.chance

        def recording_chance(prob):
            rolled.append(float(prob))
            return original_chance(prob)

        battle.context.random.chance = recording_chance
        battle.run()
        # 0.5 × (100+100)/100 = 1.0 → 夹到 1 后不掷骰、必然施加。
        self.assertNotIn(0.5, rolled)
        self.assertTrue(
            any(
                event.event_type.name == "STATE_APPLIED"
                and event.payload.get("state_id") == "disarm"
                for event in battle.context.event_bus.history
            )
        )

    def test_native_effect_chance_scaling_is_frozen_into_params(self) -> None:
        skill = success_skill(
            damage=None,
            apply_states=[
                {
                    "state_id": "disarm",
                    "chance": 1.0,
                    "effect_chance": 0.5,
                    "expires_round": 2,
                    "effect_chance_scaling": {
                        "attribute": "INTELLIGENCE",
                        "a": 0,
                        "b": 100,
                        "c": 1,
                    },
                }
            ],
        )
        raw = tactical_config(skill)
        raw["teams"][0]["generals"][0]["intelligence"] = 150
        battle = build_battle(raw, seed=1)
        battle.run()
        # v4.81：effect_chance 缩放族在施加时冻结进原生参数（单次掷骰）。
        applied = [
            event for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("state_id") == "disarm"
        ]
        self.assertTrue(applied)
        params = applied[0].payload.get("runtime_params")
        block = (params.get("block_probability") if isinstance(params, dict)
                 else getattr(params, "block_probability", None))
        self.assertAlmostEqual(float(block), 0.75)

    def test_generic_effect_chance_is_registered_with_scaled_value(self) -> None:
        skill = success_skill(
            damage=None,
            apply_states=[
                {
                    "state_id": "weakness",
                    "chance": 1.0,
                    "effect_chance": 0.5,
                    "expires_round": 2,
                    "effect_chance_scaling": {
                        "attribute": "INTELLIGENCE",
                        "a": -50,
                        "b": 100,
                        "c": 1,
                    },
                }
            ],
        )
        raw = tactical_config(skill)
        raw["teams"][0]["generals"][0]["intelligence"] = 100
        battle = build_battle(raw, seed=1)
        battle.run()
        self.assertTrue(
            any(
                event.event_type.name == "STATE_APPLIED"
                and event.payload.get("state_id") == "weakness"
                for event in battle.context.event_bus.history
            )
        )
        values = list(
            (battle.context.metadata.get(ARENA_EFFECT_CHANCES_KEY) or {}).values()
        )
        self.assertEqual(values, [0.25])

    def test_dot_output_scaling_is_rejected(self) -> None:
        # v4.80：持续伤害系数不再支持属性缩放（原生走旧通道、动作只认 scaling
        # 且两者结果不一致；2026-12-04 用户确认两条路径一并移除）。
        skill = success_skill(
            damage=None,
            apply_states=[
                {
                    "state_id": "burn",
                    "chance": 1.0,
                    "expires_round": 2,
                    "continuous_damage_coefficient": 1.0,
                    "output_scaling": {
                        "attribute": "INTELLIGENCE",
                        "a": 0,
                        "b": 50,
                        "c": 1,
                    },
                }
            ],
        )
        raw = tactical_config(skill)
        with self.assertRaisesRegex(ConfigError, "旧通道 scaling / output_scaling"):
            parse_config(raw)


if __name__ == "__main__":
    unittest.main()


