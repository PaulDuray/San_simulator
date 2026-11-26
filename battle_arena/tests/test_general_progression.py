# -*- coding:utf-8 -*-
"""武将等级、星级、进阶与自由属性点的规则测试。"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.general_progression import (
    GENERAL_CONFIG_FILE,
    available_free_points,
    coerce_bool,
    level_free_points,
    merge_general_config,
    total_free_points,
)


class GeneralProgressionTests(unittest.TestCase):
    def test_level_free_points_start_at_level_ten(self) -> None:
        self.assertEqual(level_free_points(1), 0)
        self.assertEqual(level_free_points(9), 0)
        self.assertEqual(level_free_points(10), 10)
        self.assertEqual(level_free_points(20), 20)
        self.assertEqual(level_free_points(50), 50)

    def test_advancement_adds_ten_points(self) -> None:
        self.assertEqual(total_free_points(50, 0), 50)
        self.assertEqual(total_free_points(50, 3), 80)
        self.assertEqual(
            available_free_points(50, 3, {"attack": 20}),
            60,
        )

    def test_skin_flags_add_ten_points_each(self) -> None:
        self.assertEqual(total_free_points(50, 0), 50)
        self.assertEqual(
            total_free_points(50, 0, collection_skin=True),
            60,
        )
        self.assertEqual(
            total_free_points(
                50, 3, collection_skin=True, dynamic_skin=True
            ),
            100,
        )
        self.assertEqual(
            available_free_points(
                50,
                3,
                {"attack": 30},
                collection_skin=True,
                dynamic_skin=True,
            ),
            70,
        )

    def test_coerce_bool_only_accepts_bool_and_true_false(self) -> None:
        self.assertTrue(coerce_bool(True))
        self.assertFalse(coerce_bool(False))
        self.assertTrue(coerce_bool("true"))
        self.assertTrue(coerce_bool("TRUE"))
        self.assertFalse(coerce_bool("false"))
        self.assertFalse(coerce_bool("是"))
        self.assertFalse(coerce_bool(None))
        self.assertFalse(coerce_bool(1))

    def test_general_config_merges_total_attributes(self) -> None:
        general = {
            "name": "测试",
            "star": 5,
            "base_attributes": {
                "attack": 100,
                "defense": 90,
                "speed": 80,
                "intelligence": 70,
                "charisma": 60,
                "politics": 50,
            },
            "growth": {
                "attack": 2,
                "defense": 1,
                "speed": 1,
                "intelligence": 1,
                "charisma": 1,
                "politics": 1,
            },
        }
        merged = merge_general_config(
            general,
            {
                "level": 50,
                "advancement": 2,
                "allocated_attributes": {"attack": 10},
                "troop_type": "SPEAR",
            },
        )
        self.assertEqual(merged["star"], 5)
        self.assertEqual(merged["advancement"], 2)
        self.assertEqual(merged["total_attributes"]["attack"], 208.0)
        self.assertEqual(merged["free_points_total"], 70)
        self.assertEqual(merged["available_free_points"], 60)
        self.assertEqual(merged["troop_type"], "SPEAR")

    def test_merge_general_config_exposes_skin_flags(self) -> None:
        general = {
            "name": "测试",
            "star": 5,
            "base_attributes": {
                "attack": 100,
                "defense": 90,
                "speed": 80,
                "intelligence": 70,
                "charisma": 60,
                "politics": 50,
            },
            "growth": {
                "attack": 2,
                "defense": 1,
                "speed": 1,
                "intelligence": 1,
                "charisma": 1,
                "politics": 1,
            },
        }
        merged = merge_general_config(
            general,
            {
                "level": 50,
                "collection_skin": True,
                "dynamic_skin": True,
            },
        )
        self.assertTrue(merged["collection_skin"])
        self.assertTrue(merged["dynamic_skin"])
        self.assertEqual(merged["free_points_total"], 70)
        merged_off = merge_general_config(general, {"level": 50})
        self.assertFalse(merged_off["collection_skin"])
        self.assertFalse(merged_off["dynamic_skin"])
        self.assertEqual(merged_off["free_points_total"], 50)
        self.assertEqual(GENERAL_CONFIG_FILE, "general_config.json")

    def test_battle_receives_advancement_count(self) -> None:
        battle = build_battle(
            {
                "max_rounds": 1,
                "teams": [
                    {
                        "generals": [
                            {
                                "name": "甲",
                                "position": "COMMANDER",
                                "troops": 1000,
                                "attack": 100,
                                "defense": 100,
                                "speed": 100,
                                "intelligence": 100,
                                "star": 5,
                                "advancement": 3,
                            }
                        ]
                    },
                    {
                        "generals": [
                            {
                                "name": "乙",
                                "position": "COMMANDER",
                                "troops": 1000,
                                "attack": 100,
                                "defense": 100,
                                "speed": 100,
                                "intelligence": 100,
                            }
                        ]
                    },
                ],
            },
            seed=1,
        )
        self.assertEqual(battle.context.units["A1"].advancement_stars, 3)


if __name__ == "__main__":
    unittest.main()
