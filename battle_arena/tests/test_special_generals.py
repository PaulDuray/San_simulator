# -*- coding:utf-8 -*-
"""SP陈宫 / SP高顺特殊机制测试。"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.active_skills import apply_dispel_effects
from battle_arena.config import DispelSpec, StateSpec, parse_config
from battle_arena.custom_skills import build_apply_state_effect
from battle_arena.data_store import load_data_libraries


def _general(name, position, skills, *, speed):
    return {
        "name": name,
        "position": position,
        "troops": 10000,
        "attack": 100,
        "defense": 100,
        "speed": speed,
        "intelligence": 200,
        "troop_type": "CAVALRY",
        "skills": skills,
    }


def _prepared(skill_id, state_id):
    return {
        "id": skill_id,
        "type": "ACTIVE",
        "activation_chance": 1.0,
        "target": "SINGLE_RANDOM_ENEMY",
        "preparation": "REQUIRED",
        "prepare_effects": [
            {
                "type": "state",
                "state_id": state_id,
                "duration": 2,
                "target": "SELF",
            }
        ],
        "damage": {"type": "WEAPON", "coefficient": 1.0},
    }


class MingCeTests(unittest.TestCase):
    def test_ming_ce_forces_complete_prepared_skill(self) -> None:
        setup = {
            "id": "ming_setup",
            "type": "COMMAND",
            "target": "SELF",
            "triggers": [
                {
                    "event": "BATTLE_START",
                    "actions": [
                        {
                            "type": "state",
                            "state_id": "ming_ce",
                            "target": "SINGLE_ALLY_PRIORITY_COMMANDER",
                            "duration": 2,
                            "chance": 1.0,
                            "effect_chance": 1.0,
                        }
                    ],
                }
            ],
        }
        raw = {
            "max_rounds": 2,
            "teams": [
                {
                    "team_id": "A",
                    "generals": [
                        _general("甲", "COMMANDER", [_prepared("prepared_a", "sure_hit")], speed=300),
                        _general("乙", "DEPUTY_1", [setup], speed=200),
                        _general("丙", "DEPUTY_2", [_prepared("prepared_b", "barrier")], speed=100),
                    ],
                },
                {
                    "team_id": "B",
                    "generals": [_general("敌", "COMMANDER", [], speed=50)],
                },
            ],
        }
        battle = build_battle(parse_config(raw), seed=0)
        battle.run()

        first = [
            record
            for record in battle.scheduler.records
            if record.actor_id == "A3" and record.skill_id == "prepared_b"
        ][0]
        self.assertEqual(first.status, "ACTIVATED")
        self.assertIn("A3", first.target_ids)
        self.assertIn("B1", first.target_ids)
        self.assertEqual(first.applied_states, ("barrier",))
        self.assertGreater(first.damage_total, 0)

        preparing = [
            record
            for record in battle.scheduler.records
            if record.actor_id == "A1" and record.skill_id == "prepared_a"
        ]
        self.assertEqual(preparing[0].status, "PREPARING")

        ming_states = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("state_id") == "ming_ce"
        ]
        self.assertEqual([event.target_id for event in ming_states], ["A1"])

    def test_ming_ce_does_not_retry_a_failed_normal_attempt(self) -> None:
        setup = {
            "id": "ming_setup",
            "type": "COMMAND",
            "target": "SELF",
            "triggers": [
                {
                    "event": "BATTLE_START",
                    "actions": [
                        {
                            "type": "state",
                            "state_id": "ming_ce",
                            "target": "SINGLE_ALLY_PRIORITY_COMMANDER",
                            "duration": 2,
                            "chance": 1.0,
                            "effect_chance": 1.0,
                        }
                    ],
                }
            ],
        }
        failed = _prepared("prepared_failed", "sure_hit")
        failed["activation_chance"] = 0.0
        raw = {
            "max_rounds": 2,
            "teams": [
                {
                    "team_id": "A",
                    "generals": [
                        _general(
                            "甲",
                            "COMMANDER",
                            [failed, _prepared("prepared_b", "barrier")],
                            speed=300,
                        ),
                        _general("乙", "DEPUTY_1", [setup], speed=200),
                    ],
                },
                {
                    "team_id": "B",
                    "generals": [_general("敌", "COMMANDER", [], speed=50)],
                },
            ],
        }
        battle = build_battle(parse_config(raw), seed=0)
        battle.run()

        round_one = [
            (record.skill_id, record.status)
            for record in battle.scheduler.records
            if record.actor_id == "A1" and record.round_no == 1
        ]
        self.assertEqual(
            round_one,
            [
                ("prepared_failed", "ACTIVATION_FAILED"),
                ("prepared_b", "PREPARING"),
                ("prepared_failed", "ACTIVATED"),
            ],
        )

    def test_chain_can_reuse_an_in_progress_prepared_skill(self) -> None:
        setup = {
            "id": "ming_setup",
            "type": "COMMAND",
            "target": "SELF",
            "triggers": [
                {
                    "event": "BATTLE_START",
                    "actions": [
                        {
                            "type": "state",
                            "state_id": "ming_ce",
                            "target": "SINGLE_ALLY_PRIORITY_COMMANDER",
                            "duration": 2,
                            "chance": 1.0,
                            "effect_chance": 1.0,
                        }
                    ],
                }
            ],
        }
        raw = {
            "max_rounds": 2,
            "teams": [
                {
                    "team_id": "A",
                    "generals": [
                        _general(
                            "甲",
                            "COMMANDER",
                            [
                                _prepared("prepared_a", "sure_hit"),
                                _prepared("prepared_b", "barrier"),
                            ],
                            speed=300,
                        ),
                        _general("乙", "DEPUTY_1", [setup], speed=200),
                    ],
                },
                {
                    "team_id": "B",
                    "generals": [_general("敌", "COMMANDER", [], speed=50)],
                },
            ],
        }
        battle = build_battle(parse_config(raw), seed=0)
        battle.run()

        records = [
            (record.round_no, record.skill_id, record.status)
            for record in battle.scheduler.records
            if record.actor_id == "A1"
        ]
        self.assertEqual(
            records,
            [
                (1, "prepared_a", "PREPARING"),
                (1, "prepared_b", "ACTIVATED"),
                (1, "prepared_b", "PREPARING"),
                (1, "prepared_a", "ACTIVATED"),
                (2, "prepared_a", "PREPARED_ACTIVATED"),
                (2, "prepared_b", "PREPARED_ACTIVATED"),
            ],
        )


class JunLingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.libraries = load_data_libraries()

    def _battle(self):
        raw = {
            "max_rounds": 2,
            "general_library": {
                "sp_gao_shun": self.libraries.generals["sp_gao_shun"],
            },
            "skill_library": self.libraries.skills,
            "teams": [
                {
                    "team_id": "A",
                    "generals": [
                        {
                            "name": "主将",
                            "position": "COMMANDER",
                            "troops": 10000,
                            "attack": 100,
                            "defense": 100,
                            "speed": 100,
                            "intelligence": 100,
                            "troop_type": "CAVALRY",
                        },
                        {
                            "name": "副将",
                            "position": "DEPUTY_1",
                            "troops": 10000,
                            "attack": 100,
                            "defense": 100,
                            "speed": 90,
                            "intelligence": 100,
                            "troop_type": "CAVALRY",
                        },
                        "sp_gao_shun",
                    ],
                },
                {
                    "team_id": "B",
                    "generals": [
                        {
                            "name": "敌",
                            "position": "COMMANDER",
                            "troops": 10000,
                            "attack": 100,
                            "defense": 100,
                            "speed": 80,
                            "intelligence": 100,
                            "troop_type": "CAVALRY",
                        }
                    ],
                },
            ],
        }
        return build_battle(parse_config(raw), seed=0)

    def test_command_buffs_are_nonremovable_and_false_report_suppresses(self) -> None:
        battle = self._battle()
        context = battle.context
        context.current_phase = "PRE_BATTLE"
        # 指挥战法效果在指挥阶段（PRE_BATTLE_SKILL）派发
        trigger_system = battle.systems.skill_trigger_system
        for runtime in context.skill_runtimes.values():
            trigger_system.on_pre_battle_skill(context, runtime)

        for unit_id in ("A1", "A2", "A3"):
            self.assertTrue(
                context.states.find(owner_id=unit_id, state_id="jun_ling")
            )
        self.assertEqual(
            len(
                context.states.find(
                    owner_id="A3", state_id="runtime_attribute_bonus"
                )
            ),
            2,
        )

        for dispeller in ("ACTIVE", "PASSIVE"):
            removed = apply_dispel_effects(
                context,
                battle.systems,
                ["A1", "A2", "A3"],
                dispel=DispelSpec(),
                dispeller_skill_type=dispeller,
            )
            self.assertEqual(removed, [])

        # 新语义：伪报压制"来源施加者被伪报"的状态——jun_ling 全部由 A3 的
        # 指挥战法施加，A3 被伪报后所有 jun_ling 实例失效（含落在 A1 的）。
        false_report = build_apply_state_effect(
            StateSpec("false_report"),
            owner_id="A3",
            source_id="B1",
            source_skill_id="fake_control",
        )
        battle.systems.effect_executor.execute(context, false_report)
        self.assertFalse(
            battle.systems.state_effectiveness_policy.effective_instances(
                context, "A1", "jun_ling"
            )
        )

    def test_jun_ling_action_start_applies_first_aid(self) -> None:
        battle = self._battle()
        battle.run()
        applied = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("state_id") == "first_aid"
            and event.payload.get("source_skill_id") == "zhi_jun_yan_ming"
        ]
        self.assertTrue(applied)


if __name__ == "__main__":
    unittest.main()
