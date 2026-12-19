# -*- coding:utf-8 -*-
"""conditional 分支 overrides 参数覆盖（2026-11-19；v5.16 扩展嵌套寻址与删除）。

覆盖口径：
- 解析：``overrides`` 以动作序号（1 起）为键，把字段浅合并进 conditional
  顶层 ``actions`` 模板后重新解析为 ``patched_actions``；序号越界/非数字/
  覆盖 ``type``/与分支自带 ``actions`` 并用/缺模板/空映射均报 ``ConfigError``；
- 执行：命中带 ``overrides`` 的分支时执行 patched 动作，其余分支执行
  模板动作（藤甲兵/先登死士/飞熊军"分支仅差一个参数"写法）。
- v5.16：键可以带路径（``"1.follow_up[1]"``、``"1.rate_scaling"``），补丁值为
  ``null`` 表示删除被寻址的对象（整条动作 / 一个键 / 列表元素）；模板深拷贝，
  嵌套补丁不污染模板；删除按原模板位置解析，不串位。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import ConfigError, parse_config, parse_skill_spec

_SPECIAL_STATES = {
    "probe_a": {
        "name": "探针甲（测试）",
        "side": "buff",
        "effects": [{"kind": "damage_taken_up", "rate": 0.0}],
    },
    "probe_b": {
        "name": "探针乙（测试）",
        "side": "buff",
        "effects": [{"kind": "damage_taken_up", "rate": 0.0}],
    },
}


def _conditional_skill(*, branches, template_state="probe_a", rate=0.16):
    return {
        "id": "probe_skill",
        "type": "PASSIVE",
        "triggers": [
            {
                "event": "PRE_BATTLE_SKILL",
                "chance": 1.0,
                "actions": [
                    {
                        "type": "conditional",
                        "iterate": "SELF",
                        "actions": [
                            {
                                "type": "state",
                                "state_id": template_state,
                                "target": "SELF",
                                "duration": 99,
                                "removable": False,
                                "rate": rate,
                            }
                        ],
                        "branches": branches,
                    }
                ],
            }
        ],
    }


def _parse(branches, *, template_state="probe_a", rate=0.16):
    skill = _conditional_skill(
        branches=branches, template_state=template_state, rate=rate
    )
    return parse_skill_spec(skill, "$.probe")


class OverrideParseTests(unittest.TestCase):
    """overrides 解析与校验。"""

    def test_overrides_build_patched_actions(self) -> None:
        branches = _parse(
            [
                {
                    "conditions": {"owner_names": ["甲"]},
                    "retarget": True,
                    "overrides": {"1": {"rate": 0.2}},
                },
                {"retarget": True},
            ]
        ).triggers[0].actions[0].branches
        self.assertIsNone(branches[1].patched_actions)
        patched = branches[0].patched_actions
        self.assertIsNotNone(patched)
        self.assertEqual(len(patched), 1)
        self.assertEqual(patched[0].state_id, "probe_a")
        self.assertEqual(patched[0].rate, 0.2)

    def test_overrides_sparse_key_targets_second_action(self) -> None:
        skill = {
            "id": "probe_skill_multi",
            "type": "PASSIVE",
            "triggers": [
                {
                    "event": "PRE_BATTLE_SKILL",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "conditional",
                            "iterate": "SELF",
                            "actions": [
                                {
                                    "type": "state",
                                    "state_id": "probe_a",
                                    "target": "SELF",
                                    "duration": 99,
                                    "removable": False,
                                    "rate": 0.1,
                                },
                                {
                                    "type": "state",
                                    "state_id": "probe_b",
                                    "target": "SELF",
                                    "duration": 99,
                                    "removable": False,
                                    "rate": 0.2,
                                },
                            ],
                            "branches": [
                                {
                                    "overrides": {"2": {"rate": 0.3}},
                                }
                            ],
                        }
                    ],
                }
            ],
        }
        branch = parse_skill_spec(skill, "$.probe").triggers[0].actions[
            0
        ].branches[0]
        patched = branch.patched_actions
        self.assertEqual(patched[0].state_id, "probe_a")
        self.assertEqual(patched[0].rate, 0.1)
        self.assertEqual(patched[1].state_id, "probe_b")
        self.assertEqual(patched[1].rate, 0.3)

    def test_overrides_out_of_range_key_fails(self) -> None:
        with self.assertRaises(ConfigError):
            _parse([{"overrides": {"2": {"rate": 0.2}}}])

    def test_overrides_non_numeric_key_fails(self) -> None:
        with self.assertRaises(ConfigError):
            _parse([{"overrides": {"first": {"rate": 0.2}}}])

    def test_overrides_type_forbidden(self) -> None:
        with self.assertRaises(ConfigError):
            _parse([{"overrides": {"1": {"type": "damage"}}}])

    def test_overrides_without_template_fails(self) -> None:
        skill = _conditional_skill(branches=[{"overrides": {"1": {"rate": 0.2}}}])
        del skill["triggers"][0]["actions"][0]["actions"]
        with self.assertRaises(ConfigError):
            parse_skill_spec(skill, "$.probe")

    def test_overrides_with_branch_actions_fails(self) -> None:
        with self.assertRaises(ConfigError):
            _parse(
                [
                    {
                        "actions": [
                            {
                                "type": "state",
                                "state_id": "probe_b",
                                "target": "SELF",
                                "duration": 99,
                                "removable": False,
                            }
                        ],
                        "overrides": {"1": {"rate": 0.2}},
                    }
                ]
            )

    def test_overrides_empty_patch_fails(self) -> None:
        with self.assertRaises(ConfigError):
            _parse([{"overrides": {"1": {}}}])


class OverrideBattleTests(unittest.TestCase):
    """overrides 战斗执行：命中分支执行 patched 动作，其余执行模板。"""

    def _config(self, skill_id, *, branch_owner="甲"):
        branches = [
            {
                "conditions": {"owner_names": [branch_owner]},
                "retarget": True,
                "overrides": {"1": {"state_id": "probe_b"}},
            },
            {"retarget": True},
        ]
        skill = _conditional_skill(branches=branches)
        skill["id"] = skill_id
        return parse_config(
            {
                "special_states": _SPECIAL_STATES,
                "teams": [
                    {
                        "team_id": "A",
                        "generals": [
                            {
                                "name": "甲",
                                "position": "COMMANDER",
                                "troops": 1000,
                                "attack": 100,
                                "defense": 100,
                                "speed": 101,
                                "intelligence": 100,
                                "skills": [skill],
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
                                "attack": 100,
                                "defense": 100,
                                "speed": 100,
                                "intelligence": 100,
                                "skills": [skill],
                            }
                        ],
                    },
                ],
            }
        )

    def _state_events(self, battle, state_id):
        return [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("state_id") == state_id
        ]

    def test_matched_branch_executes_patched_action(self) -> None:
        battle = build_battle(self._config("probe_a_team"), seed=0)
        battle.run()
        # 甲命中 owner_names 分支 → 探针乙（覆盖后的 state_id）；
        # 乙名字不在名单 → 回退模板探针甲。
        self.assertEqual(
            [event.target_id for event in self._state_events(battle, "probe_b")],
            ["A1"],
        )
        self.assertEqual(
            [event.target_id for event in self._state_events(battle, "probe_a")],
            ["B1"],
        )

    def test_template_branch_executes_when_name_not_matched(self) -> None:
        battle = build_battle(self._config("probe_b_team", branch_owner="丙"), seed=0)
        battle.run()
        # 名单里写的是"丙"，甲/乙都不在名单 → 全部走模板探针甲。
        self.assertEqual(
            sorted(event.target_id for event in self._state_events(battle, "probe_a")),
            ["A1", "B1"],
        )
        self.assertFalse(self._state_events(battle, "probe_b"))


def _follow_state(state_id, rate, **extra):
    return {
        "type": "state",
        "state_id": state_id,
        "duration": 2,
        "removable": True,
        "rate": rate,
        "rate_scaling": {"attribute": "INTELLIGENCE", "a": 100, "b": 200, "c": 1},
        **extra,
    }


def _nested_skill(*, branches, actions=None, target="SINGLE_RANDOM_ENEMY"):
    """ACTIVE 战法：conditional 模板缺省是 1 个伤害 + 2 个附加状态。"""
    if actions is None:
        actions = [
            {
                "type": "damage",
                "damage_type": "STRATEGY",
                "coefficient": 0.1,
                "target": "SINGLE_RANDOM_ENEMY",
                "follow_up": [
                    _follow_state("probe_a", 0.1),
                    _follow_state("probe_b", 0.2),
                ],
            }
        ]
    return {
        "id": "probe_nested",
        "type": "ACTIVE",
        "activation_chance": 1.0,
        "target": target,
        "actions": [
            {
                "type": "conditional",
                "iterate": "SELF",
                "actions": actions,
                "branches": branches,
            }
        ],
    }


def _nested_parse(branches, actions=None):
    return parse_skill_spec(
        _nested_skill(branches=branches, actions=actions), "$.probe"
    ).actions[0]


class NestedOverrideParseTests(unittest.TestCase):
    """v5.16：带路径的键（嵌套寻址）与 null 删除。"""

    def test_list_element_override_merges_in_place(self) -> None:
        spec = _nested_parse(
            [{"overrides": {"1.follow_up[1]": {"rate": 0.5}}}]
        )
        patched = spec.branches[0].patched_actions
        first = patched[0].follow_up[0]
        self.assertEqual((first.state_id, first.rate), ("probe_a", 0.5))
        # 没写到的字段原样保留。
        self.assertEqual(first.rate_scaling.attribute, "INTELLIGENCE")
        self.assertEqual(patched[0].follow_up[1].rate, 0.2)

    def test_dict_key_override_merges_in_place(self) -> None:
        spec = _nested_parse(
            [{"overrides": {"1.follow_up[1].rate_scaling": {"a": 300}}}]
        )
        scaling = spec.branches[0].patched_actions[0].follow_up[0].rate_scaling
        self.assertEqual((scaling.a, scaling.b, scaling.c), (300, 200, 1))

    def test_null_deletes_key(self) -> None:
        spec = _nested_parse([{"overrides": {"1": {"follow_up": None}}}])
        self.assertEqual(spec.branches[0].patched_actions[0].follow_up, ())

    def test_null_deletes_list_element(self) -> None:
        spec = _nested_parse([{"overrides": {"1.follow_up[1]": None}}])
        follow_up = spec.branches[0].patched_actions[0].follow_up
        self.assertEqual([state.state_id for state in follow_up], ["probe_b"])

    def test_null_deletes_whole_action(self) -> None:
        actions = [
            {"type": "state", "state_id": "probe_a", "target": "SELF",
             "duration": 2, "removable": True},
            {"type": "state", "state_id": "probe_b", "target": "SELF",
             "duration": 2, "removable": True},
        ]
        spec = _nested_parse([{"overrides": {"1": None}}], actions)
        patched = spec.branches[0].patched_actions
        self.assertEqual([state.state_id for state in patched], ["probe_b"])

    def test_nested_deletions_keep_original_positions(self) -> None:
        # 删第 1、3 个附加状态：第 3 个按原模板位置寻址，不受第 1 个已删影响。
        actions = [
            {
                "type": "damage",
                "damage_type": "STRATEGY",
                "coefficient": 0.1,
                "target": "SINGLE_RANDOM_ENEMY",
                "follow_up": [
                    _follow_state("probe_a", 0.1),
                    _follow_state("probe_b", 0.2),
                    _follow_state("probe_a", 0.3),
                ],
            }
        ]
        spec = _nested_parse(
            [{"overrides": {"1.follow_up[1]": None, "1.follow_up[3]": None}}],
            actions,
        )
        follow_up = spec.branches[0].patched_actions[0].follow_up
        self.assertEqual(
            [(state.state_id, state.rate) for state in follow_up],
            [("probe_b", 0.2)],
        )

    def test_action_deletion_does_not_shift_later_keys(self) -> None:
        # 删第 1 条动作、再改第 2 条：第 2 条按原模板位置寻址。
        actions = [
            {"type": "state", "state_id": "probe_a", "target": "SELF",
             "duration": 2, "removable": True},
            {"type": "state", "state_id": "probe_b", "target": "SELF",
             "duration": 2, "removable": True, "rate": 0.1},
        ]
        spec = _nested_parse(
            [{"overrides": {"1": None, "2": {"rate": 0.9}}}], actions
        )
        patched = spec.branches[0].patched_actions
        self.assertEqual(len(patched), 1)
        self.assertEqual((patched[0].state_id, patched[0].rate), ("probe_b", 0.9))

    def test_template_is_not_polluted(self) -> None:
        skill = _nested_skill(
            branches=[
                {
                    "conditions": {"max_round": 1},
                    "overrides": {
                        "1.follow_up[1]": {"rate": 0.5},
                        "1.follow_up[1].rate_scaling": {"a": 300},
                        "1.follow_up[2]": None,
                    },
                },
                {},
            ]
        )
        spec = parse_skill_spec(skill, "$.probe").actions[0]
        self.assertIsNone(spec.branches[1].patched_actions)
        template_first = spec.template_actions[0].follow_up[0]
        self.assertEqual(template_first.rate, 0.1)
        self.assertEqual(template_first.rate_scaling.a, 100)
        self.assertEqual(len(spec.template_actions[0].follow_up), 2)
        # 条目的原始字典也没被改写。
        raw_first = skill["actions"][0]["actions"][0]["follow_up"][0]
        self.assertEqual(raw_first["rate"], 0.1)
        self.assertEqual(raw_first["rate_scaling"]["a"], 100)
        self.assertEqual(len(skill["actions"][0]["actions"][0]["follow_up"]), 2)

    def test_bad_key_format_fails(self) -> None:
        for key in ("first", "1.", "1.follow_up[]", "1..x", "1.follow_up[1]x", "0"):
            with self.subTest(key=key), self.assertRaises(ConfigError):
                _nested_parse([{"overrides": {key: {"rate": 0.5}}}])

    def test_missing_field_fails(self) -> None:
        with self.assertRaisesRegex(ConfigError, "没有 nope 字段"):
            _nested_parse([{"overrides": {"1.nope": {"a": 1}}}])

    def test_index_on_non_list_fails(self) -> None:
        with self.assertRaisesRegex(ConfigError, "不是列表"):
            _nested_parse([{"overrides": {"1.coefficient[1]": {"a": 1}}}])

    def test_nested_index_out_of_range_fails(self) -> None:
        with self.assertRaisesRegex(ConfigError, "超出范围 1..2"):
            _nested_parse([{"overrides": {"1.follow_up[3]": {"rate": 0.5}}}])

    def test_patch_on_non_object_fails(self) -> None:
        with self.assertRaisesRegex(ConfigError, "不能用对象补丁覆盖"):
            _nested_parse([{"overrides": {"1.coefficient": {"x": 1}}}])
        with self.assertRaisesRegex(ConfigError, "不能用 .x 寻址"):
            _nested_parse([{"overrides": {"1.coefficient.x": {"y": 1}}}])

    def test_nested_type_override_forbidden(self) -> None:
        with self.assertRaisesRegex(ConfigError, "不允许覆盖 type"):
            _nested_parse([{"overrides": {"1.follow_up[1]": {"type": "damage"}}}])

    def test_delete_all_actions_fails(self) -> None:
        with self.assertRaisesRegex(ConfigError, "不能删除全部模板动作"):
            _nested_parse([{"overrides": {"1": None}}])


class NestedOverrideBattleTests(unittest.TestCase):
    """v5.16：战斗里嵌套补丁生效，被删除的键 / 动作不执行。"""

    def _battle(self, skill, seed=0):
        config = parse_config(
            {
                "special_states": _SPECIAL_STATES,
                "teams": [
                    {
                        "team_id": "A",
                        "generals": [
                            {
                                "name": "甲",
                                "position": "COMMANDER",
                                "troops": 100000,
                                "attack": 100,
                                "defense": 100,
                                "speed": 300,
                                "intelligence": 100,
                                "skills": [skill],
                            }
                        ],
                    },
                    {
                        "team_id": "B",
                        "generals": [
                            {
                                "name": "乙",
                                "position": "COMMANDER",
                                "troops": 100000,
                                "attack": 100,
                                "defense": 100,
                                "speed": 100,
                                "intelligence": 100,
                            }
                        ],
                    },
                ],
            }
        )
        return build_battle(config, seed=seed)

    @staticmethod
    def _applied_rounds(battle, state_id):
        return [
            event.round_no
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("state_id") == state_id
        ]

    def test_nested_chance_override_applies_in_matching_round_only(self) -> None:
        # 模板的附加状态 chance 0（永不施加）；首回合分支用嵌套补丁改成必中。
        actions = [
            {
                "type": "damage",
                "damage_type": "STRATEGY",
                "coefficient": 0.1,
                "target": "SINGLE_RANDOM_ENEMY",
                "follow_up": [_follow_state("probe_a", 0.1, chance=0.0)],
            }
        ]
        skill = _nested_skill(
            actions=actions,
            branches=[
                {
                    "conditions": {"max_round": 1},
                    "overrides": {"1.follow_up[1]": {"chance": 1.0}},
                },
                {},
            ],
        )
        battle = self._battle(skill)
        battle.run()
        self.assertEqual(self._applied_rounds(battle, "probe_a"), [1])

    def test_deleted_follow_up_is_not_executed(self) -> None:
        skill = _nested_skill(
            branches=[
                {"conditions": {"max_round": 1},
                 "overrides": {"1": {"follow_up": None}}},
                {},
            ]
        )
        battle = self._battle(skill)
        battle.run()
        rounds_a = self._applied_rounds(battle, "probe_a")
        rounds_b = self._applied_rounds(battle, "probe_b")
        self.assertNotIn(1, rounds_a)
        self.assertNotIn(1, rounds_b)
        self.assertIn(2, rounds_a)
        self.assertIn(2, rounds_b)

    def test_deleted_action_is_not_executed(self) -> None:
        actions = [
            {"type": "state", "state_id": "probe_a", "target": "SELF",
             "duration": 1, "removable": True},
            {"type": "state", "state_id": "probe_b", "target": "SELF",
             "duration": 1, "removable": True},
        ]
        skill = _nested_skill(
            actions=actions,
            target="SELF",
            branches=[
                {"conditions": {"max_round": 1}, "overrides": {"1": None}},
                {},
            ],
        )
        battle = self._battle(skill)
        battle.run()
        self.assertNotIn(1, self._applied_rounds(battle, "probe_a"))
        self.assertIn(1, self._applied_rounds(battle, "probe_b"))
        self.assertIn(2, self._applied_rounds(battle, "probe_a"))


class DotCollectionTests(unittest.TestCase):
    """builder 收集 DOT 伤害类型覆盖时，要走到分支 overrides 合并后的动作与
    damage 的 follow_up（v5.16 之前这两条路施加的持续伤害状态被漏收）。"""

    def test_patched_and_follow_up_states_are_collected(self) -> None:
        from sgs_v2.battle_core.enums import DamageType

        skill = {
            "id": "probe_dot",
            "type": "PASSIVE",
            "triggers": [
                {
                    "event": "PRE_BATTLE_SKILL",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "conditional",
                            "iterate": "SELF",
                            "actions": [
                                {"type": "state", "state_id": "burn",
                                 "target": "SELF", "duration": 2,
                                 "removable": True}
                            ],
                            "branches": [
                                {"overrides": {"1": {"damage_type": "WEAPON"}}}
                            ],
                        }
                    ],
                },
                {
                    "event": "PRE_BATTLE_SKILL",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "damage",
                            "damage_type": "STRATEGY",
                            "coefficient": 0.0,
                            "target": "SELF",
                            "follow_up": [
                                {"type": "state", "state_id": "flood",
                                 "duration": 2, "removable": True,
                                 "damage_type": "WEAPON"}
                            ],
                        }
                    ],
                },
            ],
        }
        config = parse_config(
            {
                "special_states": _SPECIAL_STATES,
                "teams": [
                    {
                        "team_id": "A",
                        "generals": [
                            {"name": "甲", "position": "COMMANDER", "troops": 1000,
                             "attack": 100, "defense": 100, "speed": 101,
                             "intelligence": 100, "skills": [skill]}
                        ],
                    },
                    {
                        "team_id": "B",
                        "generals": [
                            {"name": "乙", "position": "COMMANDER", "troops": 1000,
                             "attack": 100, "defense": 100, "speed": 100,
                             "intelligence": 100}
                        ],
                    },
                ],
            }
        )
        battle = build_battle(config, seed=0)
        self.assertEqual(
            battle.context.metadata["arena_dot_damage_types"],
            {"probe_dot:burn": DamageType.WEAPON,
             "probe_dot:flood": DamageType.WEAPON},
        )


if __name__ == "__main__":
    unittest.main()
