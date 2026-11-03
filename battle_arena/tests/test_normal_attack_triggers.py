# -*- coding:utf-8 -*-
"""ALLY_NORMAL_ATTACK 的造成/受到普攻触发时机。"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config
from sgs_v2.battle_core.normal_attack_system import NormalAttackResult


def _config() -> dict:
    return {
        "max_rounds": 1,
        "teams": [
            {
                "generals": [
                    {
                        "name": "甲",
                        "position": "COMMANDER",
                        "troops": 5000,
                        "attack": 100,
                        "defense": 100,
                        "speed": 100,
                        "intelligence": 100,
                        "inherent_skill": {
                            "id": "normal_attack_probe",
                            "name": "普攻触发探针",
                            "type": "COMMAND",
                            "target": "SELF",
                            "triggers": [
                                {
                                    "event": "ALLY_NORMAL_ATTACK",
                                    "conditions": {
                                        "normal_attack_roles": [
                                            "DEALT",
                                            "RECEIVED",
                                        ]
                                    },
                                    "chance": 1.0,
                                    "actions": [
                                        {
                                            "type": "state",
                                            "state_id": "insight",
                                            "target": "SELF",
                                            "duration": 1,
                                        }
                                    ],
                                }
                            ],
                        },
                    }
                ]
            },
            {
                "generals": [
                    {
                        "name": "乙",
                        "position": "COMMANDER",
                        "troops": 5000,
                        "attack": 100,
                        "defense": 100,
                        "speed": 100,
                        "intelligence": 100,
                    }
                ]
            },
        ],
    }


class NormalAttackTriggerTests(unittest.TestCase):
    def _battle(self):
        return build_battle(parse_config(_config()), seed=1)

    def test_ally_normal_attack_triggers_when_our_unit_deals_attack(self) -> None:
        battle = self._battle()
        context = battle.context
        battle.systems.skill_trigger_system.on_normal_attack(
            context, context.get_unit("A1"), "B1"
        )
        self.assertTrue(
            context.states.find(owner_id="A1", state_id="insight")
        )

    def test_ally_normal_attack_triggers_when_our_unit_receives_attack(self) -> None:
        battle = self._battle()
        context = battle.context
        battle.systems.skill_trigger_system.on_normal_attack(
            context, context.get_unit("B1"), "A1"
        )
        self.assertTrue(
            context.states.find(owner_id="A1", state_id="insight")
        )

    def test_combo_second_normal_attack_also_notifies_trigger(self) -> None:
        battle = self._battle()
        context = battle.context
        second = NormalAttackResult(
            actor_id="A1",
            target_id="A1",
            damage=None,
            troop_change=None,
        )
        main = NormalAttackResult(
            actor_id="A1",
            target_id="B1",
            damage=None,
            troop_change=None,
            combo_attack_result=second,
        )
        battle.systems.arena_normal_attack_system._notify_normal_attack_result(
            context, context.get_unit("A1"), main
        )
        events = [
            event
            for event in context.event_bus.history
            if event.event_type.name in ("STATE_APPLIED", "STATE_REFRESHED")
            and event.payload.get("state_id") == "insight"
            and event.payload.get("owner_id") == "A1"
        ]
        self.assertEqual(len(events), 2)


if __name__ == "__main__":
    unittest.main()
