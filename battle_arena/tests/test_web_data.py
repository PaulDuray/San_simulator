# -*- coding:utf-8 -*-
"""网页端目录与请求转换测试。"""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from battle_arena.config import ConfigError, parse_config
from battle_arena.web_data import (
    DATA_DIR,
    attributes_at_level,
    build_battle_config,
    build_catalog,
    delete_portrait,
    library_payload,
    list_portraits,
    load_portrait_file,
    run_web_battle,
    save_portrait,
    update_general,
    update_general_config,
)


def battle_request(**overrides) -> dict:
    request = {
        "seed": 7,
        "max_rounds": 2,
        "teams": [
            {
                "generals": [
                    {"uid": "my_shield_commander", "troops": 3000},
                    {"uid": "my_shield_deputy", "troops": 2700},
                ]
            },
            {
                "generals": [
                    {"uid": "trial_cavalry_commander", "troops": 3000},
                    {"uid": "trial_bow_deputy", "troops": 2700},
                ]
            },
        ],
    }
    request.update(overrides)
    return request


class WebDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = build_catalog()

    def test_catalog_loads_normalized_data(self) -> None:
        self.assertGreaterEqual(len(self.catalog.generals), 55)
        self.assertGreaterEqual(len(self.catalog.skills), 68)
        self.assertEqual(len(self.catalog.bonds), 2)

        groups = {group["id"]: group for group in self.catalog.meta["groups"]}
        self.assertEqual(groups["main"]["label"], "三战")
        self.assertEqual(groups["test"]["label"], "测试")
        self.assertGreaterEqual(
            (groups["main"]["generals"], groups["main"]["skills"]),
            (11, 28),
        )
        self.assertEqual((groups["test"]["generals"], groups["test"]["skills"]), (44, 40))
        for general in self.catalog.generals:
            self.assertIn(general["group"], {"main", "test"})
            self.assertTrue(general["group_label"])
        for skill in self.catalog.skills:
            self.assertIn(skill["group"], {"main", "test"})
            self.assertTrue(skill["group_label"])

        general = self.catalog.generals_by_uid["my_shield_commander"]
        self.assertEqual(general["inherent_skill_uid"], "custom:my_command_guard")
        self.assertEqual(
            general["carried_skill_uids"],
            ["custom:test_troop_shield", "custom:test_formation_shield"],
        )
        sp_lv_bu = self.catalog.generals_by_uid["sp_lv_bu"]
        self.assertEqual(sp_lv_bu["name"], "SP吕布")
        self.assertEqual(sp_lv_bu["inherent_skill_uid"], "custom:yuan_men_she_ji")
        self.assertEqual(sp_lv_bu["group"], "main")
        self.assertEqual(
            self.catalog.skills_by_uid["custom:my_control"]["name"], "喝止"
        )
        self.assertEqual(
            self.catalog.skills_by_uid["custom:my_control"]["restriction_text"],
            None,
        )

    def test_library_payload_does_not_expose_definitions(self) -> None:
        payload = library_payload(self.catalog)
        self.assertGreaterEqual(len(payload["generals"]), 55)
        for skill in payload["skills"]:
            self.assertNotIn("definition", skill)
            self.assertIsInstance(skill["tags"], dict)
            self.assertTrue(skill["tag_list"])
        self.assertNotIn("presets", payload)

    def test_skill_config_supplies_description_and_tags(self) -> None:
        skill = self.catalog.skills_by_id["two_phase_strike"]
        self.assertIn("准备1回合", skill["description"])
        self.assertEqual(skill["tags"]["effect"], ["伤害", "控制"])
        self.assertEqual(skill["tags"]["damage_type"], ["兵刃"])
        self.assertEqual(skill["tags"]["target"], ["敌军"])
        self.assertEqual(skill["tags"]["scope"], ["全体"])
        self.assertEqual(skill["tags"]["control"], ["缴械"])
        self.assertIn("缴械", skill["tag_list"])

        heal = self.catalog.skills_by_id["my_active_heal"]
        self.assertEqual(heal["tags"]["buff"], ["兵力恢复"])
        self.assertIn("兵力恢复", heal["tag_list"])

        dot = self.catalog.skills_by_id["my_strategy_dot"]
        self.assertEqual(dot["tags"]["damage_state"], ["灼烧"])
        self.assertEqual(dot["tags"]["damage_type"], ["谋略"])

    def test_skill_config_is_optional_for_old_data(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "data"
            shutil.copytree(DATA_DIR, data_dir)
            (data_dir / "skill_config.json").unlink()
            catalog = build_catalog(data_dir)
            skill = catalog.skills_by_id["two_phase_strike"]
            self.assertIn("准备1回合", skill["description"])
            self.assertEqual(skill["tag_list"], [])
            self.assertEqual(set(skill["tags"]), {
                "effect", "damage_type", "damage_state", "target",
                "scope", "control", "buff", "debuff",
            })

    def test_build_config_uses_default_skills_and_active_bond(self) -> None:
        config, seed = build_battle_config(
            battle_request(), catalog=self.catalog
        )
        self.assertEqual(seed, 7)
        parsed = parse_config(config)
        self.assertEqual([len(team.generals) for team in parsed.teams], [2, 2])
        self.assertEqual([bond.bond_id for bond in parsed.bonds], ["自建双壁"])
        self.assertEqual(
            parsed.teams[0].generals[0].inherent_skill.skill_id,
            "my_command_guard",
        )
        self.assertEqual(
            [skill.skill_id for skill in parsed.teams[0].generals[0].carried_skills],
            ["test_troop_shield", "test_formation_shield"],
        )

    def test_explicit_carried_skill_uids_and_battle_run(self) -> None:
        request = battle_request()
        request["teams"][0]["generals"][0]["carried_skill_uids"] = [
            "custom:my_control",
            "custom:my_dispel",
        ]
        config, _ = build_battle_config(request, catalog=self.catalog)
        parsed = parse_config(config)
        self.assertEqual(
            [skill.skill_id for skill in parsed.teams[0].generals[0].carried_skills],
            ["my_control", "my_dispel"],
        )
        result = run_web_battle(request, catalog=self.catalog)
        self.assertTrue(result["ok"])
        self.assertEqual(result["result"]["rounds_completed"], 2)
        self.assertIn(result["result"]["winner_team_id"], {"A", "B", None})
        unit_stats = result["result"]["stats"]["units"]
        self.assertTrue(all("skills" in unit for unit in unit_stats.values()))
        self.assertTrue(
            any(unit["normal_attacks"] > 0 for unit in unit_stats.values())
        )

    def test_duplicate_skill_and_unknown_general_are_rejected(self) -> None:
        request = battle_request()
        request["teams"][0]["generals"][0]["carried_skill_uids"] = [
            "custom:my_command_guard"
        ]
        with self.assertRaisesRegex(ConfigError, "重复装备战法"):
            build_battle_config(request, catalog=self.catalog)

        request = battle_request()
        request["teams"][0]["generals"][0]["uid"] = "missing"
        with self.assertRaisesRegex(ConfigError, "未知武将"):
            build_battle_config(request, catalog=self.catalog)

    def test_inherent_skill_cannot_be_carried(self) -> None:
        request = battle_request()
        request["teams"][0]["generals"][0]["carried_skill_uids"] = [
            "custom:my_final_strike"
        ]
        with self.assertRaisesRegex(ConfigError, "不能携带武将的自带战法"):
            build_battle_config(request, catalog=self.catalog)

        # 默认携带数据同样受限：修正后的试炼·游骑副将只保留合法携带战法。
        request = battle_request()
        request["teams"][0]["generals"][1]["uid"] = (
            "custom_team_library__team1_2"
        )
        config, _ = build_battle_config(request, catalog=self.catalog)
        parsed = parse_config(config)
        self.assertEqual(
            [skill.skill_id for skill in parsed.teams[0].generals[1].carried_skills],
            ["my_active_heal"],
        )

    def test_empty_team_and_command_cost_are_rejected(self) -> None:
        request = battle_request()
        request["teams"][0]["generals"] = []
        with self.assertRaisesRegex(ConfigError, "1-3"):
            build_battle_config(request, catalog=self.catalog)

        request = battle_request()
        request["max_command_cost"] = 10
        request["teams"][0]["generals"] = [
            {"uid": "my_shield_commander"},
            {"uid": "my_shield_deputy"},
            {"uid": "my_spear_deputy"},
        ]
        with self.assertRaisesRegex(ConfigError, "御值合计"):
            build_battle_config(request, catalog=self.catalog)

    def test_unknown_skill_uid_is_rejected(self) -> None:
        request = battle_request()
        request["teams"][0]["generals"][0]["carried_skill_uids"] = [
            "unknown:20066"
        ]
        with self.assertRaisesRegex(ConfigError, "未知战法"):
            build_battle_config(request, catalog=self.catalog)

    def test_portrait_import_and_listing(self) -> None:
        # 1x1 白色 PNG（最小合法图片）。
        png_base64 = (
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNg"
            "YGBgAAAABQABh6FO1AAAAABJRU5ErkJggg=="
        )
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            shutil.copytree(DATA_DIR, data_dir, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("立绘"))
            catalog = build_catalog(data_dir)

            saved = save_portrait(
                {
                    "uid": "sp_ma_chao",
                    "kind": "原皮",
                    "data_base64": png_base64,
                },
                catalog=catalog,
            )
            self.assertEqual(saved["saved"], "SP马超.png")
            kinds = {item["kind"] for item in saved["portraits"]}
            self.assertEqual(kinds, {"原皮"})
            self.assertEqual(saved["general"]["image"], "/api/portrait?file=SP马超.png")

            save_portrait(
                {
                    "uid": "sp_ma_chao",
                    "kind": "典藏",
                    "data_base64": png_base64,
                },
                catalog=catalog,
            )
            save_portrait(
                {
                    "uid": "sp_ma_chao",
                    "kind": "皮肤",
                    "skin_name": "赤兔",
                    "data_base64": png_base64,
                },
                catalog=catalog,
            )
            listing = list_portraits("sp_ma_chao", catalog=catalog)
            self.assertEqual(len(listing["portraits"]), 3)
            self.assertEqual(
                [item["kind"] for item in listing["portraits"]],
                ["原皮", "典藏", "皮肤"],
            )

            data, content_type = load_portrait_file(
                "SP马超.png", data_dir=data_dir
            )
            self.assertTrue(data.startswith(b"\x89PNG"))
            self.assertEqual(content_type, "image/png")

            with self.assertRaisesRegex(ConfigError, "非法的立绘文件名"):
                load_portrait_file("../generals.json", data_dir=data_dir)

    def test_portrait_skin_name_is_required_and_sanitized(self) -> None:
        png_base64 = (
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNg"
            "YGBgAAAABQABh6FO1AAAAABJRU5ErkJggg=="
        )
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            shutil.copytree(DATA_DIR, data_dir, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("立绘"))
            catalog = build_catalog(data_dir)

            with self.assertRaisesRegex(ConfigError, "皮肤名称"):
                save_portrait(
                    {
                        "uid": "sp_ma_chao",
                        "kind": "皮肤",
                        "data_base64": png_base64,
                    },
                    catalog=catalog,
                )

            saved = save_portrait(
                {
                    "uid": "sp_ma_chao",
                    "kind": "皮肤",
                    "skin_name": 'a/b\\c:"d',
                    "data_base64": png_base64,
                },
                catalog=catalog,
            )
            # 每个非法字符各替换为一个下划线（: 与 " 相邻 → 两个下划线）。
            self.assertEqual(saved["saved"], "SP马超-a_b_c__d.png")

            with self.assertRaisesRegex(ConfigError, "只支持 PNG"):
                save_portrait(
                    {
                        "uid": "sp_ma_chao",
                        "kind": "原皮",
                        "data_base64": "bm90LWFuLWltYWdl",
                    },
                    catalog=catalog,
                )


    def test_portrait_delete_updates_listing_and_image(self) -> None:
        png_base64 = (
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNg"
            "YGBgAAAABQABh6FO1AAAAABJRU5ErkJggg=="
        )
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            shutil.copytree(DATA_DIR, data_dir, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("立绘"))
            catalog = build_catalog(data_dir)
            save_portrait(
                {"uid": "sp_ma_chao", "kind": "原皮", "data_base64": png_base64},
                catalog=catalog,
            )
            save_portrait(
                {"uid": "sp_ma_chao", "kind": "典藏", "data_base64": png_base64},
                catalog=catalog,
            )
            save_portrait(
                {
                    "uid": "sp_ma_chao",
                    "kind": "皮肤",
                    "skin_name": "赤兔",
                    "data_base64": png_base64,
                },
                catalog=catalog,
            )

            # 移除皮肤：列表减少，武将 image 不受影响。
            removed = delete_portrait(
                {"uid": "sp_ma_chao", "file": "SP马超-赤兔.png"},
                catalog=catalog,
            )
            self.assertEqual(removed["deleted"], "SP马超-赤兔.png")
            self.assertEqual(
                [item["file"] for item in removed["portraits"]],
                ["SP马超.png", "SP马超-典藏.png"],
            )
            # 非原皮移除时 general 保持 list_portraits 的武将名字符串。
            self.assertEqual(removed["general"], "SP马超")

            # 移除原皮：image 字段被清空（无其它原皮文件可指）。
            removed = delete_portrait(
                {"uid": "sp_ma_chao", "file": "SP马超.png"},
                catalog=catalog,
            )
            self.assertEqual(removed["deleted"], "SP马超.png")
            self.assertEqual(
                [item["kind"] for item in removed["portraits"]], ["典藏"]
            )
            self.assertIsNone(removed["general"]["image"])

            refreshed = build_catalog(data_dir)
            self.assertIsNone(
                refreshed.generals_by_uid["sp_ma_chao"].get("image")
            )

            with self.assertRaisesRegex(ConfigError, "立绘不存在"):
                delete_portrait(
                    {"uid": "sp_ma_chao", "file": "SP马超.png"},
                    catalog=catalog,
                )
            with self.assertRaisesRegex(ConfigError, "非法的立绘文件名"):
                delete_portrait(
                    {"uid": "sp_ma_chao", "file": "../generals.json"},
                    catalog=catalog,
                )
            # 先放一个不属于该武将的立绘文件，再验证归属校验。
            (data_dir / "立绘" / "别人-典藏.png").write_bytes(b"\x89PNG\r\n\x1a\n")
            with self.assertRaisesRegex(ConfigError, "不属于该武将"):
                delete_portrait(
                    {"uid": "sp_ma_chao", "file": "别人-典藏.png"},
                    catalog=catalog,
                )
            with self.assertRaisesRegex(ConfigError, "未知武将"):
                delete_portrait(
                    {"uid": "nobody", "file": "SP马超-典藏.png"},
                    catalog=catalog,
                )

    def test_portrait_delete_falls_back_to_other_original_image(self) -> None:
        png_base64 = (
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNg"
            "YGBgAAAABQABh6FO1AAAAABJRU5ErkJggg=="
        )
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            shutil.copytree(DATA_DIR, data_dir, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("立绘"))
            catalog = build_catalog(data_dir)
            save_portrait(
                {"uid": "sp_ma_chao", "kind": "原皮", "data_base64": png_base64},
                catalog=catalog,
            )
            # 直接放入另一扩展名的原皮文件（不走 save_portrait 的覆盖逻辑）。
            (data_dir / "立绘" / "SP马超.jpg").write_bytes(b"\xff\xd8\xffextra")

            removed = delete_portrait(
                {"uid": "sp_ma_chao", "file": "SP马超.png"},
                catalog=catalog,
            )
            self.assertEqual(removed["deleted"], "SP马超.png")
            self.assertEqual(
                removed["general"]["image"], "/api/portrait?file=SP马超.jpg"
            )
            self.assertEqual(
                [item["file"] for item in removed["portraits"]],
                ["SP马超.jpg"],
            )
        general = self.catalog.generals_by_uid["my_shield_commander"]
        level_one = attributes_at_level(general, 1)
        level_ten = attributes_at_level(general, 10)
        self.assertEqual(level_one["attack"], 112.2)
        self.assertEqual(level_ten["attack"], 132.0)
        self.assertIsNotNone(level_one["charisma"])
        self.assertIsNotNone(level_one["politics"])
        self.assertGreater(level_ten["charisma"], level_one["charisma"])
        self.assertGreater(level_ten["politics"], level_one["politics"])

        request = battle_request()
        request["teams"][0]["generals"][0]["level"] = 10
        config, _ = build_battle_config(request, catalog=self.catalog)
        parsed = parse_config(config)
        general_config = parsed.teams[0].generals[0]
        self.assertEqual(general_config.level, 10)
        self.assertEqual(general_config.attack, 132.0)
        self.assertEqual(general_config.defense, 102.0)

    def test_max_troops_is_10000(self) -> None:
        self.assertEqual(self.catalog.meta["max_troops"], 10000)
        request = battle_request()
        request["teams"][0]["generals"][0]["troops"] = 10001
        with self.assertRaisesRegex(ConfigError, "不能大于 10000"):
            build_battle_config(request, catalog=self.catalog)

    def test_update_general_persists_to_data_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "data"
            shutil.copytree(DATA_DIR, data_dir)
            catalog = build_catalog(data_dir)
            new_catalog, updated = update_general(
                {
                    "uid": "my_shield_commander",
                    "base_attributes": {
                        "attack": 100,
                        "defense": 80,
                        "speed": 60,
                        "intelligence": 70,
                        "charisma": 90,
                        "politics": 85,
                    },
                    "growth": {
                        "attack": 2.0,
                        "defense": 1.5,
                        "speed": 1.0,
                        "intelligence": 1.2,
                        "charisma": 0.9,
                        "politics": 0.8,
                    },
                    "aptitudes": {
                        "SHIELD": "S",
                        "CAVALRY": "A",
                        "SPEAR": "B",
                        "BOW": "C",
                        "SIEGE": "C",
                    },
                    "faction": "测试阵营",
                },
                catalog=catalog,
            )
            self.assertEqual(updated["base_attributes"]["attack"], 100.0)
            self.assertEqual(updated["growth"]["attack"], 2.0)
            self.assertEqual(updated["faction"], "测试阵营")
            self.assertEqual(updated["attack"], 198.0)
            self.assertEqual(
                new_catalog.generals_by_uid["my_shield_commander"]["attack"],
                198.0,
            )

            saved = json.loads(
                (data_dir / "test_generals.json").read_text(encoding="utf-8")
            )
            entry = saved["general_library"]["my_shield_commander"]
            self.assertEqual(entry["base_attributes"]["intelligence"], 70.0)
            self.assertEqual(entry["base_attributes"]["charisma"], 90.0)
            self.assertEqual(entry["growth"]["politics"], 0.8)
            self.assertEqual(entry["growth"]["speed"], 1.0)
            self.assertEqual(entry["faction"], "测试阵营")


    def test_update_general_config_persists_progression(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "data"
            shutil.copytree(DATA_DIR, data_dir)
            catalog = build_catalog(data_dir)
            catalog, reset = update_general_config(
                {"uid": "sp_ma_chao", "reset": True},
                catalog=catalog,
            )
            self.assertEqual(reset["level"], 1)
            self.assertEqual(reset["advancement"], 0)
            self.assertEqual(reset["free_points_total"], 0)
            catalog, updated = update_general_config(
                {
                    "uid": "sp_ma_chao",
                    "level": 10,
                    "advancement": 1,
                    "allocated_attributes": {"attack": 20},
                },
                catalog=catalog,
            )
            self.assertEqual(updated["level"], 10)
            self.assertEqual(updated["advancement"], 1)
            self.assertEqual(updated["free_points_total"], 20)
            self.assertEqual(updated["available_free_points"], 0)
            self.assertEqual(updated["total_attributes"]["attack"], 160.7)
            self.assertIs(
                catalog.generals_by_uid["sp_ma_chao"],
                updated,
            )

            saved = json.loads(
                (data_dir / "general_config.json").read_text(encoding="utf-8")
            )
            entry = saved["general_configs"]["sp_ma_chao"]
            self.assertEqual(entry["level"], 10)
            self.assertEqual(entry["advancement"], 1)
            self.assertEqual(entry["allocated_attributes"]["attack"], 20)

    def test_update_general_config_reset_clears_progression(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "data"
            shutil.copytree(DATA_DIR, data_dir)
            catalog = build_catalog(data_dir)
            catalog, _ = update_general_config(
                {"uid": "sp_ma_chao", "reset": True},
                catalog=catalog,
            )
            catalog, progressed = update_general_config(
                {
                    "uid": "sp_ma_chao",
                    "level": 10,
                    "advancement": 1,
                    "allocated_attributes": {"intelligence": 20},
                },
                catalog=catalog,
            )
            self.assertEqual(progressed["free_points_spent"], 20)

            catalog, reset = update_general_config(
                {"uid": "sp_ma_chao", "reset": True},
                catalog=catalog,
            )
            self.assertEqual(reset["level"], 1)
            self.assertEqual(reset["advancement"], 0)
            self.assertEqual(reset["free_points_total"], 0)
            self.assertEqual(reset["free_points_spent"], 0)
            self.assertEqual(reset["available_free_points"], 0)
            self.assertEqual(
                reset["allocated_attributes"],
                {key: 0 for key in reset["allocated_attributes"]},
            )
            self.assertEqual(reset["total_attributes"]["intelligence"], 37.1)

    def test_update_general_config_rejects_decreases(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "data"
            shutil.copytree(DATA_DIR, data_dir)
            catalog = build_catalog(data_dir)
            with self.assertRaisesRegex(ConfigError, "等级只能增加"):
                update_general_config(
                    {"uid": "sp_ma_chao", "level": 49},
                    catalog=catalog,
                )
            catalog, _ = update_general_config(
                {"uid": "sp_ma_chao", "reset": True},
                catalog=catalog,
            )
            catalog, _ = update_general_config(
                {"uid": "sp_ma_chao", "level": 10, "advancement": 2},
                catalog=catalog,
            )
            with self.assertRaisesRegex(ConfigError, "等级只能增加"):
                update_general_config(
                    {"uid": "sp_ma_chao", "level": 9},
                    catalog=catalog,
                )
            with self.assertRaisesRegex(ConfigError, "进阶数只能增加"):
                update_general_config(
                    {"uid": "sp_ma_chao", "advancement": 1},
                    catalog=catalog,
                )

    def test_update_general_config_rejects_over_allocation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "data"
            shutil.copytree(DATA_DIR, data_dir)
            catalog = build_catalog(data_dir)
            catalog, _ = update_general_config(
                {"uid": "sp_ma_chao", "reset": True},
                catalog=catalog,
            )
            with self.assertRaisesRegex(ConfigError, "超过当前可用上限"):
                update_general_config(
                    {
                        "uid": "sp_ma_chao",
                        "level": 10,
                        "advancement": 0,
                        "allocated_attributes": {"attack": 11},
                    },
                    catalog=catalog,
                )


if __name__ == "__main__":
    unittest.main()
