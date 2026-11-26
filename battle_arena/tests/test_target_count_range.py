# -*- coding:utf-8 -*-
"""damage 动作目标数量随机（`target_count: [min, max]`）回归。

- 鹰视狼顾"对随机 1-2 名敌军谋略伤害"；
- 承天靖世"每回合结束对敌军 2-3 人谋略伤害"。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config
from battle_arena.data_store import load_data_libraries


def _general(name: str, **extra) -> dict:
    general = {
        "name": name,
        "position": "COMMANDER",
        "troops": 100000,
        "attack": 100,
        "defense": 100,
        "speed": 200,
        "intelligence": 100,
    }
    general.update(extra)
    return general


def _battle(*, max_rounds: int, team_a: list[dict], skill_library: dict, seed: int = 1):
    config = parse_config(
        {
            "max_rounds": max_rounds,
            "skill_library": skill_library,
            # 敌方 3 人：目标数量范围需要足够候选（乙/丙/丁）。
            "teams": [
                {"generals": team_a},
                {
                    "generals": [
                        _general("乙", speed=50),
                        _general("丙", position="DEPUTY_1", speed=40),
                        _general("丁", position="DEPUTY_2", speed=30),
                    ]
                },
            ],
        }
    )
    battle = build_battle(config, seed=seed)
    battle.run()
    return battle


def _dealt_targets_per_round(battle, skill_id: str) -> dict[int, set[str]]:
    rounds: dict[int, set[str]] = {}
    for event in battle.context.event_bus.history:
        if event.event_type.name != "DAMAGE_DEALT":
            continue
        payload = event.payload
        if payload.get("source_skill_id") != skill_id:
            continue
        target_id = event.target_id
        if target_id is None:
            continue
        rounds.setdefault(event.round_no, set()).add(target_id)
    return rounds


class TargetCountRangeTests(unittest.TestCase):
    def test_parse_range(self) -> None:
        from battle_arena.config import parse_damage_spec

        spec = parse_damage_spec(
            {
                "damage_type": "STRATEGY",
                "coefficient": 1.0,
                "target": "CHOOSE_N_RANDOM_ENEMIES",
                "target_count": [1, 2],
            },
            "$.probe",
        )
        self.assertEqual(spec.target_count, 1)
        self.assertEqual(spec.target_count_max, 2)

    def test_parse_plain_count_has_no_max(self) -> None:
        from battle_arena.config import parse_damage_spec

        spec = parse_damage_spec(
            {
                "damage_type": "STRATEGY",
                "coefficient": 1.0,
                "target": "CHOOSE_N_RANDOM_ENEMIES",
                "target_count": 3,
            },
            "$.probe",
        )
        self.assertEqual(spec.target_count, 3)
        self.assertIsNone(spec.target_count_max)

    def test_range_rejects_reversed_bounds(self) -> None:
        from battle_arena.config import ConfigError, parse_damage_spec

        with self.assertRaises(ConfigError):
            parse_damage_spec(
                {
                    "damage_type": "STRATEGY",
                    "coefficient": 1.0,
                    "target": "CHOOSE_N_RANDOM_ENEMIES",
                    "target_count": [3, 1],
                },
                "$.probe",
            )

    def test_range_rejected_in_skill_level_damages(self) -> None:
        from battle_arena.config import parse_config
        from battle_arena.custom_skills import CustomSkillError

        skill = {
            "id": "probe_range_main",
            "name": "主段范围探针",
            "type": "ACTIVE",
            "activation_chance": 1.0,
            "target": "CHOOSE_N_RANDOM_ENEMIES",
            "target_count": [1, 2],
            "damages": [{"damage_type": "STRATEGY", "coefficient": 1.0}],
        }
        config = parse_config(
            {
                "max_rounds": 1,
                "skill_library": {"probe_range_main": skill},
                "teams": [
                    {"generals": [_general("甲", skills=["probe_range_main"])]},
                    {"generals": [_general("乙")]},
                ],
            }
        )
        with self.assertRaises(CustomSkillError):
            build_battle(config, seed=1)

    def test_e2e_counts_vary_within_range(self) -> None:
        # 探针：每回合行动开始随机打 1-2 名敌军。
        skill = {
            "id": "probe_range_trigger",
            "name": "范围探针",
            "type": "COMMAND",
            "target": "SELF",
            "triggers": [
                {
                    "event": "SELF_ACTION_START",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "damage",
                            "damage_type": "STRATEGY",
                            "coefficient": 0.05,
                            "target": "CHOOSE_N_RANDOM_ENEMIES",
                            "target_count": [1, 2],
                        }
                    ],
                }
            ],
        }
        battle = _battle(
            max_rounds=6,
            team_a=[_general("甲", carried_skills=["probe_range_trigger"])],
            skill_library={"probe_range_trigger": skill},
            seed=3,
        )
        per_round = _dealt_targets_per_round(battle, "probe_range_trigger")
        self.assertEqual(len(per_round), 6)
        sizes = {len(targets) for targets in per_round.values()}
        self.assertTrue(sizes <= {1, 2}, sizes)
        self.assertEqual(sizes, {1, 2}, f"两种数量都应出现：{sizes}")


class OfficialSkillMigrationTests(unittest.TestCase):
    def test_ying_shi_hits_one_or_two_enemies(self) -> None:
        skill = load_data_libraries().skills["ying_shi_lang_gu"]
        battle = _battle(
            max_rounds=8,
            team_a=[_general("甲", carried_skills=["ying_shi_lang_gu"])],
            skill_library={"ying_shi_lang_gu": skill},
            seed=2,
        )
        per_round = _dealt_targets_per_round(battle, "ying_shi_lang_gu")
        self.assertTrue(per_round)
        for targets in per_round.values():
            self.assertIn(len(targets), (1, 2))

    def test_cheng_tian_hits_two_or_three_enemies(self) -> None:
        skill = load_data_libraries().skills["cheng_tian_jing_shi"]
        battle = _battle(
            max_rounds=6,
            team_a=[_general("甲", carried_skills=["cheng_tian_jing_shi"])],
            skill_library={"cheng_tian_jing_shi": skill},
            seed=1,
        )
        per_round = _dealt_targets_per_round(battle, "cheng_tian_jing_shi")
        self.assertTrue(per_round)
        sizes = {len(targets) for targets in per_round.values()}
        self.assertTrue(sizes <= {2, 3}, sizes)
        self.assertEqual(sizes, {2, 3}, f"两种数量都应出现：{sizes}")


if __name__ == "__main__":
    unittest.main()
