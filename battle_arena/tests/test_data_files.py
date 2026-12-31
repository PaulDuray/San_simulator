# -*- coding:utf-8 -*-
"""data/ 规范化数据的完整性测试。"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena.config import parse_config, parse_general, parse_skill_spec
from battle_arena.general_progression import (
    load_general_configs,
    merge_general_config,
)
from battle_arena.runner import simulate

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def load(name: str) -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


class NormalizedDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.generals_doc = load("generals.json")
        cls.test_generals_doc = load("test_generals.json")
        cls.skills_doc = load("skills.json")
        cls.test_skills_doc = load("test_skills.json")
        cls.bonds_doc = load("bonds.json")
        cls.meta_doc = load("meta.json")
        cls.skill_config_doc = load("skill_config.json")
        cls.skill_configs = cls.skill_config_doc["skills"]
        cls.generals = cls.generals_doc["general_library"]
        cls.test_generals = cls.test_generals_doc["general_library"]
        # v4.98 分离：config（元数据）/ data（对战状态）/ team（测试阵容）
        # 三文件由 load_general_configs 合并成完整配置视图。
        cls.general_configs = load_general_configs(DATA)
        cls.skills = cls.skills_doc["skill_library"]
        cls.test_skills = cls.test_skills_doc["skill_library"]
        cls.all_generals = {**cls.test_generals, **cls.generals}
        cls.merged_generals = {
            general_id: merge_general_config(
                general, cls.general_configs.get(general_id)
            )
            for general_id, general in cls.all_generals.items()
        }
        cls.all_skills = {**cls.test_skills, **cls.skills}
        cls.bonds = cls.bonds_doc["bonds"]

    def test_generals_and_skills_are_stored_separately(self) -> None:
        for document in (self.generals_doc, self.test_generals_doc):
            self.assertIn("general_library", document)
            self.assertNotIn("skill_library", document)
        for document in (self.skills_doc, self.test_skills_doc):
            self.assertIn("skill_library", document)
            self.assertNotIn("general_library", document)
        self.assertGreaterEqual(len(self.generals), 11)
        self.assertGreaterEqual(len(self.skills), 28)
        self.assertGreaterEqual(len(self.test_generals), 30)
        self.assertGreaterEqual(len(self.test_skills), 30)

    def _walk_nodes(self, node):
        if isinstance(node, dict):
            yield node
            for value in node.values():
                yield from self._walk_nodes(value)
        elif isinstance(node, list):
            for item in node:
                yield from self._walk_nodes(item)

    def test_purge_fields_are_split_into_dispel_and_cleanse(self) -> None:
        for document in (self.skills_doc, self.test_skills_doc):
            nodes = list(self._walk_nodes(document))
            self.assertFalse(
                [n for n in nodes if n.get("type") == "dispel" and "side" in n],
                "动作式 dispel 不应再写 side（负面请用 cleanse）",
            )
            for node in nodes:
                dispel = node.get("dispel")
                if isinstance(dispel, dict):
                    self.assertNotIn("side", dispel)
        cleanse_actions = [
            n
            for n in self._walk_nodes(self.skills_doc)
            if n.get("type") == "cleanse"
        ]
        self.assertGreaterEqual(len(cleanse_actions), 6, "三战净化动作应已迁移")

    def test_library_groups_are_labelled(self) -> None:
        self.assertEqual(self.generals_doc["library_group"]["label"], "三战")
        self.assertEqual(self.skills_doc["library_group"]["label"], "三战")
        self.assertEqual(self.test_generals_doc["library_group"]["label"], "测试")
        self.assertEqual(self.test_skills_doc["library_group"]["label"], "测试")
        # meta.library_groups 记录各库文件条目数（main 文件含条目级拆到
        # 「自定义」组的成员；test 组无拆分，直接与库文件条目数对齐）。
        self.assertEqual(
            self.meta_doc["library_groups"]["main"]["generals"],
            len(self.generals),
        )
        self.assertEqual(
            self.meta_doc["library_groups"]["main"]["skills"],
            len(self.skills),
        )
        self.assertEqual(
            self.meta_doc["library_groups"]["test"]["generals"],
            len(self.test_generals),
        )
        self.assertEqual(
            self.meta_doc["library_groups"]["test"]["skills"],
            len(self.test_skills),
        )

    def test_main_and_test_generals_do_not_share_names(self) -> None:
        """主库正式武将与测试库零容忍重名。

        v5.38 已删除示例队变体「马超」（xiliang_vs_baima__team0_1，
        与 v5.35 入库的官方马超 ma_chao 重名）；本轮进一步删除剩余
        4 名与主库重名的示例队伍武将（吕布 / 张辽 / 曹操 / 赵云）。
        任何测试库武将（不论 origin）与主库正式武将重名一律视为失败。
        """

        main_names = {item["name"] for item in self.generals.values()}
        collisions = {
            uid: item
            for uid, item in self.test_generals.items()
            if item["name"] in main_names
        }
        self.assertEqual(
            collisions,
            {},
            "测试库武将与主库正式武将重名: "
            + ", ".join(
                f"{uid}({item['name']})" for uid, item in collisions.items()
            ),
        )

    def test_ma_chao_sample_variant_removed(self) -> None:
        """v5.38：示例队变体「马超」已删除，官方马超仍在主库。

        本轮同步删除与主库重名的 4 名示例队伍武将及其专属测试战法
        （横扫千军为更早删除的「马超」变体自带），断言全部不再回归。
        """
        removed_uids = (
            "xiliang_vs_baima__team0_1",  # 马超（v5.38）
            "custom_generals__team1_0",  # 吕布
            "custom_generals__team1_1",  # 张辽
            "custom_generals__team0_0",  # 曹操
            "xiliang_vs_baima__team1_1",  # 赵云
        )
        for uid in removed_uids:
            self.assertNotIn(uid, self.test_generals)
        removed_skill_ids = (
            "arena_weapon_strike",  # 横扫千军（马超自带）
            "arena_disarm_active",  # 不攻（吕布携带）
            "arena_weapon_and_silence",  # 当锋摧决（张辽自带）
            "arena_recover_command",  # 刮骨疗毒（曹操携带）
            "arena_prepared_strike",  # 破阵摧坚（赵云自带）
        )
        for skill_id in removed_skill_ids:
            self.assertNotIn(skill_id, self.test_skills)
        test_names = {item["name"] for item in self.test_generals.values()}
        self.assertNotIn("马超", test_names)
        self.assertEqual(self.generals["ma_chao"]["name"], "马超")

    def test_main_roster_matches_the_two_teams(self) -> None:
        expected_generals = {
            "SP马超", "SP皇甫嵩", "许攸", "SP荀彧", "SP郭嘉", "贾诩",
            "EX吕布", "EX陈宫", "EX高顺", "周瑜", "诸葛亮",
        }
        self.assertLessEqual(
            expected_generals,
            {item["name"] for item in self.generals.values()},
        )
        expected_skills = {
            "威武并昭", "当锋摧决", "摧锋断刃",
            "扶危定倾", "不战蚀谋", "草船借箭",
            "傲睨王侯", "临危救主", "解烦卫",
            "机鉴先识", "竭力佐谋", "刮骨疗毒",
            "经天纬地", "夺魂挟魄", "上兵伐谋",
            "神机莫测", "灵机一动", "勠力同心",
            "辕门射戟", "明策连环", "治军严明",
            "神火计", "神机妙算", "风助火势", "五雷轰顶",
        }
        self.assertLessEqual(
            expected_skills,
            {item["name"] for item in self.skills.values()},
        )

    def test_zhou_yu_and_shen_huo_ji_data(self) -> None:
        general = self.generals["zhou_yu"]
        self.assertEqual(general["name"], "周瑜")
        self.assertEqual(general["faction"], "吴")
        self.assertEqual(general["command_cost"], 6)
        self.assertEqual(general["star"], 5)
        self.assertEqual(general["inherent_skill"], "shen_huo_ji")
        self.assertEqual(
            general["aptitudes"],
            {
                "CAVALRY": "B",
                "SHIELD": "A",
                "BOW": "S",
                "SPEAR": "A",
                "SIEGE": "C",
            },
        )
        self.assertEqual(general["base_attributes"]["intelligence"], 96.0)
        self.assertEqual(general["growth"]["intelligence"], 2.62)

        skill = self.skills["shen_huo_ji"]
        self.assertEqual(skill["name"], "神火计")
        self.assertEqual(skill["type"], "PASSIVE")
        events = [trigger["event"] for trigger in skill["triggers"]]
        self.assertEqual(events, ["ACTIVE_SKILL_AFTER", "DAMAGE_DEALT"])

    def test_zhuge_liang_and_shen_ji_miao_suan_data(self) -> None:
        general = self.generals["zhuge_liang"]
        self.assertEqual(general["name"], "诸葛亮")
        self.assertEqual(general["faction"], "蜀")
        self.assertEqual(general["command_cost"], 7)
        self.assertEqual(general["inherent_skill"], "shen_ji_miao_suan")
        self.assertEqual(
            general["aptitudes"],
            {
                "CAVALRY": "C",
                "SHIELD": "A",
                "BOW": "S",
                "SPEAR": "S",
                "SIEGE": "S",
            },
        )
        self.assertEqual(general["base_attributes"]["intelligence"], 100.0)
        self.assertEqual(general["growth"]["intelligence"], 3.0)

        skill = self.skills["shen_ji_miao_suan"]
        self.assertEqual(skill["name"], "神机妙算")
        self.assertEqual(skill["type"], "COMMAND")
        conditional = skill["triggers"][0]["actions"][0]
        self.assertEqual(conditional["type"], "conditional")
        self.assertIn(
            "cancel_active_skill",
            [action["type"] for action in conditional["actions"]],
        )
        parsed = parse_skill_spec(
            {**skill, "id": "shen_ji_miao_suan"}, "$.skill"
        )
        self.assertEqual(parsed.skill_id, "shen_ji_miao_suan")

    def test_feng_zhu_huo_shi_data(self) -> None:
        skill = self.skills["feng_zhu_huo_shi"]
        self.assertEqual(skill["name"], "风助火势")
        self.assertEqual(skill["type"], "ACTIVE")
        self.assertEqual(skill["activation_chance"], 0.5)
        self.assertEqual(skill["actions"][0]["coefficient"], 1.54)
        self.assertEqual(skill["actions"][0]["damage_type"], "STRATEGY")
        conditional = skill["actions"][1]
        self.assertEqual(conditional["type"], "conditional")
        self.assertEqual(conditional["iterate"], "TRIGGER_TARGET")
        self.assertEqual(
            conditional["branches"][0]["conditions"]["has_state"], "burn"
        )
        self.assertEqual(
            conditional["branches"][0]["actions"][0]["coefficient"],
            2.28,
        )

    def test_wu_lei_hong_ding_data(self) -> None:
        skill = self.skills["wu_lei_hong_ding"]
        self.assertEqual(skill["name"], "五雷轰顶")
        self.assertEqual(skill["type"], "ACTIVE")
        self.assertEqual(skill["activation_chance"], 0.45)
        self.assertEqual(skill["preparation"], "REQUIRED")
        repeat = skill["actions"][0]
        self.assertEqual((repeat["type"], repeat["min"], repeat["max"]), (
            "repeat", 5, 5
        ))
        group = repeat["actions"][0]
        self.assertEqual(group["target"], "SINGLE_RANDOM_ENEMY")
        damage, state = group["actions"]
        self.assertEqual(damage["damage_type"], "STRATEGY")
        self.assertEqual(damage["coefficient"], 1.36)
        self.assertEqual(state["state_id"], "stun")
        self.assertEqual(state["chance"], 0.3)
        self.assertEqual(
            [entry["source"] for entry in state["bonus"]],
            ["TARGET_STATE"],
        )
        self.assertEqual(
            state["bonus"][0].get("state_ids"),
            ["flood", "sandstorm"],
            "水攻/沙暴为任一口径：同持两种也只加一次 20%",
        )
        self.assertEqual(state["bonus"][0].get("owner_position"), "COMMANDER")
        parsed = parse_skill_spec(
            {**skill, "id": "wu_lei_hong_ding"}, "$.skill"
        )
        self.assertEqual(parsed.skill_id, "wu_lei_hong_ding")
        self.assertEqual(len(parsed.actions), 1)

    def test_bing_zhou_tu_qi_data(self) -> None:
        skill = self.skills["bing_zhou_tu_qi"]
        self.assertEqual(skill["name"], "并州突骑")
        self.assertEqual(skill["type"], "TROOP")
        self.assertEqual(skill["required_troop_type"], "CAVALRY")
        self.assertEqual(skill["special_troop_id"], "BINGZHOU_TUQI")
        advantage = skill["triggers"][0]["actions"][0]
        self.assertEqual(advantage["type"], "advantage_state")
        self.assertEqual(advantage["max_stacks"], 7)
        self.assertEqual(advantage["layer_cap"], 0.075)
        self.assertEqual(
            [branch["state_id"] for branch in advantage["branches"]],
            ["weapon_lifesteal", "strategy_lifesteal", "defense_pierce_rate"],
        )
        self.assertEqual(advantage["fallback"]["state_id"], "evasion")
        parsed = parse_skill_spec(
            {**skill, "id": "bing_zhou_tu_qi"}, "$.skill"
        )
        self.assertEqual(parsed.required_troop_type, "CAVALRY")
        self.assertEqual(len(parsed.triggers[0].actions), 1)

    def test_every_general_skill_reference_resolves(self) -> None:
        known = set(self.all_skills)
        missing: list[tuple[str, str, str]] = []
        for general_id, general in self.all_generals.items():
            refs = [("inherent", general.get("inherent_skill"))]
            refs.extend(
                (f"carried[{index}]", skill_id)
                for index, skill_id in enumerate(
                    general.get("carried_skills") or []
                )
            )
            for label, skill_id in refs:
                if skill_id is not None and skill_id not in known:
                    missing.append((general_id, label, skill_id))
        self.assertEqual(missing, [])

    def test_every_general_and_skill_parses(self) -> None:
        for skill_id in self.all_skills:
            parse_skill_spec(
                skill_id, f"$.skill_library.{skill_id}", self.all_skills
            )
        for general_id, general in self.all_generals.items():
            parsed = parse_general(
                general,
                f"$.general_library.{general_id}",
                None,
                self.all_skills,
            )
            self.assertEqual(parsed.name, general["name"])

    def test_general_library_has_no_base_chain(self) -> None:
        for general_id, general in self.all_generals.items():
            self.assertNotIn(
                "base",
                general,
                f"{general_id} 不应保留 base；使用 derived_from 记录来源",
            )

    def test_normalized_library_can_build_battle(self) -> None:
        allies = {"my_shield_commander", "my_shield_deputy"}
        enemies = {"trial_cavalry_commander", "trial_bow_deputy"}
        names = {
            self.all_generals[general_id]["name"]
            for general_id in allies | enemies
        }
        active_bonds = [
            bond
            for bond in self.bonds.values()
            if set(bond.get("members") or []) <= names
        ]
        raw = {
            "battle_id": "normalized-data-test",
            "max_rounds": 2,
            "max_command_cost": self.meta_doc["max_command_cost"],
            "general_library": self.merged_generals,
            "skill_library": self.all_skills,
            "bonds": active_bonds,
            "teams": [
                {"team_id": "A", "generals": sorted(allies)},
                {"team_id": "B", "generals": sorted(enemies)},
            ],
        }
        config = parse_config(raw)
        self.assertEqual([len(team.generals) for team in config.teams], [2, 2])
        self.assertEqual([bond.bond_id for bond in config.bonds], ["自建双壁"])

        outcome = simulate(raw, seed=1)
        self.assertIn(outcome.winner_team_id, {"A", "B", None})
        self.assertEqual(outcome.rounds_completed, 2)

    def test_shared_skill_definitions_are_merged(self) -> None:
        shared = self.all_skills["my_control"]
        self.assertIn("my_first_team", shared["sources"])
        self.assertIn("wushuangqi", shared["sources"])
        self.assertNotIn("wushuangqi__my_control", self.all_skills)

    def test_general_attributes_have_base_and_growth(self) -> None:
        self.assertLessEqual(
            max(config["troops"] for config in self.general_configs.values()),
            10000,
        )
        self.assertEqual(
            {item["star"] for item in self.all_generals.values()}, {5}
        )
        for general_id, general in self.all_generals.items():
            for key in (
                "attack",
                "defense",
                "speed",
                "intelligence",
                "charisma",
                "politics",
            ):
                self.assertIn(key, general["base_attributes"], general_id)
                self.assertIn(key, general["growth"], general_id)
            self.assertIn("star", general, general_id)
            self.assertGreaterEqual(general["star"], 3)
            config = self.general_configs.get(general_id)
            self.assertIsNotNone(config, general_id)
            self.assertGreaterEqual(config["level"], 1)
            # v4.98：total_attributes 不落盘，六维在 merge 视图现算。
            merged = self.merged_generals[general_id]
            for key in (
                "attack",
                "defense",
                "speed",
                "intelligence",
                "charisma",
                "politics",
            ):
                self.assertIn(key, merged["total_attributes"], general_id)

    def test_ex_lv_bu_static_data(self) -> None:
        general = self.generals["ex_lv_bu"]
        self.assertEqual(general["name"], "EX吕布")
        self.assertEqual(general["inherent_skill"], "yuan_men_she_ji")
        self.assertEqual(general["star"], 5)
        config = self.general_configs["ex_lv_bu"]
        for key in (
            "level",
            "advancement",
            "allocated_attributes",
            "troop_type",
            "position",
            "troops",
            "morale",
        ):
            self.assertIn(key, config)

    def test_ex_chen_gong_and_gao_shun_initial_progression(self) -> None:
        chen_gong = self.generals["ex_chen_gong"]
        self.assertEqual(chen_gong["name"], "EX陈宫")
        self.assertEqual(chen_gong["inherent_skill"], "ming_ce_lian_huan")
        self.assertEqual(chen_gong["aptitudes"], {
            "CAVALRY": "S", "SHIELD": "B", "BOW": "A", "SPEAR": "B"
        })
        gao_shun = self.generals["ex_gao_shun"]
        self.assertEqual(gao_shun["name"], "EX高顺")
        self.assertEqual(gao_shun["inherent_skill"], "zhi_jun_yan_ming")
        self.assertEqual(gao_shun["aptitudes"], {
            "CAVALRY": "A", "SHIELD": "S", "BOW": "B", "SPEAR": "S"
        })
        chen_config = self.general_configs["ex_chen_gong"]
        gao_config = self.general_configs["ex_gao_shun"]
        self.assertEqual(chen_config["position"], "DEPUTY_1")
        self.assertEqual(gao_config["position"], "DEPUTY_2")
        # v4.98：六维在 merge 视图现算（不落盘）。
        self.assertEqual(
            self.merged_generals["ex_chen_gong"]["total_attributes"]["intelligence"],
            269.5,
        )
        self.assertEqual(
            self.merged_generals["ex_gao_shun"]["total_attributes"]["defense"],
            264.7,
        )

    def test_ex_chen_gong_and_gao_shun_skills_run(self) -> None:
        raw = {
            "max_rounds": 3,
            "general_library": {
                "ex_lv_bu": self.merged_generals["ex_lv_bu"],
                "ex_chen_gong": self.merged_generals["ex_chen_gong"],
                "ex_gao_shun": self.merged_generals["ex_gao_shun"],
                "my_shield_commander": self.merged_generals[
                    "my_shield_commander"
                ],
            },
            "skill_library": self.all_skills,
            "teams": [
                {
                    "team_id": "A",
                    "generals": ["ex_lv_bu", "ex_chen_gong", "ex_gao_shun"],
                },
                {"team_id": "B", "generals": ["my_shield_commander"]},
            ],
        }
        battle = build_battle(parse_config(raw), seed=1)
        battle.run()
        applied = {
            event.payload.get("state_id")
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
        }
        self.assertIn("jun_ling", applied)
        self.assertIn("ming_ce", applied)

        raw = {
            "max_rounds": 4,
            "general_library": {
                "ex_lv_bu": self.generals["ex_lv_bu"],
                "my_shield_commander": self.merged_generals[
                    "my_shield_commander"
                ],
            },
            "skill_library": self.all_skills,
            "teams": [
                {"team_id": "A", "generals": ["ex_lv_bu"]},
                {"team_id": "B", "generals": ["my_shield_commander"]},
            ],
        }
        battle = build_battle(parse_config(raw), seed=1)
        battle.run()
        statuses = [
            record.status
            for record in battle.scheduler.records
            if record.skill_id == "yuan_men_she_ji"
        ]
        self.assertIn("PREPARING", statuses)
        self.assertIn("PREPARED_ACTIVATED", statuses)

    def test_meta_fields_migrated_to_configs(self) -> None:
        """v4.65：库文件只留战斗作用字段，元数据归两个 config（主库）。"""
        for skill_id, skill in self.skills_doc["skill_library"].items():
            self.assertEqual(
                set(skill)
                & {"description", "source", "sources", "source_title",
                   "library_group"},
                set(),
                f"{skill_id} 仍携带已迁移的元数据字段",
            )
        # 战法元数据（source/sources/source_title）随 v4.65 迁入 config：
        # 主库条目集合与 config 一一对应（test_skill_config_covers 已锁），
        # 迁移完整性由迁移脚本的前后语义对比保证；此处只防库文件回添。
        # v5.41：image 移出随库 general_config（归本地 general_data.json），
        # 不再属于这份随库元数据清单（generals.json 防回添由写入口保证）。
        for uid, general in self.generals_doc["general_library"].items():
            self.assertEqual(
                set(general)
                & {"description", "source", "sources", "source_title",
                   "library_group", "origin", "library_key",
                   "inherent_skill_name"},
                set(),
                f"{uid} 仍携带已迁移的元数据字段",
            )
        general_configs = self.general_configs
        for uid, general in self.generals_doc["general_library"].items():
            config = general_configs.get(uid) or {}
            for key in ("description", "source", "source_title", "origin"):
                self.assertIn(key, config, f"{uid}.{key} 应在 general_config")

    def test_all_skills_have_chinese_descriptions(self) -> None:
        missing_skills = [
            skill_id
            for skill_id, skill in self.all_skills.items()
            if not skill.get("description")
            and not (self.skill_configs.get(skill_id) or {}).get("description")
        ]
        self.assertEqual(missing_skills, [])

    def test_skill_config_covers_all_skills_with_tags(self) -> None:
        skill_ids = set(self.all_skills)
        config_ids = set(self.skill_configs)
        self.assertEqual(sorted(skill_ids - config_ids), [])
        self.assertEqual(sorted(config_ids - skill_ids), [])

        tag_keys = {
            "effect",
            "damage_type",
            "damage_state",
            "target",
            "scope",
            "control",
            "buff",
            "debuff",
        }
        for skill_id, item in self.skill_configs.items():
            with self.subTest(skill_id=skill_id):
                self.assertTrue(str(item.get("description") or "").strip())
                tags = item.get("tags")
                self.assertIsInstance(tags, dict)
                self.assertEqual(set(tags), tag_keys)
                for key in tag_keys:
                    self.assertIsInstance(tags[key], list)
                    self.assertEqual(
                        len(tags[key]),
                        len(set(tags[key])),
                        f"{skill_id}.{key} 存在重复标签",
                    )
                self.assertTrue(tags["effect"])
                self.assertTrue(tags["target"])
                self.assertTrue(tags["scope"])
                self.assertLessEqual(
                    set(tags["effect"]), {"伤害", "控制", "增益", "减益"}
                )
                self.assertLessEqual(
                    set(tags["damage_type"]), {"兵刃", "谋略"}
                )
                self.assertLessEqual(
                    set(tags["target"]), {"自身", "友军", "敌军"}
                )
                self.assertLessEqual(
                    set(tags["scope"]), {"单体", "群体", "全体"}
                )


if __name__ == "__main__":
    unittest.main()
