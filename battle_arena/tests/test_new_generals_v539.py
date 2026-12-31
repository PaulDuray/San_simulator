# -*- coding: utf-8 -*-
"""v5.39 P4 新武将：刘秀（liu_xiu）+ ST曹彰（st_cao_zhang）。

属性与战法描述逐字照抄用户原文（2026-12-28）：
- 刘秀：汉，统御 7；骑S 盾A 弓A 枪S 器械A；武力89 智力95 统率80 速度92
  政治90 魅力90；成长 1.80/2.35/1.87/1.38/1.88/1.66；自带大陨石术。
- ST曹彰：魏，统御 6；骑S 盾B 弓S 枪A 器械C；武力98 智力65 统率91
  速度96 政治58 魅力50；成长 2.16/0.65/1.87/1.68/0.50/0.43；
  自带五兵之烈。

分组（用户裁决）：刘秀、ST曹彰均归「自定义」组（自带战法随武将分组），
条目形状照率土批次样板（不写 carried_skills / name_duplicate_count /
collection_available 等）。v5.40：刘秀 / 大陨石术改归自定义组
（用户 2026-12-29 裁决）。

general_data.json 是用户本地文件（.gitignore）：测试只断言「条目存在时
形状正确」，合并视图（load_general_configs 兜底）始终可用。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def _load(name: str) -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


EXPECTED_GENERALS = {
    "liu_xiu": {
        "name": "刘秀",
        "faction": "汉",
        "cost": 7,
        "aptitudes": {"CAVALRY": "S", "SHIELD": "A", "BOW": "A",
                      "SPEAR": "S", "SIEGE": "A"},
        "base": {"attack": 89.0, "defense": 80.0, "speed": 92.0,
                 "intelligence": 95.0, "charisma": 90.0, "politics": 90.0},
        "growth": {"attack": 1.8, "defense": 1.87, "speed": 1.38,
                   "intelligence": 2.35, "charisma": 1.66, "politics": 1.88},
        "inherent_skill": "da_yun_shi_shu",
    },
    "st_cao_zhang": {
        "name": "ST曹彰",
        "faction": "魏",
        "cost": 6,
        "aptitudes": {"CAVALRY": "S", "SHIELD": "B", "BOW": "S",
                      "SPEAR": "A", "SIEGE": "C"},
        "base": {"attack": 98.0, "defense": 91.0, "speed": 96.0,
                 "intelligence": 65.0, "charisma": 50.0, "politics": 58.0},
        "growth": {"attack": 2.16, "defense": 1.87, "speed": 1.68,
                   "intelligence": 0.65, "charisma": 0.43, "politics": 0.5},
        "inherent_skill": "st_wu_bing_zhi_lie",
    },
}


class NewGeneralsLibraryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.generals = _load("generals.json")["general_library"]
        cls.general_config = _load("general_config.json")["general_configs"]
        cls.skills = _load("skills.json")["skill_library"]
        cls.meta = _load("meta.json")

    def test_generals_match_user_table(self):
        for uid, expected in EXPECTED_GENERALS.items():
            general = self.generals[uid]
            with self.subTest(uid=uid):
                self.assertEqual(general["name"], expected["name"])
                self.assertEqual(general["faction"], expected["faction"])
                self.assertEqual(
                    general["command_cost"], expected["cost"])
                self.assertEqual(general["star"], 5)
                self.assertEqual(general["aptitudes"],
                                 expected["aptitudes"])
                self.assertEqual(
                    general["base_attributes"], expected["base"])
                self.assertEqual(general["growth"], expected["growth"])
                self.assertEqual(
                    general["inherent_skill"],
                    expected["inherent_skill"])

    def test_liu_xiu_follows_custom_batch_shape(self):
        """v5.40：刘秀改归自定义组（用户 2026-12-29 裁决），条目随组规
        删除五个标记键，形状照 ST曹彰用例。"""
        general = self.generals["liu_xiu"]
        for absent in ("carried_skills", "name_duplicate_count",
                       "collection_available", "dynamic_available",
                       "core_general"):
            self.assertNotIn(absent, general, absent)
        # 库内没有同名「刘秀」
        names = [g["name"] for g in self.generals.values()]
        self.assertEqual(names.count("刘秀"), 1)

    def test_st_cao_zhang_follows_custom_batch_shape(self):
        general = self.generals["st_cao_zhang"]
        for absent in ("carried_skills", "name_duplicate_count",
                       "collection_available", "dynamic_available",
                       "core_general"):
            self.assertNotIn(absent, general, absent)
        # 库内没有同名「ST曹彰」/「曹彰」
        names = [g["name"] for g in self.generals.values()]
        self.assertEqual(names.count("ST曹彰"), 1)
        self.assertNotIn("曹彰", names)

    def test_meta_library_counts_updated(self):
        self.assertEqual(
            self.meta["library_groups"]["main"],
            {"label": "三战", "generals": len(self.generals),
             "skills": len(self.skills)},
        )
        self.assertEqual(self.meta["library_groups"]["main"]["generals"], 80)
        # v5.41：虎踞零陵 / 因粮于敌 入库（自定义组），主库战法 137 -> 139。
        self.assertEqual(self.meta["library_groups"]["main"]["skills"], 139)


class NewGeneralsConfigTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.general_config = _load("general_config.json")["general_configs"]

    def test_liu_xiu_config_metadata(self):
        entry = self.general_config["liu_xiu"]
        # v5.41：image 移出随库 general_config（归本地 general_data.json），
        # config 条目不再携带该键。
        for key in ("description", "source", "sources", "source_title",
                    "library_group", "origin",
                    "library_key", "inherent_skill_name"):
            self.assertIn(key, entry, key)
        self.assertNotIn("image", entry)
        self.assertEqual(entry["source"], "custom")
        self.assertEqual(entry["sources"], ["custom"])
        self.assertEqual(entry["source_title"], "自定义")
        self.assertEqual(entry["library_group"], "custom")
        self.assertEqual(entry["origin"], "library")
        self.assertEqual(entry["library_key"], "liu_xiu")
        self.assertEqual(entry["inherent_skill_name"], "大陨石术")
        self.assertTrue(entry["description"].startswith("刘秀（汉）。大陨石术："))
        # 用户要求：来源无法核实，不得写「三战官方」
        self.assertNotIn("三战官方", entry["description"])

    def test_st_cao_zhang_config_metadata(self):
        entry = self.general_config["st_cao_zhang"]
        # v5.41：image 移出随库 general_config（归本地 general_data.json），
        # config 条目不再携带该键。
        for key in ("description", "source", "source_title", "origin",
                    "library_key", "inherent_skill_name"):
            self.assertIn(key, entry, key)
        self.assertNotIn("image", entry)
        self.assertEqual(entry["source"], "custom")
        self.assertEqual(entry["sources"], ["custom"])
        self.assertEqual(entry["source_title"], "自定义")
        self.assertEqual(entry["library_group"], "custom")
        self.assertEqual(entry["origin"], "library")
        self.assertEqual(entry["library_key"], "st_cao_zhang")
        self.assertEqual(entry["inherent_skill_name"], "五兵之烈")
        self.assertTrue(
            entry["description"].startswith("ST曹彰（率土之滨，魏阵营）。五兵之烈："))

    def test_skill_config_groups_follow_generals(self):
        skill_config = _load("skill_config.json")["skills"]
        self.assertEqual(
            skill_config["da_yun_shi_shu"]["source"], "custom")
        self.assertEqual(
            skill_config["da_yun_shi_shu"]["library_group"], "custom")
        self.assertEqual(
            skill_config["st_wu_bing_zhi_lie"]["source"], "custom")
        self.assertEqual(
            skill_config["st_wu_bing_zhi_lie"]["library_group"], "custom")


class NewGeneralsDataTests(unittest.TestCase):
    """general_data.json（用户本地、不入库）：条目存在时形状正确。"""

    def test_local_data_entries_well_shaped_when_present(self):
        path = DATA / "general_data.json"
        if not path.exists():
            self.skipTest("本地 general_data.json 不存在")
        entries = json.loads(path.read_text(encoding="utf-8"))["general_data"]
        keys = ("level", "advancement", "allocated_attributes",
                "troop_type", "position", "troops", "morale")
        for uid in EXPECTED_GENERALS:
            if uid not in entries:
                continue
            entry = entries[uid]
            for key in keys:
                self.assertIn(key, entry, f"{uid}.{key}")
            self.assertEqual(
                set(entry["allocated_attributes"]),
                {"attack", "defense", "speed", "intelligence",
                 "charisma", "politics"},
            )
            self.assertLessEqual(entry["troops"], 10000)

    def test_merged_view_available_with_or_without_local_data(self):
        from battle_arena.general_progression import (
            load_general_configs,
            merge_general_config,
        )

        generals = _load("generals.json")["general_library"]
        configs = load_general_configs(DATA)
        for uid in EXPECTED_GENERALS:
            merged = merge_general_config(generals[uid], configs.get(uid))
            for key in ("attack", "defense", "speed", "intelligence",
                        "charisma", "politics"):
                self.assertIn(key, merged["total_attributes"], f"{uid}.{key}")
            self.assertGreaterEqual(merged["level"], 1)
            self.assertGreater(merged["troops"], 0)


class NewGeneralsFightTests(unittest.TestCase):
    def test_two_new_generals_can_fight(self):
        from battle_arena.config import parse_config
        from battle_arena.general_progression import (
            load_general_configs,
            merge_general_config,
        )
        from battle_arena.runner import simulate

        generals = _load("generals.json")["general_library"]
        skills = _load("skills.json")
        configs = load_general_configs(DATA)
        merged = {
            uid: merge_general_config(general, configs.get(uid))
            for uid, general in generals.items()
        }
        raw = {
            "battle_id": "v539-new-generals",
            "max_rounds": 4,
            "max_command_cost": 30,
            "general_library": merged,
            "skill_library": skills["skill_library"],
            "special_states": skills["special_states"],
            "bonds": [],
            "teams": [
                {"team_id": "A", "generals": [
                    "liu_xiu",
                    {"base": "st_cao_zhang", "position": "DEPUTY_1"},
                ]},
                {"team_id": "B", "generals": [
                    "xu_shu",
                    {"base": "ma_chao", "position": "DEPUTY_1"},
                ]},
            ],
        }
        config = parse_config(raw)
        self.assertEqual([len(t.generals) for t in config.teams], [2, 2])
        outcome = simulate(raw, seed=7)
        self.assertIn(outcome.winner_team_id, {"A", "B", None})
        self.assertGreaterEqual(outcome.rounds_completed, 1)


if __name__ == "__main__":
    unittest.main()
