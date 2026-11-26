# -*- coding:utf-8 -*-
"""状态持续时间（持有者行动次数）与驱散/净化来源限制的测试。"""

from __future__ import annotations

import unittest

from types import SimpleNamespace

from battle_arena import build_battle
from battle_arena.config import parse_config
from battle_arena.state_mutation import (
    MutationKind,
    MutationRequest,
    intrinsic_removable,
    permission_granted,
)


def _battle(atk_skills, *, max_rounds=3):
    config = parse_config(
        {
            "max_rounds": max_rounds,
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
                            "skills": atk_skills,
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
                            "speed": 200,
                            "intelligence": 100,
                        }
                    ]
                },
            ],
        }
    )
    return build_battle(config, seed=1)


def _events(battle, event_type):
    return [event for event in battle.context.event_bus.history if event.event_type.name == event_type]


class StateDurationTests(unittest.TestCase):
    def test_self_buff_duration_one_expires_at_next_holder_action_start(self) -> None:
        battle = _battle(
            [
                {
                    "id": "pre_disarm",
                    "name": "自缚",
                    "type": "PASSIVE",
                    "target": "SELF",
                    "apply_states": [{"state_id": "disarm", "expires_round": 1}],
                }
            ],
            max_rounds=2,
        )
        battle.run()
        attacks_by_a = {
            event.round_no for event in _events(battle, "NORMAL_ATTACK") if event.actor_id == "A1"
        }
        # 第 1 回合行动开始前仍在持续，第 2 回合行动开始前到期。
        self.assertNotIn(1, attacks_by_a)
        self.assertIn(2, attacks_by_a)
        expired = _events(battle, "STATE_EXPIRED")
        self.assertEqual([(event.round_no, event.payload["state_id"]) for event in expired], [(2, "disarm")])
        self.assertEqual(expired[0].payload["elapsed_actions"], 1)

    def test_state_applied_after_holder_action_lasts_next_action(self) -> None:
        battle = _battle(
            [
                {
                    "id": "slow_disarm",
                    "name": "后手缴械",
                    "type": "ASSAULT",
                    "activation_chance": 1.0,
                    "target": "SINGLE_RANDOM_ENEMY",
                    "apply_states": [{"state_id": "disarm", "expires_round": 1}],
                }
            ],
            max_rounds=2,
        )
        battle.run()
        attacks_by_b = {
            event.round_no for event in _events(battle, "NORMAL_ATTACK") if event.actor_id == "B1"
        }
        # 第 1 回合乙先行动；甲后手施加 1 回合缴械，乙第 2 回合应被缴械。
        self.assertIn(1, attacks_by_b)
        self.assertNotIn(2, attacks_by_b)

    def test_dot_ticks_on_holder_action_start_for_duration_windows(self) -> None:
        battle = _battle(
            [
                {
                    "id": "pre_burn",
                    "name": "自焚",
                    "type": "PASSIVE",
                    "target": "SELF",
                    "apply_states": [
                        {
                            "state_id": "burn",
                            "expires_round": 2,
                            "continuous_damage_coefficient": 0.5,
                        }
                    ],
                }
            ],
            max_rounds=4,
        )
        battle.run()
        dot_rounds = [
            event.round_no
            for event in _events(battle, "DAMAGE_DEALT")
            if event.actor_id == "A1" and event.target_id == "A1"
        ]
        self.assertEqual(dot_rounds, [1, 2])
        expired = [
            event for event in _events(battle, "STATE_EXPIRED") if event.payload["state_id"] == "burn"
        ]
        self.assertEqual([event.round_no for event in expired], [3])


class _FakeState:
    def __init__(self, source_skill_type, *, removable=None):
        self.instance_id = "i1"
        self.owner_id = "A1"
        self.source_skill_id = "custom_skill"
        self.state_id = "disarm"
        self.source_skill_type = source_skill_type
        self.runtime_params = None
        self.removable = removable


_FAKE_CONTEXT = SimpleNamespace(metadata={})


def _cleanse_request(skill_type):
    return MutationRequest(MutationKind.CLEANSE, requester_skill_type=skill_type)


class DispelSourceRestrictionTests(unittest.TestCase):
    """净化/驱散等级规则：施放者类型 ≥ 状态来源类型。"""

    _RANKS = ("ACTIVE", "ASSAULT", "COMMAND", "TROOP", "FORMATION", "PASSIVE")

    def test_matrix(self) -> None:
        allowed = {
            "ACTIVE": {"ACTIVE", "ASSAULT"},
            "ASSAULT": {"ACTIVE", "ASSAULT"},
            "COMMAND": {"ACTIVE", "ASSAULT", "COMMAND"},
            "TROOP": {"ACTIVE", "ASSAULT", "COMMAND", "TROOP"},
            "FORMATION": {"ACTIVE", "ASSAULT", "COMMAND", "TROOP", "FORMATION"},
            "PASSIVE": set(self._RANKS),
        }
        for dispeller in self._RANKS:
            for source in self._RANKS:
                with self.subTest(dispeller=dispeller, source=source):
                    self.assertEqual(
                        permission_granted(
                            _FAKE_CONTEXT,
                            _FakeState(source, removable=True),
                            _cleanse_request(dispeller),
                        ),
                        source in allowed[dispeller],
                    )

    def test_explicit_false_vetoes_even_passive_dispel(self) -> None:
        self.assertFalse(
            permission_granted(
                _FAKE_CONTEXT,
                _FakeState("ACTIVE", removable=False),
                _cleanse_request("PASSIVE"),
            )
        )

    def test_default_follows_source_skill_type(self) -> None:
        for source in ("ACTIVE", "ASSAULT", "COMMAND"):
            self.assertTrue(intrinsic_removable(_FakeState(source)))
        for source in ("TROOP", "FORMATION", "PASSIVE", "EQUIPMENT", "BOND", None):
            self.assertFalse(intrinsic_removable(_FakeState(source)))


if __name__ == "__main__":
    unittest.main()
