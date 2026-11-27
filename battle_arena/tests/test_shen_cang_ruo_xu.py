# -*- coding: utf-8 -*-
"""深藏若虚（shen_cang_ruo_xu）完整实现回归（2026-11-23）。

官方口径：每回合治疗自身 1-3 次（治疗率 39% 受智力）；35% 概率使自身 1 回合
受伤降低 20%（受智力影响），行动时处于控制状态则减伤幅度基础值提升至 35%。
触发器级条件 source_has_control_state / source_not_has_control_state 分支。
"""

import unittest

from battle_arena.config import parse_config
from battle_arena.builder import build_battle

CONTROL_SAMPLE = [
    "stun",
    "silence",
    "disarm",
    "confusion",
    "weakness",
    "healing_ban",
    "taunt",
    "false_report",
    "provoke",
    "equipment_disable",
    "capture",
]


def _config(extra_states):
    return {
        "max_rounds": 1,
        "teams": [
            {
                "name": "A",
                "generals": [
                    {
                        "name": "曹宇",
                        "position": "COMMANDER",
                        "troops": 10000,
                        "attack": 100,
                        "defense": 300,
                        "speed": 100,
                        "intelligence": 100,
                        "charisma": 100,
                        "politics": 100,
                        "inherent_skill": {
                            "id": "shen_cang_probe",
                            "name": "深藏若虚探针",
                            "type": "PASSIVE",
                            "target": "SELF",
                            "triggers": [
                                {
                                    "event": "BATTLE_START",
                                    "chance": 1.0,
                                    "actions": [
                                        {
                                            "type": "state",
                                            "state_id": state_id,
                                            "rate": 0.2,
                                            "target": "SELF",
                                            "duration": 5,
                                        }
                                        for state_id in extra_states
                                    ],
                                },
                                {
                                    "event": "UNIT_HEALED",
                                    "chance": 1.0,
                                    "conditions": {"subject_side": "SELF"},
                                    "actions": [
                                        {
                                            "type": "state",
                                            "state_id": "arena_outgoing_up",
                                            "rate": 0.0,
                                            "target": "SELF",
                                            "duration": 99,
                                            "stack_mode": "accumulate",
                                            "max_stacks": 10,
                                            "removable": False,
                                        }
                                    ],
                                },
                                {
                                    "event": "ACTION_START_SKILLS",
                                    "chance": 1.0,
                                    "actions": [
                                        {
                                            "type": "repeat",
                                            "min": 1,
                                            "max": 3,
                                            "actions": [
                                                {
                                                    "type": "recovery",
                                                    "attribute": "INTELLIGENCE",
                                                    "target": "SELF",
                                                    "heal_coefficient": 0.39,
                                                }
                                            ],
                                        }
                                    ],
                                },
                                {
                                    "event": "ACTION_START_SKILLS",
                                    "chance": 1.0,
                                    "conditions": {
                                        "source_not_has_control_state": True
                                    },
                                    "actions": [
                                        {
                                            "type": "state",
                                            "state_id": "arena_incoming_down",
                                            "rate": 0.2,
                                            "duration": 1,
                                            "removable": False,
                                            "target": "SELF",
                                        }
                                    ],
                                },
                                {
                                    "event": "ACTION_START_SKILLS",
                                    "chance": 1.0,
                                    "conditions": {
                                        "source_has_control_state": True
                                    },
                                    "actions": [
                                        {
                                            "type": "state",
                                            "state_id": "arena_incoming_down",
                                            "rate": 0.35,
                                            "duration": 1,
                                            "removable": False,
                                            "target": "SELF",
                                        }
                                    ],
                                },
                            ],
                        },
                    }
                ],
            },
            {
                "name": "B",
                "generals": [
                    {
                        "name": "敌将",
                        "position": "COMMANDER",
                        "troops": 10000,
                        "attack": 100,
                        "defense": 300,
                        "speed": 100,
                        "intelligence": 100,
                        "charisma": 100,
                        "politics": 100,
                    }
                ],
            },
        ],
    }


def _applied_rate(battle):
    """行动开始后施加的 arena_incoming_down 幅度（事件历史取值）。"""
    rates = []
    for event in battle.context.event_bus.history:
        payload = event.payload or {}
        if payload.get("state_id") != "arena_incoming_down":
            continue
        if event.event_type.name == "STATE_APPLIED":
            params = payload.get("runtime_params") or {}
            rates.append(params.get("rate"))
    return rates


class ShenCangRuoXuTests(unittest.TestCase):
    def _run(self, extra_states):
        battle = build_battle(parse_config(_config(extra_states)), seed=1)
        battle.run()
        return battle

    def test_no_control_state_uses_base_rate(self):
        battle = self._run([])
        rates = _applied_rate(battle)
        self.assertTrue(rates, "未处于控制状态时也应施加受伤降低")
        self.assertEqual(rates, [0.2])

    def test_control_state_raises_base_rate(self):
        battle = self._run(["silence"])
        self.assertEqual(_applied_rate(battle), [0.35])

    def test_each_control_state_id_triggers_raised_branch(self):
        # 伪报（v4.56）现在会压制 PASSIVE 自身的触发器——持有者被伪报时
        # 藏器待时的触发也不发动（符合重做后口径），因此从循环中排除。
        for state_id in (s for s in CONTROL_SAMPLE if s != "false_report"):
            battle = self._run([state_id])
            self.assertEqual(
                _applied_rate(battle),
                [0.35],
                f"控制状态 {state_id} 未命中提升分支",
            )

    def test_false_report_suppresses_holder_trigger(self):
        """伪报重做（v4.56）：藏器待时（PASSIVE）持有者被伪报时，触发不发动。"""
        battle = self._run(["false_report"])
        self.assertEqual(
            _applied_rate(battle), [], "伪报期间藏器待时的触发应被压制"
        )

    def test_non_control_debuff_keeps_base_rate(self):
        battle = self._run(["arena_incoming_up"])
        self.assertEqual(_applied_rate(battle), [0.2])

    def test_mutually_exclusive_single_application(self):
        battle = self._run(["disarm", "silence"])
        rates = _applied_rate(battle)
        self.assertEqual(len(rates), 1, "两个分支应互斥，只施加一次")
        self.assertEqual(rates[0], 0.35)

    def test_heal_segment_unconditional_1_to_3_times(self):
        battle = self._run([])
        heals = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and (event.payload or {}).get("source_skill_id") == "shen_cang_probe"
            and (event.payload or {}).get("state_id") == "arena_outgoing_up"
        ]
        self.assertGreaterEqual(len(heals), 1, "每回合应至少治疗 1 次")
        self.assertLessEqual(len(heals), 3, "每回合至多治疗 3 次")


if __name__ == "__main__":
    unittest.main()
