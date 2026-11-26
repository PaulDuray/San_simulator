# -*- coding:utf-8 -*-
"""配置解析的单元测试。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from battle_arena.config import ConfigError, load_config, parse_config


def minimal_config() -> dict:
    return {
        "max_rounds": 8,
        "teams": [
            {
                "team_id": "A",
                "generals": [
                    {
                        "name": "甲",
                        "position": "COMMANDER",
                        "troops": 1000,
                        "attack": 200,
                        "defense": 100,
                        "speed": 100,
                    }
                ],
            },
            {
                "team_id": "B",
                "generals": [
                    {
                        "name": "乙",
                        "position": "COMMANDER",
                        "troops": 1000,
                        "attack": 200,
                        "defense": 100,
                        "speed": 100,
                    }
                ],
            },
        ],
    }


class ParseConfigTests(unittest.TestCase):
    def test_minimal_config_uses_defaults(self) -> None:
        config = parse_config(minimal_config())

        self.assertEqual(config.max_rounds, 8)
        self.assertEqual([team.team_id for team in config.teams], ["A", "B"])
        general = config.teams[0].generals[0]
        self.assertEqual(general.level, 50)
        self.assertEqual(general.morale, 100)
        self.assertEqual(general.skills, ())
        self.assertIsNone(general.troop_type)

    def test_unknown_skill_reference_is_rejected(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = ["20097"]
        with self.assertRaisesRegex(ConfigError, "未知战法"):
            parse_config(raw)

    def test_custom_skill_is_parsed_with_effects(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "custom",
                "name": "自定义",
                "type": "ACTIVE",
                "activation_chance": 0.35,
                "target": "FIXED_ALL_ENEMIES",
                "damage": {"type": "WEAPON", "coefficient": 1.46},
                "apply_states": [{"state_id": "disarm", "expires_round": 2}],
            }
        ]
        config = parse_config(raw)

        skill = config.teams[0].generals[0].skills[0]
        self.assertEqual(skill.skill_type, "ACTIVE")
        self.assertEqual(skill.target_mode, "FIXED_ALL_ENEMIES")
        self.assertEqual(skill.damages[0].coefficient, 1.46)
        self.assertEqual(skill.states[0].state_id, "disarm")
        self.assertEqual(skill.states[0].expires_round, 2)

    def test_custom_troop_is_parsed(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "custom_troop",
                "name": "自定义兵种",
                "type": "TROOP",
                "required_troop_type": "CAVALRY",
                "special_troop_id": "CUSTOM_CAVALRY",
                "apply_states": [{"state_id": "first_strike"}],
            }
        ]
        skill = parse_config(raw).teams[0].generals[0].skills[0]
        self.assertEqual(skill.skill_type, "TROOP")
        self.assertEqual(skill.required_troop_type, "CAVALRY")
        self.assertEqual(skill.special_troop_id, "CUSTOM_CAVALRY")
        self.assertIsNone(skill.activation_chance)

    def test_custom_formation_is_parsed(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "custom_formation",
                "name": "自定义阵法",
                "type": "FORMATION",
                "applicable_troop_types": ["CAVALRY", "SHIELD"],
                "apply_states": [{"state_id": "barrier"}],
            }
        ]
        skill = parse_config(raw).teams[0].generals[0].skills[0]
        self.assertEqual(skill.skill_type, "FORMATION")
        self.assertEqual(skill.applicable_troop_types, ("CAVALRY", "SHIELD"))
        self.assertFalse(skill.activation_chance)

    def test_troop_requires_special_identity_and_rejects_activation(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "bad_troop",
                "type": "TROOP",
                "required_troop_type": "CAVALRY",
                "activation_chance": 0.5,
                "apply_states": [{"state_id": "first_strike"}],
            }
        ]
        with self.assertRaisesRegex(ConfigError, "activation_chance"):
            parse_config(raw)

        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "bad_troop",
                "type": "TROOP",
                "required_troop_type": "CAVALRY",
                "apply_states": [{"state_id": "first_strike"}],
            }
        ]
        with self.assertRaisesRegex(ConfigError, "special_troop_id"):
            parse_config(raw)

    def test_formation_requires_applicable_troops(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "bad_formation",
                "type": "FORMATION",
                "apply_states": [{"state_id": "barrier"}],
            }
        ]
        with self.assertRaisesRegex(ConfigError, "applicable_troop_types"):
            parse_config(raw)

    def test_troop_and_formation_reject_target_override_on_other_types(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "bad_passive",
                "type": "PASSIVE",
                "apply_states": [
                    {"state_id": "barrier", "target": "SELF"}
                ],
            }
        ]
        with self.assertRaisesRegex(ConfigError, "单个效果指定 target"):
            parse_config(raw)

    def test_requires_exactly_two_teams(self) -> None:
        raw = minimal_config()
        raw["teams"] = raw["teams"][:1]
        with self.assertRaisesRegex(ConfigError, "恰好包含 2 支队伍"):
            parse_config(raw)

    def test_requires_exactly_one_commander(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["position"] = "DEPUTY_1"
        with self.assertRaisesRegex(ConfigError, "COMMANDER"):
            parse_config(raw)

    def test_lineup_positions_must_be_contiguous(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"].append(
            {
                "name": "丙",
                "position": "DEPUTY_2",
                "troops": 900,
                "attack": 180,
                "defense": 90,
                "speed": 90,
            }
        )
        with self.assertRaisesRegex(ConfigError, "位置必须是"):
            parse_config(raw)

    def test_skill_count_is_limited(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = ["a", "b", "c", "d"]
        with self.assertRaisesRegex(ConfigError, "最多 3 个战法"):
            parse_config(raw)

    def test_duplicate_skill_id_is_rejected(self) -> None:
        raw = minimal_config()
        duplicate = {
            "id": "duplicate",
            "type": "ACTIVE",
            "damage": {"type": "WEAPON", "coefficient": 1.0},
        }
        raw["teams"][0]["generals"][0]["skills"] = [
            dict(duplicate),
            dict(duplicate),
        ]
        with self.assertRaisesRegex(ConfigError, "重复的战法 ID"):
            parse_config(raw)

    def test_custom_skill_requires_effects(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {"id": "empty", "type": "ACTIVE"}
        ]
        with self.assertRaisesRegex(ConfigError, "至少需要"):
            parse_config(raw)

    def test_invalid_target_mode_is_rejected(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "bad-target",
                "target": "NOT_A_MODE",
                "damage": {"type": "WEAPON", "coefficient": 1.0},
            }
        ]
        with self.assertRaisesRegex(ConfigError, "必须是"):
            parse_config(raw)

    def test_invalid_numbers_are_rejected(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["troops"] = 0
        with self.assertRaisesRegex(ConfigError, "不能小于 1"):
            parse_config(raw)

        raw = minimal_config()
        raw["max_rounds"] = 0
        with self.assertRaisesRegex(ConfigError, "max_rounds"):
            parse_config(raw)

    def test_load_config_reads_json_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "battle.json"
            path.write_text(json.dumps(minimal_config()), encoding="utf-8")
            config = load_config(path)
            self.assertEqual(config.teams[1].team_id, "B")

    def test_load_config_rejects_broken_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "broken.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaisesRegex(ConfigError, "JSON 解析失败"):
                load_config(path)

    def test_skill_library_reference_resolves_custom_skill(self) -> None:
        raw = minimal_config()
        raw["skill_library"] = {
            "my_skill": {
                "name": "库内战法",
                "type": "ACTIVE",
                "activation_chance": 0.4,
                "damage": {"type": "WEAPON", "coefficient": 1.2},
            }
        }
        raw["teams"][0]["generals"][0]["skills"] = ["my_skill"]

        config = parse_config(raw)
        skill = config.teams[0].generals[0].skills[0]
        self.assertEqual(skill.skill_id, "my_skill")
        self.assertEqual(skill.name, "库内战法")
        self.assertEqual(skill.activation_chance, 0.4)

    def test_string_skill_requires_library_definition(self) -> None:
        raw = minimal_config()
        raw["skill_library"] = {"my_skill": {"damage": {"coefficient": 1.2}}}
        raw["teams"][0]["generals"][0]["skills"] = ["20097"]

        with self.assertRaisesRegex(ConfigError, "未知战法"):
            parse_config(raw)

    def test_general_library_reference_and_base_override(self) -> None:
        raw = minimal_config()
        raw["general_library"] = {
            "template_deputy": {
                "name": "模板副将",
                "position": "DEPUTY_1",
                "troops": 900,
                "attack": 190,
                "defense": 110,
                "speed": 95,
            }
        }
        raw["teams"][0]["generals"] = [
            {
                "name": "主将",
                "position": "COMMANDER",
                "troops": 1000,
                "attack": 200,
                "defense": 100,
                "speed": 100,
            },
            {"base": "template_deputy", "name": "改名副将", "attack": 210},
        ]

        config = parse_config(raw)
        deputy = config.teams[0].generals[1]
        self.assertEqual(deputy.name, "改名副将")
        self.assertEqual(deputy.attack, 210)
        self.assertEqual(deputy.troops, 900)
        self.assertEqual(deputy.position, "DEPUTY_1")

    def test_unknown_general_template_is_rejected(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"] = ["missing-template"]
        with self.assertRaisesRegex(ConfigError, "未知武将模板"):
            parse_config(raw)

    def test_general_library_cannot_chain_base(self) -> None:
        raw = minimal_config()
        raw["general_library"] = {
            "nested": {"base": "other", "name": "模板"}
        }
        with self.assertRaisesRegex(ConfigError, "禁止模板链"):
            parse_config(raw)

    def test_skill_library_entry_must_be_object(self) -> None:
        raw = minimal_config()
        raw["skill_library"] = {"bad": "not-an-object"}
        with self.assertRaisesRegex(ConfigError, "应为 JSON 对象"):
            parse_config(raw)

    def test_state_chance_and_general_metadata_are_parsed(self) -> None:
        raw = minimal_config()
        general = raw["teams"][0]["generals"][0]
        general["troop_aptitude"] = "s"
        general["command_cost"] = 7
        general["skills"] = [
            {
                "id": "chance-skill",
                "activation_chance": 1.0,
                "damage": {"type": "WEAPON", "coefficient": 1.0},
                "apply_states": [{"state_id": "disarm", "chance": 0.35}],
            }
        ]
        config = parse_config(raw)

        parsed = config.teams[0].generals[0]
        self.assertEqual(parsed.troop_aptitude, "S")
        self.assertEqual(parsed.command_cost, 7)
        self.assertEqual(parsed.skills[0].states[0].chance, 0.35)

    def test_troop_aptitude_is_validated(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["troop_aptitude"] = "SS"
        with self.assertRaisesRegex(ConfigError, "troop_aptitude"):
            parse_config(raw)

    def test_command_cost_limit_is_enforced(self) -> None:
        raw = minimal_config()
        raw["max_command_cost"] = 5
        raw["teams"][0]["generals"][0]["command_cost"] = 7
        with self.assertRaisesRegex(ConfigError, "御值合计 7 超过上限 5"):
            parse_config(raw)

    def test_bond_requires_nonzero_bonus_and_same_team(self) -> None:
        raw = minimal_config()
        raw["bonds"] = [{"id": "empty", "members": ["甲"]}]
        with self.assertRaisesRegex(ConfigError, "至少需要一项非零属性加成"):
            parse_config(raw)

        raw = minimal_config()
        raw["bonds"] = [
            {"id": "cross-team", "members": ["甲", "乙"], "attack": 10}
        ]
        with self.assertRaisesRegex(ConfigError, "必须全部在同一支队伍中"):
            parse_config(raw)

    def test_bond_requires_existing_members_and_unique_id(self) -> None:
        raw = minimal_config()
        raw["bonds"] = [{"id": "missing", "members": ["不存在"], "attack": 10}]
        with self.assertRaisesRegex(ConfigError, "成员不存在"):
            parse_config(raw)

        raw = minimal_config()
        raw["teams"][0]["generals"].append(
            {
                "name": "丁",
                "position": "DEPUTY_1",
                "troops": 900,
                "attack": 180,
                "defense": 90,
                "speed": 90,
            }
        )
        raw["bonds"] = [
            {"id": "same", "members": ["甲", "丁"], "attack": 10},
            {"id": "same", "members": ["甲", "丁"], "defense": 10},
        ]
        with self.assertRaisesRegex(ConfigError, "重复的缘分 ID"):
            parse_config(raw)

    def test_bond_is_parsed_when_members_share_a_team(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"].append(
            {
                "name": "丁",
                "position": "DEPUTY_1",
                "troops": 900,
                "attack": 180,
                "defense": 90,
                "speed": 90,
            }
        )
        raw["bonds"] = [
            {
                "id": "brothers",
                "members": ["甲", "丁"],
                "attack": 15,
                "defense": 5,
            }
        ]
        config = parse_config(raw)

        self.assertEqual(len(config.bonds), 1)
        self.assertEqual(config.bonds[0].bond_id, "brothers")
        self.assertEqual(config.bonds[0].members, ("甲", "丁"))
        self.assertEqual(config.bonds[0].attack, 15)


    def test_aptitudes_and_rates_are_parsed(self) -> None:
        raw = minimal_config()
        general = raw["teams"][0]["generals"][0]
        general["aptitudes"] = {"CAVALRY": "s", "shield": "B"}
        raw["aptitude_rates"] = {"S": 1.3}
        config = parse_config(raw)

        parsed = config.teams[0].generals[0]
        self.assertEqual(parsed.aptitudes["CAVALRY"], "S")
        self.assertEqual(parsed.aptitudes["SHIELD"], "B")
        self.assertEqual(config.aptitude_rates["S"], 1.3)
        self.assertEqual(config.aptitude_rates["B"], 0.85)

    def test_invalid_aptitudes_and_rates_are_rejected(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["aptitudes"] = {"CAVALRY": "X"}
        with self.assertRaisesRegex(ConfigError, "适性必须是"):
            parse_config(raw)

        raw = minimal_config()
        raw["teams"][0]["generals"][0]["aptitudes"] = {"HORSE": "S"}
        with self.assertRaisesRegex(ConfigError, "兵种必须是"):
            parse_config(raw)

        raw = minimal_config()
        raw["aptitude_rates"] = {"Z": 1.1}
        with self.assertRaisesRegex(ConfigError, "适性必须是"):
            parse_config(raw)

    def test_troop_counters_default_and_custom(self) -> None:
        default = parse_config(minimal_config())
        self.assertEqual(
            default.troop_counters,
            (
                ("CAVALRY", "SHIELD"),
                ("SHIELD", "BOW"),
                ("BOW", "SPEAR"),
                ("CAVALRY", "SIEGE"),
                ("SHIELD", "SIEGE"),
                ("BOW", "SIEGE"),
                ("SPEAR", "SIEGE"),
            ),
        )
        self.assertEqual(default.counter_rate, 0.12)

        raw = minimal_config()
        raw["troop_counters"] = [["CAVALRY", "BOW"]]
        raw["counter_rate"] = 0.2
        config = parse_config(raw)
        self.assertEqual(config.troop_counters, (("CAVALRY", "BOW"),))
        self.assertEqual(config.counter_rate, 0.2)

    def test_troop_counter_rejects_engine_pair_and_duplicates(self) -> None:
        for pair in (["SPEAR", "CAVALRY"], ["CAVALRY", "SPEAR"]):
            raw = minimal_config()
            raw["troop_counters"] = [pair]
            with self.assertRaisesRegex(ConfigError, "枪↔骑"):
                parse_config(raw)

        raw = minimal_config()
        raw["troop_counters"] = [["CAVALRY", "SHIELD"], ["SHIELD", "CAVALRY"]]
        with self.assertRaisesRegex(ConfigError, "重复的克制关系"):
            parse_config(raw)

        raw = minimal_config()
        raw["counter_rate"] = 1.2
        with self.assertRaisesRegex(ConfigError, "不能大于 0.9"):
            parse_config(raw)

    def test_state_rate_removable_and_dispel_are_parsed(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "modifier",
                "type": "ACTIVE",
                "target": "SELF",
                "apply_states": [
                    {
                        "state_id": "arena_final_mod",
                        "rate": 0.3,
                        "removable": False,
                        "expires_round": 2,
                    }
                ],
            },
            {
                "id": "dispel-skill",
                "type": "ACTIVE",
                "target": "FIXED_ALL_TEAM",
                "cleanse": {"max": 2},
            },
        ]
        skills = parse_config(raw).teams[0].generals[0].skills
        self.assertEqual(skills[0].states[0].rate, 0.3)
        self.assertFalse(skills[0].states[0].removable)
        self.assertIsNone(skills[1].dispel)
        self.assertEqual(skills[1].cleanse.max, 2)

        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "remove-skill",
                "type": "ACTIVE",
                "target": "FIXED_ALL_ENEMIES",
                "remove_states": ["barrier", "first_strike"],
            }
        ]
        parsed = parse_config(raw).teams[0].generals[0].skills[0]
        self.assertEqual(parsed.transition_states, ("barrier", "first_strike"))
        self.assertEqual(parsed.remove_states, ("barrier", "first_strike"))

    def test_own_states_and_legacy_remove_states_are_parsed(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "own",
                "type": "ACTIVE",
                "target": "SELF",
                "apply_states": [{"state_id": "disarm"}],
                "own_states": ["disarm"],
            }
        ]
        parsed = parse_config(raw).teams[0].generals[0].skills[0]
        self.assertEqual(parsed.own_states, ("disarm",))
        self.assertEqual(parsed.remove_states, ("disarm",))

        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "legacy",
                "type": "ACTIVE",
                "target": "SELF",
                "apply_states": [{"state_id": "disarm"}],
                "remove_states": ["barrier"],
            }
        ]
        parsed = parse_config(raw).teams[0].generals[0].skills[0]
        self.assertEqual(parsed.own_states, ("barrier",))

        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "both",
                "type": "ACTIVE",
                "target": "SELF",
                "apply_states": [{"state_id": "disarm"}],
                "own_states": ["disarm"],
                "remove_states": ["barrier"],
            }
        ]
        with self.assertRaisesRegex(ConfigError, "只能出现一个"):
            parse_config(raw)

    def test_transition_states_preferred_and_legacy_aliases(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "transition",
                "type": "ACTIVE",
                "target": "SELF",
                "apply_states": [{"state_id": "disarm"}],
                "transition_states": ["flood_prepared"],
            }
        ]
        parsed = parse_config(raw).teams[0].generals[0].skills[0]
        self.assertEqual(parsed.transition_states, ("flood_prepared",))
        self.assertEqual(parsed.own_states, ("flood_prepared",))
        self.assertEqual(parsed.remove_states, ("flood_prepared",))

    def test_dispel_and_cleanse_actions_are_split(self) -> None:
        from battle_arena.action_specs import CleanseActionSpec, DispelActionSpec

        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "purge",
                "type": "ACTIVE",
                "target": "SELF",
                "actions": [
                    {"type": "dispel", "max": 1},
                    {"type": "cleanse", "max": 2},
                    {"type": "dispel", "side": "debuff"},
                ],
            }
        ]
        actions = parse_config(raw).teams[0].generals[0].skills[0].actions
        self.assertIsInstance(actions[0], DispelActionSpec)
        self.assertEqual(actions[0].max, 1)
        self.assertIsInstance(actions[1], CleanseActionSpec)
        self.assertEqual(actions[1].max, 2)
        self.assertIsInstance(actions[2], CleanseActionSpec)

        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "bad_cleanse",
                "type": "ACTIVE",
                "target": "SELF",
                "actions": [{"type": "cleanse", "side": "buff"}],
            }
        ]
        with self.assertRaisesRegex(ConfigError, "净化只作用于减益"):
            parse_config(raw)

    def test_invalid_dispel_and_rate_are_rejected(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {"id": "bad", "type": "ACTIVE", "dispel": {"side": "all"}}
        ]
        with self.assertRaisesRegex(ConfigError, "必须是 buff 或 debuff"):
            parse_config(raw)

        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "bad",
                "type": "ACTIVE",
                "apply_states": [{"state_id": "weakness", "rate": -1.5}],
            }
        ]
        with self.assertRaisesRegex(ConfigError, "不能小于 -0.99"):
            parse_config(raw)

        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "bad",
                "type": "ACTIVE",
                "damage": {"coefficient": 1.0},
                "apply_states": [{"state_id": "weakness", "removable": "yes"}],
            }
        ]
        with self.assertRaisesRegex(ConfigError, "应为 true/false"):
            parse_config(raw)

    def test_damage_final_rate_is_parsed(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "finisher",
                "type": "ACTIVE",
                "damage": {"type": "WEAPON", "coefficient": 1.0, "final_rate": 0.5},
            }
        ]
        config = parse_config(raw)
        self.assertEqual(
            config.teams[0].generals[0].skills[0].damages[0].final_rate, 0.5
        )

    def test_prepare_effects_are_parsed(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "two_phase",
                "type": "ACTIVE",
                "activation_chance": 0.4,
                "target": "SINGLE_RANDOM_ENEMY",
                "preparation": "REQUIRED",
                "prepare_effects": {
                    "target": "SELF",
                    "apply_states": [
                        {"state_id": "barrier", "expires_round": 2}
                    ],
                },
                "damage": {"type": "WEAPON", "coefficient": 2.0},
            }
        ]
        skill = parse_config(raw).teams[0].generals[0].skills[0]

        self.assertEqual(skill.preparation, "REQUIRED")
        self.assertIsNotNone(skill.prepare_effects)
        self.assertEqual(skill.prepare_effects.target_mode, "SELF")
        self.assertEqual(
            skill.prepare_effects.states[0].state_id, "barrier"
        )
        self.assertEqual(skill.damages[0].coefficient, 2.0)

    def test_prepare_effects_require_preparation_required(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "bad",
                "type": "ACTIVE",
                "prepare_effects": {
                    "damage": {"type": "WEAPON", "coefficient": 1.0}
                },
                "damage": {"type": "WEAPON", "coefficient": 1.0},
            }
        ]
        with self.assertRaisesRegex(ConfigError, "preparation = REQUIRED"):
            parse_config(raw)

    def test_prepare_effects_require_effects(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "bad",
                "type": "ACTIVE",
                "preparation": "REQUIRED",
                "prepare_effects": {"target": "SELF"},
                "damage": {"type": "WEAPON", "coefficient": 1.0},
            }
        ]
        with self.assertRaisesRegex(ConfigError, "至少需要"):
            parse_config(raw)

    def test_prepare_effects_accepts_list_shorthand(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "two_phase",
                "type": "ACTIVE",
                "preparation": "REQUIRED",
                "prepare_effects": [
                    {
                        "type": "state",
                        "state_id": "sure_hit",
                        "expires_round": 2,
                        "target": "SELF",
                    },
                    {
                        "type": "state",
                        "state_id": "arena_outgoing_up",
                        "rate": 0.5,
                        "expires_round": 2,
                        "target": "SELF",
                    },
                ],
                "damage": {"type": "WEAPON", "coefficient": 2.0},
            }
        ]
        skill = parse_config(raw).teams[0].generals[0].skills[0]

        block = skill.prepare_effects
        self.assertIsNotNone(block)
        self.assertEqual(
            [state.state_id for state in block.states],
            ["sure_hit", "arena_outgoing_up"],
        )
        self.assertEqual(
            [ref.kind for ref in block.iter_effect_refs()], ["state", "state"]
        )
        self.assertIsNone(block.target_mode)

    def test_legacy_arena_modifiers_are_split_by_sign(self) -> None:
        cases = [
            ("arena_outgoing_mod", 0.2, "arena_outgoing_up"),
            ("arena_outgoing_mod", -0.3, "arena_outgoing_down"),
            ("arena_incoming_mod", 0.2, "arena_incoming_up"),
            ("arena_incoming_mod", -0.35, "arena_incoming_down"),
            ("arena_final_mod", 0.25, "arena_final_up"),
            ("arena_final_mod", -0.4, "arena_final_down"),
        ]
        for legacy_id, rate, expected_id in cases:
            with self.subTest(state_id=legacy_id, rate=rate):
                raw = minimal_config()
                raw["teams"][0]["generals"][0]["skills"] = [
                    {
                        "id": "legacy",
                        "type": "PASSIVE",
                        "target": "SELF",
                        "apply_states": [
                            {"state_id": legacy_id, "rate": rate}
                        ],
                    }
                ]
                state = parse_config(raw).teams[0].generals[0].skills[0].states[0]
                self.assertEqual(state.state_id, expected_id)
                self.assertAlmostEqual(state.rate, abs(rate))
                self.assertGreaterEqual(state.rate, 0.0)

    def test_effect_chance_is_parsed_for_all_states(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "nested_probability",
                "type": "PASSIVE",
                "target": "FIXED_ALL_ENEMIES",
                "apply_states": [
                    {
                        "state_id": "disarm",
                        "chance": 0.5,
                        "effect_chance": 0.35,
                        "expires_round": 2,
                    },
                    {
                        "state_id": "evasion",
                        "effect_chance": 0.25,
                        "expires_round": 2,
                    },
                    {
                        "state_id": "silence",
                        "effect_chance": 0.75,
                        "expires_round": 2,
                    },
                ],
            }
        ]
        states = parse_config(raw).teams[0].generals[0].skills[0].states
        self.assertEqual(states[0].chance, 0.5)
        self.assertEqual(states[0].effect_chance, 0.35)
        self.assertEqual(states[1].effect_chance, 0.25)
        self.assertEqual(states[2].effect_chance, 0.75)

        with self.assertRaisesRegex(ConfigError, "不能大于 1"):
            raw = minimal_config()
            raw["teams"][0]["generals"][0]["skills"] = [
                {
                    "id": "bad",
                    "type": "PASSIVE",
                    "target": "SELF",
                    "apply_states": [
                        {"state_id": "silence", "effect_chance": 1.2}
                    ],
                }
            ]
            parse_config(raw)

    def test_directional_arena_modifier_validation(self) -> None:
        def parse_one(state_id, **fields):
            raw = minimal_config()
            raw["teams"][0]["generals"][0]["skills"] = [
                {
                    "id": "modifier",
                    "type": "PASSIVE",
                    "target": "SELF",
                    "apply_states": [{"state_id": state_id, **fields}],
                }
            ]
            return parse_config(raw).teams[0].generals[0].skills[0].states[0]

        state = parse_one("arena_incoming_down", rate=0.3)
        self.assertEqual(state.state_id, "arena_incoming_down")
        self.assertEqual(state.rate, 0.3)

        # 四个最终方向都取绝对值，方向由 state_id 决定。
        for state_id in (
            "arena_final_up",
            "arena_final_down",
            "arena_final_incoming_up",
            "arena_final_incoming_down",
        ):
            with self.subTest(state_id=state_id):
                state = parse_one(state_id, rate=-0.2)
                self.assertEqual(state.rate, 0.2)

        with self.assertRaisesRegex(ConfigError, "必须提供 rate"):
            parse_one("arena_incoming_up")
        with self.assertRaisesRegex(ConfigError, "rate 必须是 >= 0"):
            parse_one("arena_outgoing_down", rate=-0.2)
        with self.assertRaisesRegex(ConfigError, "不能大于 0.99"):
            parse_one("arena_final_down", rate=1.2)

    def test_damage_type_is_parsed_for_all_arena_modifiers(self) -> None:
        def parse_one(state_id, **fields):
            raw = minimal_config()
            raw["teams"][0]["generals"][0]["skills"] = [
                {
                    "id": "modifier",
                    "type": "PASSIVE",
                    "target": "SELF",
                    "apply_states": [{"state_id": state_id, **fields}],
                }
            ]
            return parse_config(raw).teams[0].generals[0].skills[0].states[0]

        for state_id in (
            "arena_outgoing_up",
            "arena_outgoing_down",
            "arena_incoming_up",
            "arena_incoming_down",
            "arena_final_up",
            "arena_final_down",
            "arena_final_incoming_up",
            "arena_final_incoming_down",
        ):
            with self.subTest(state_id=state_id):
                state = parse_one(
                    state_id,
                    rate=0.3 if state_id.endswith("_down") else 0.2,
                    damage_type="weapon",
                )
                self.assertEqual(state.damage_type, "WEAPON")

        with self.assertRaisesRegex(ConfigError, "WEAPON.*STRATEGY"):
            parse_one("arena_incoming_down", rate=0.2, damage_type="ALL")
        with self.assertRaisesRegex(ConfigError, "只有 arena_*"):
            parse_one("sure_hit", damage_type="WEAPON")

    def test_activation_states_parse_scope_and_rate(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "activation",
                "type": "PASSIVE",
                "target": "SELF",
                "apply_states": [
                    {
                        "state_id": "arena_activation_up",
                        "rate": 0.15,
                        "skill_type": "assault",
                        "skill_slot": "learned_1",
                        "expires_round": 2,
                    },
                    {
                        "state_id": "arena_activation_down",
                        "rate": 0.2,
                        "skill_slot": 2,
                        "expires_round": 2,
                    },
                ],
            }
        ]
        states = parse_config(raw).teams[0].generals[0].skills[0].states
        self.assertEqual(states[0].state_id, "arena_activation_up")
        self.assertEqual(states[0].rate, 0.15)
        self.assertEqual(states[0].skill_type, "ASSAULT")
        self.assertEqual(states[0].skill_slot, "LEARNED_1")
        self.assertEqual(states[1].state_id, "arena_activation_down")
        self.assertEqual(states[1].skill_slot, "LEARNED_2")

    def test_activation_state_validation(self) -> None:
        def parse_one(state_id, **fields):
            raw = minimal_config()
            raw["teams"][0]["generals"][0]["skills"] = [
                {
                    "id": "activation",
                    "type": "PASSIVE",
                    "target": "SELF",
                    "apply_states": [{"state_id": state_id, **fields}],
                }
            ]
            return parse_config(raw).teams[0].generals[0].skills[0].states[0]

        with self.assertRaisesRegex(ConfigError, "必须提供 rate"):
            parse_one("arena_activation_up")
        with self.assertRaisesRegex(ConfigError, "rate 必须是 >= 0"):
            parse_one("arena_activation_up", rate=-0.1)
        with self.assertRaisesRegex(ConfigError, "不能大于 1.0"):
            parse_one("arena_activation_down", rate=1.5)
        with self.assertRaisesRegex(ConfigError, "ACTIVE / ASSAULT / ALL"):
            parse_one("arena_activation_up", rate=0.1, skill_type="PASSIVE")
        with self.assertRaisesRegex(ConfigError, "只有 arena_activation"):
            parse_one("sure_hit", rate=0.1, skill_type="ACTIVE")

    def test_effect_target_overrides_are_parsed(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "mixed",
                "type": "ACTIVE",
                "target": "FIXED_ALL_ENEMIES",
                "apply_states": [
                    {
                        "state_id": "sure_hit",
                        "expires_round": 2,
                        "target": "SELF",
                    },
                    {
                        "state_id": "disarm",
                        "expires_round": 1,
                        "target": "SINGLE_RANDOM_ENEMY",
                    },
                ],
                "damage": [
                    {
                        "type": "WEAPON",
                        "coefficient": 1.0,
                        "target": "FIXED_ALL_ENEMIES",
                    }
                ],
            }
        ]
        skill = parse_config(raw).teams[0].generals[0].skills[0]

        self.assertEqual(skill.damages[0].target_mode, "FIXED_ALL_ENEMIES")
        self.assertEqual(skill.states[0].target_mode, "SELF")
        self.assertEqual(skill.states[1].target_mode, "SINGLE_RANDOM_ENEMY")
        self.assertEqual(
            [ref.kind for ref in skill.iter_effect_refs()],
            ["damage", "state", "state"],
        )

    def test_effects_array_preserves_declaration_order(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "mixed",
                "type": "ACTIVE",
                "effects": [
                    {
                        "type": "state",
                        "state_id": "first_aid",
                        "heal_coefficient": 0.5,
                        "expires_round": 2,
                        "target": "SINGLE_RANDOM_ALLY",
                    },
                    {
                        "type": "state",
                        "state_id": "sure_hit",
                        "expires_round": 2,
                        "target": "SELF",
                    },
                    {
                        "type": "recovery",
                        "amount": 120,
                        "target": "FIXED_ALL_TEAM",
                    },
                    {
                        "type": "damage",
                        "damage_type": "WEAPON",
                        "coefficient": 1.5,
                        "target": "FIXED_ALL_ENEMIES",
                    },
                ],
            }
        ]
        skill = parse_config(raw).teams[0].generals[0].skills[0]

        self.assertEqual(
            [(ref.kind, ref.index) for ref in skill.iter_effect_refs()],
            [
                ("state", 0),
                ("state", 1),
                ("recovery", 0),
                ("damage", 0),
            ],
        )
        self.assertEqual(skill.states[0].target_mode, "SINGLE_RANDOM_ALLY")
        self.assertEqual(skill.states[1].target_mode, "SELF")
        self.assertEqual(skill.recoveries[0].amount, 120)
        self.assertEqual(skill.recoveries[0].target_mode, "FIXED_ALL_TEAM")
        self.assertEqual(skill.damages[0].target_mode, "FIXED_ALL_ENEMIES")
        self.assertEqual(skill.damages[0].coefficient, 1.5)

    def test_effects_cannot_mix_with_legacy_fields(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "mixed",
                "type": "ACTIVE",
                "effects": [
                    {
                        "type": "damage",
                        "damage_type": "WEAPON",
                        "coefficient": 1.0,
                    }
                ],
                "damage": {"type": "WEAPON", "coefficient": 1.0},
            }
        ]
        with self.assertRaisesRegex(ConfigError, "不能与"):
            parse_config(raw)

    def test_per_effect_target_requires_active_skill(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": "bad",
                "type": "PASSIVE",
                "apply_states": [
                    {"state_id": "sure_hit", "target": "SELF"}
                ],
            }
        ]
        with self.assertRaisesRegex(ConfigError, "只有 ACTIVE"):
            parse_config(raw)

    def test_bond_can_be_state_only(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"].append(
            {
                "name": "丁",
                "position": "DEPUTY_1",
                "troops": 900,
                "attack": 180,
                "defense": 90,
                "speed": 90,
            }
        )
        raw["bonds"] = [
            {
                "id": "state-bond",
                "members": ["甲", "丁"],
                "apply_states": [{"state_id": "barrier"}],
            }
        ]
        config = parse_config(raw)
        self.assertEqual(len(config.bonds[0].apply_states), 1)
        self.assertEqual(config.bonds[0].apply_states[0].state_id, "barrier")

    def test_inherent_and_carried_skills_use_fixed_slots(self) -> None:
        raw = minimal_config()
        general = raw["teams"][0]["generals"][0]
        general["inherent_skill"] = {
            "id": "own",
            "type": "ACTIVE",
            "damage": {"type": "WEAPON", "coefficient": 1.0},
        }
        general["carried_skills"] = [
            {
                "id": "carried_1",
                "type": "ACTIVE",
                "damage": {"type": "WEAPON", "coefficient": 1.0},
            },
            {
                "id": "carried_2",
                "type": "ACTIVE",
                "damage": {"type": "WEAPON", "coefficient": 1.0},
            },
        ]
        parsed = parse_config(raw).teams[0].generals[0]

        self.assertEqual(parsed.inherent_skill.skill_id, "own")
        self.assertEqual(
            [skill.skill_id for skill in parsed.carried_skills],
            ["carried_1", "carried_2"],
        )
        self.assertEqual(
            [skill.skill_id for skill in parsed.skills],
            ["own", "carried_1", "carried_2"],
        )
        self.assertEqual([slot for slot, _ in parsed.slot_skills()], [0, 1, 2])

    def test_carried_skills_are_limited_to_two(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["carried_skills"] = [
            {
                "id": f"carried_{i}",
                "type": "ACTIVE",
                "damage": {"type": "WEAPON", "coefficient": 1.0},
            }
            for i in range(3)
        ]
        with self.assertRaisesRegex(ConfigError, "最多 2 个携带战法"):
            parse_config(raw)

    def test_skill_shorthand_and_explicit_slots_cannot_be_mixed(self) -> None:
        raw = minimal_config()
        general = raw["teams"][0]["generals"][0]
        general["skills"] = [
            {
                "id": "shorthand_inherent",
                "type": "ACTIVE",
                "damage": {"type": "WEAPON", "coefficient": 1.0},
            }
        ]
        general["carried_skills"] = [
            {
                "id": "explicit_carried",
                "type": "ACTIVE",
                "damage": {"type": "WEAPON", "coefficient": 1.0},
            }
        ]
        with self.assertRaisesRegex(ConfigError, "不能与"):
            parse_config(raw)

    def test_legacy_skills_shorthand_maps_to_inherent_plus_carried(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["skills"] = [
            {
                "id": f"legacy_{i}",
                "type": "ACTIVE",
                "damage": {"type": "WEAPON", "coefficient": 1.0},
            }
            for i in range(3)
        ]
        parsed = parse_config(raw).teams[0].generals[0]

        self.assertEqual(parsed.inherent_skill.skill_id, "legacy_0")
        self.assertEqual(
            [skill.skill_id for skill in parsed.carried_skills],
            ["legacy_1", "legacy_2"],
        )
        self.assertEqual([slot for slot, _ in parsed.slot_skills()], [0, 1, 2])

    def test_missing_inherent_skill_keeps_carried_slot_numbers(self) -> None:
        raw = minimal_config()
        raw["teams"][0]["generals"][0]["carried_skills"] = [
            {
                "id": f"carried_{i}",
                "type": "ACTIVE",
                "damage": {"type": "WEAPON", "coefficient": 1.0},
            }
            for i in range(2)
        ]
        parsed = parse_config(raw).teams[0].generals[0]

        self.assertIsNone(parsed.inherent_skill)
        self.assertEqual([slot for slot, _ in parsed.slot_skills()], [1, 2])

    def test_base_keeps_template_inherent_skill(self) -> None:
        raw = minimal_config()
        raw["general_library"] = {
            "tpl": {
                "name": "模板将",
                "position": "COMMANDER",
                "troops": 1000,
                "attack": 200,
                "defense": 100,
                "speed": 100,
                "skills": [
                    {
                        "id": "tpl_inherent",
                        "type": "ACTIVE",
                        "damage": {"type": "WEAPON", "coefficient": 1.0},
                    }
                ],
            }
        }
        raw["teams"][0]["generals"][0] = {
            "base": "tpl",
            "carried_skills": [
                {
                    "id": "base_carried",
                    "type": "ACTIVE",
                    "damage": {"type": "WEAPON", "coefficient": 1.0},
                }
            ],
        }
        parsed = parse_config(raw).teams[0].generals[0]

        self.assertEqual(parsed.inherent_skill.skill_id, "tpl_inherent")
        self.assertEqual(
            [skill.skill_id for skill in parsed.carried_skills], ["base_carried"]
        )


if __name__ == "__main__":
    unittest.main()
