# -*- coding:utf-8 -*-
"""触发条件 all/any 条件组（2026-11-20）。

覆盖口径：
- 解析：``conditions.all``（组内 AND）/ ``conditions.any``（组内 OR），
  组内项为扁平条件字典；嵌套组、空组项、无已知字段的组项均报
  ``ConfigError``；扁平字段与组之间仍是 AND；
- 执行：以 STATE_STACKS_REACHED 双计数状态为探针——``any`` 任一状态
  达到层数阈值即触发（七进七出合并写法），``all`` 需全部满足。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import ConfigError, parse_config, parse_skill_spec

_SPECIAL_STATES = {
    "probe_stack_a": {
        "name": "计数甲（测试）",
        "side": "buff",
        "effects": [{"kind": "damage_taken_up", "rate": 0.0}],
    },
    "probe_stack_b": {
        "name": "计数乙（测试）",
        "side": "buff",
        "effects": [{"kind": "damage_taken_up", "rate": 0.0}],
    },
    "probe_result": {
        "name": "结果探针（测试）",
        "side": "buff",
        "effects": [{"kind": "damage_taken_up", "rate": 0.0}],
    },
}


def _stack_entry(state_id):
    # 注意：STATE_STACKS_REACHED 只在层数达到状态自身 max_stacks 时派发，
    # 因此探针的 max_stacks 与触发条件 stack_threshold 一致（=2）。
    return {
        "type": "state",
        "state_id": state_id,
        "target": "SELF",
        "duration": 99,
        "removable": False,
        "stack_mode": "instance",
        "max_stacks": 2,
    }


def _stacker_skill(*, count_a=1, count_b=1):
    return {
        "id": "probe_stacker",
        "type": "PASSIVE",
        "triggers": [
            {
                "event": "PRE_BATTLE_SKILL",
                "chance": 1.0,
                "actions": [_stack_entry("probe_stack_a")] * count_a
                + [_stack_entry("probe_stack_b")] * count_b,
            }
        ],
    }


def _reached_trigger_skill(*, conditions):
    return {
        "id": "probe_reached",
        "type": "PASSIVE",
        "triggers": [
            {
                "event": "STATE_STACKS_REACHED",
                "chance": 1.0,
                "conditions": conditions,
                "actions": [
                    {
                        "type": "state",
                        "state_id": "probe_result",
                        "target": "SELF",
                        "duration": 99,
                        "removable": False,
                    }
                ],
            }
        ],
    }


def _stack_conditions(state_id):
    return {"stack_state_id": state_id, "stack_threshold": 2}


class ConditionGroupParseTests(unittest.TestCase):
    """all/any 解析与校验。"""

    def _parse(self, conditions):
        return parse_skill_spec(
            _reached_trigger_skill(conditions=conditions), "$.probe"
        )

    def test_any_group_parses_flat_items(self) -> None:
        spec = self._parse({"any": [_stack_conditions("probe_stack_a")]})
        self.assertEqual(len(spec.triggers[0].conditions.any_groups), 1)
        group = spec.triggers[0].conditions.any_groups[0]
        self.assertEqual(group.stack_state_id, "probe_stack_a")
        self.assertEqual(group.stack_threshold, 2)
        self.assertEqual(spec.triggers[0].conditions.all_groups, ())

    def test_all_group_and_flat_coexist(self) -> None:
        spec = self._parse(
            {
                "min_round": 2,
                "all": [_stack_conditions("probe_stack_a")],
                "any": [_stack_conditions("probe_stack_b")],
            }
        )
        conditions = spec.triggers[0].conditions
        self.assertEqual(conditions.min_round, 2)
        self.assertEqual(len(conditions.all_groups), 1)
        self.assertEqual(len(conditions.any_groups), 1)

    def test_nested_group_fails(self) -> None:
        with self.assertRaises(ConfigError):
            self._parse({"any": [{"all": [_stack_conditions("probe_stack_a")]}]})

    def test_empty_group_item_fails(self) -> None:
        with self.assertRaises(ConfigError):
            self._parse({"any": [{}]})

    def test_unknown_only_group_item_fails(self) -> None:
        with self.assertRaises(ConfigError):
            self._parse({"any": [{"not_a_condition": 1}]})


class ConditionGroupBattleTests(unittest.TestCase):
    """all/any 战斗执行（STATE_STACKS_REACHED 探针）。"""

    def _battle(self, *, count_a, count_b, conditions):
        config = {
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
                            "skills": [
                                _stacker_skill(count_a=count_a, count_b=count_b),
                                _reached_trigger_skill(conditions=conditions),
                            ],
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
                        }
                    ],
                },
            ],
        }
        battle = build_battle(parse_config(config), seed=0)
        battle.run()
        return battle

    def _result_events(self, battle):
        return [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("state_id") == "probe_result"
        ]

    def test_any_group_fires_when_one_state_reaches_threshold(self) -> None:
        battle = self._battle(
            count_a=2,
            count_b=1,
            conditions={
                "any": [
                    _stack_conditions("probe_stack_a"),
                    _stack_conditions("probe_stack_b"),
                ]
            },
        )
        self.assertEqual(len(self._result_events(battle)), 1)

    def test_any_group_does_not_fire_below_thresholds(self) -> None:
        battle = self._battle(
            count_a=1,
            count_b=1,
            conditions={
                "any": [
                    _stack_conditions("probe_stack_a"),
                    _stack_conditions("probe_stack_b"),
                ]
            },
        )
        self.assertFalse(self._result_events(battle))

    def test_all_group_requires_every_state(self) -> None:
        battle = self._battle(
            count_a=2,
            count_b=1,
            conditions={
                "all": [
                    _stack_conditions("probe_stack_a"),
                    _stack_conditions("probe_stack_b"),
                ]
            },
        )
        self.assertFalse(self._result_events(battle))

        battle = self._battle(
            count_a=2,
            count_b=2,
            conditions={
                "all": [
                    _stack_conditions("probe_stack_a"),
                    _stack_conditions("probe_stack_b"),
                ]
            },
        )
        self.assertEqual(len(self._result_events(battle)), 1)


if __name__ == "__main__":
    unittest.main()
