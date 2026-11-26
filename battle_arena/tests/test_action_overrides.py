# -*- coding:utf-8 -*-
"""conditional 分支 overrides 参数覆盖（2026-11-19）。

覆盖口径：
- 解析：``overrides`` 以动作序号（1 起）为键，把字段浅合并进 conditional
  顶层 ``actions`` 模板后重新解析为 ``patched_actions``；序号越界/非数字/
  覆盖 ``type``/与分支自带 ``actions`` 并用/缺模板/空映射均报 ``ConfigError``；
- 执行：命中带 ``overrides`` 的分支时执行 patched 动作，其余分支执行
  模板动作（藤甲兵/先登死士/飞熊军"分支仅差一个参数"写法）。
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


if __name__ == "__main__":
    unittest.main()
