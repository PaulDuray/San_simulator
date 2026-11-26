# -*- coding: utf-8 -*-
"""战法发动提示（2026-11-16）：战前准备 / 大回合开始 / 武将行动开始时
打印“X 发动了【战法名】”，同回合同战法去重。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config
from battle_arena import report as rpt
from sgs_v2.battle_core.events import EventType


def _general(name, *, position="COMMANDER", speed=100, inherent=None,
             skills=None):
    general = {
        "name": name,
        "position": position,
        "troops": 200000,
        "attack": 100,
        "defense": 100,
        "speed": speed,
        "intelligence": 50,
        "star": 3,
        "advancement": 0,
    }
    if inherent:
        general["inherent_skill"] = inherent
    if skills:
        general["carried_skills"] = skills
    return general


def _notes(battle):
    events: list = []
    battle.context.event_bus.subscribe(EventType.BATTLE_NOTE, events.append)
    battle.run()
    return [e.payload.get("message") for e in events]


class PreBattleActivationNoteTests(unittest.TestCase):
    def test_static_command_prints_activation_line(self) -> None:
        command = {
            "id": "cmd_probe", "type": "COMMAND", "target": "SELF",
            "apply_states": [{"state_id": "insight", "duration": 5,
                              "removable": True}],
        }
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [_general("军师", inherent=command)]},
                {"generals": [_general("敌人")]},
            ],
        }
        battle = build_battle(parse_config(config), seed=1)
        messages = _notes(battle)
        self.assertIn("军师 发动了【cmd_probe】", messages)

    def test_battle_start_trigger_prints_activation_line(self) -> None:
        passive = {
            "id": "passive_probe", "type": "PASSIVE", "target": "SELF",
            "triggers": [
                {"event": "BATTLE_START", "chance": 1.0,
                 "actions": [{"type": "state", "state_id": "evasion",
                              "target": "SELF", "duration": 5,
                              "removable": True}]},
            ],
        }
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [_general("甲", inherent=passive)]},
                {"generals": [_general("敌人")]},
            ],
        }
        battle = build_battle(parse_config(config), seed=1)
        messages = _notes(battle)
        self.assertIn("甲 发动了【passive_probe】", messages)


class ActionStartActivationNoteTests(unittest.TestCase):
    def test_round_trigger_prints_activation_line_each_round(self) -> None:
        command = {
            "id": "round_probe", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "ACTION_START_SKILLS", "chance": 1.0,
                 "actions": [{"type": "state", "state_id": "insight",
                              "target": "SELF", "duration": 1,
                              "removable": True}]},
            ],
        }
        config = {
            "max_rounds": 3,
            "teams": [
                {"generals": [_general("甲", speed=110, inherent=command)]},
                {"generals": [_general("敌人", speed=90)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=1)
        messages = _notes(battle)
        hits = [m for m in messages if m == "甲 发动了【round_probe】"]
        self.assertEqual(len(hits), 3, "每回合行动开始各提示一次")

    def test_duplicate_triggers_same_round_dedupe(self) -> None:
        """同一战法的两个触发器在同一回合触发时只打印一行。"""

        command = {
            "id": "dup_probe", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "ACTION_START_SKILLS", "chance": 1.0,
                 "actions": [{"type": "state", "state_id": "insight",
                              "target": "SELF", "duration": 1,
                              "removable": True}]},
                {"event": "ACTION_START_SKILLS", "chance": 1.0,
                 "actions": [{"type": "state", "state_id": "barrier",
                              "target": "SELF", "duration": 1,
                              "removable": True}]},
            ],
        }
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [_general("甲", speed=110, inherent=command)]},
                {"generals": [_general("敌人", speed=90)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=1)
        messages = _notes(battle)
        hits = [m for m in messages if m == "甲 发动了【dup_probe】"]
        self.assertEqual(len(hits), 1, "同回合同战法只提示一次")

    def test_report_contains_activation_line_before_effect(self) -> None:
        command = {
            "id": "order_probe", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "ACTION_START_SKILLS", "chance": 1.0,
                 "actions": [{"type": "state", "state_id": "insight",
                              "target": "SELF", "duration": 1,
                              "removable": True}]},
            ],
        }
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [_general("甲", speed=110, inherent=command)]},
                {"generals": [_general("敌人", speed=90)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=1)
        battle.run()
        lines = rpt.render_report(
            battle.context, battle.scheduler.records
        ).splitlines()
        activation = next(
            i for i, line in enumerate(lines)
            if line == "甲 发动了【order_probe】"
        )
        effect = next(
            i for i, line in enumerate(lines)
            if "获得状态【洞察】" in line and "甲" in line
        )
        self.assertLess(activation, effect, "发动提示应位于效果之前")


if __name__ == "__main__":
    unittest.main()
