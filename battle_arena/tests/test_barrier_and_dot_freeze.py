# -*- coding:utf-8 -*-
"""抵御/规避事件语义与 DOT 冻结口径（2026-11-18）。

语义约定：
- 规避/免伤：伤害不存在，只发布 ``DAMAGE_PREVENTED``，不派发造成/受到伤害
  触发器，突击战法不发动；
- 抵御：伤害发生过但降为 0，发布 ``DAMAGE_DEALT``（damage=0、``barrier_zero``），
  造成/受到伤害触发器照常派发，突击战法照常发动；
- DOT 冻结数字不含持有者的最终受到伤害增加/降低，警戒也不在施加时消耗；
  触发结算、确认伤害真实发生（未被规避/抵御）后，按持有者实时最终受到伤害
  序列逐条结算得出真值（看破按触发时实时穿透；警戒阈值看走到警戒时的伤害值，
  2026-11-24 起与普通伤害统一，前面没有其他减伤时即冻结数字）。
"""

from __future__ import annotations

import unittest
from math import ceil

from battle_arena import build_battle
from battle_arena.config import parse_config

from sgs_v2.battle_core.damage_received_reaction import (
    DamageReceivedReactionParams,
    register_damage_received_reaction_definition,
)
from sgs_v2.battle_core.skill_runtime import SkillSlot
from sgs_v2.battle_core.state_instance import StateInstance
from sgs_v2.battle_core.state_modifiers import ACTIVATION_RATE_BONUS_STATE_ID


def _config(
    *,
    atk_skills=None,
    def_skills=None,
    atk_intelligence=100,
    def_speed=100,
) -> dict:
    return {
        "max_rounds": 2,
        "teams": [
            {
                "generals": [
                    {
                        "name": "甲",
                        "position": "COMMANDER",
                        "troops": 10000,
                        "attack": 100,
                        "defense": 100,
                        "speed": 200,
                        "intelligence": atk_intelligence,
                        "skills": atk_skills or [],
                    }
                ]
            },
            {
                "generals": [
                    {
                        "name": "乙",
                        "position": "COMMANDER",
                        "troops": 10000,
                        "attack": 100,
                        "defense": 100,
                        "speed": def_speed,
                        "intelligence": 100,
                        "skills": def_skills or [],
                    }
                ]
            },
        ],
    }


def _events(battle, name):
    return [
        event
        for event in battle.context.event_bus.history
        if event.event_type.name == name
    ]


def _burn_skill(*, expires_round=2):
    return {
        "id": "freeze_burn",
        "type": "PASSIVE",
        "target": "SINGLE_RANDOM_ENEMY",
        "apply_states": [
            {
                "state_id": "burn",
                "continuous_damage_coefficient": 0.5,
                "expires_round": expires_round,
            }
        ],
    }


def _frozen_basis(battle):
    applied = [
        event
        for event in _events(battle, "STATE_APPLIED")
        if event.payload.get("state_id") == "burn"
    ]
    assert applied, "burn 应在战前被施加"
    return applied[0].payload["runtime_params"]["frozen_damage_basis"]


class BarrierEventSemanticsTests(unittest.TestCase):
    def test_barrier_publishes_damage_dealt_and_fires_triggers_and_assault(self) -> None:
        battle = build_battle(
            parse_config(
                _config(
                    atk_skills=[
                        {
                            "id": "demo_assault",
                            "type": "ASSAULT",
                            "activation_chance": 1.0,
                            "target": "SINGLE_RANDOM_ENEMY",
                            "damage": {"type": "WEAPON", "coefficient": 0.05},
                        }
                    ],
                    def_skills=[
                        {
                            "id": "barrier_provider",
                            "type": "PASSIVE",
                            "target": "SELF",
                            "apply_states": [
                                {"state_id": "barrier", "expires_round": 2}
                            ],
                        },
                        {
                            "id": "marker_on_received",
                            "type": "PASSIVE",
                            "target": "SELF",
                            "triggers": [
                                {
                                    "event": "DAMAGE_RECEIVED",
                                    "conditions": {"subject_side": "SELF"},
                                    "actions": [
                                        {
                                            "type": "state",
                                            "state_id": "insight",
                                            "duration": 99,
                                            "target": "SELF",
                                        }
                                    ],
                                }
                            ],
                        },
                    ],
                )
            ),
            seed=42,
        )
        battle.run()

        barrier_zero = [
            event
            for event in _events(battle, "DAMAGE_DEALT")
            if event.payload.get("barrier_zero")
        ]
        self.assertTrue(barrier_zero, "被抵御的普攻应发布 damage=0 的 DAMAGE_DEALT")
        for event in barrier_zero:
            self.assertEqual(event.payload.get("damage"), 0)

        prevented = [
            event
            for event in _events(battle, "DAMAGE_PREVENTED")
            if event.payload.get("reason_state_id") == "barrier"
        ]
        self.assertEqual(prevented, [], "抵御不应再发布 DAMAGE_PREVENTED")

        insight = [
            event
            for event in _events(battle, "STATE_APPLIED")
            if event.payload.get("state_id") == "insight"
        ]
        self.assertTrue(
            insight, "抵御属于已发生的伤害，受到伤害触发器应派发"
        )

        assault = [
            event
            for event in _events(battle, "DAMAGE_DEALT")
            if event.payload.get("source_skill_id") == "demo_assault"
        ]
        self.assertTrue(assault, "普攻被抵御后突击战法照常发动")

    def test_evasion_publishes_prevented_and_fires_nothing(self) -> None:
        battle = build_battle(
            parse_config(
                _config(
                    atk_skills=[
                        {
                            "id": "demo_assault",
                            "type": "ASSAULT",
                            "activation_chance": 1.0,
                            "target": "SINGLE_RANDOM_ENEMY",
                            "damage": {"type": "WEAPON", "coefficient": 0.05},
                        }
                    ],
                    def_skills=[
                        {
                            "id": "evasion_provider",
                            "type": "PASSIVE",
                            "target": "SELF",
                            "apply_states": [
                                {"state_id": "evasion", "expires_round": 2}
                            ],
                        },
                        {
                            "id": "marker_on_received",
                            "type": "PASSIVE",
                            "target": "SELF",
                            "triggers": [
                                {
                                    "event": "DAMAGE_RECEIVED",
                                    "conditions": {"subject_side": "SELF"},
                                    "actions": [
                                        {
                                            "type": "state",
                                            "state_id": "insight",
                                            "duration": 99,
                                            "target": "SELF",
                                        }
                                    ],
                                }
                            ],
                        },
                    ],
                )
            ),
            seed=42,
        )
        battle.run()

        prevented = [
            event
            for event in _events(battle, "DAMAGE_PREVENTED")
            if event.payload.get("reason_state_id") == "evasion"
        ]
        self.assertTrue(prevented, "被规避的普攻应发布 DAMAGE_PREVENTED")
        self.assertEqual(
            [event for event in _events(battle, "DAMAGE_DEALT") if event.payload.get("barrier_zero")],
            [],
        )
        insight = [
            event
            for event in _events(battle, "STATE_APPLIED")
            if event.payload.get("state_id") == "insight"
        ]
        self.assertEqual(
            insight, [], "被规避的伤害不存在，不应派发受到伤害触发器"
        )
        assault = [
            event
            for event in _events(battle, "DAMAGE_DEALT")
            if event.payload.get("source_skill_id") == "demo_assault"
        ]
        self.assertEqual(assault, [], "普攻被规避后突击战法不发动")


class DotFreezeSemanticsTests(unittest.TestCase):
    def test_frozen_value_excludes_target_final_incoming_down(self) -> None:
        battle = build_battle(
            parse_config(
                _config(
                    atk_skills=[_burn_skill(expires_round=3)],
                    def_skills=[
                        {
                            "id": "final_down_provider",
                            "type": "PASSIVE",
                            "target": "SELF",
                            "apply_states": [
                                {
                                    "state_id": "arena_final_incoming_down",
                                    "rate": 0.5,
                                    "expires_round": 99,
                                }
                            ],
                        }
                    ],
                )
            ),
            seed=42,
        )
        battle.run()

        basis = _frozen_basis(battle)
        frozen = basis["fixed_final_damage"]
        self.assertIsNotNone(frozen)

        ticks = [
            event
            for event in _events(battle, "DAMAGE_DEALT")
            if event.payload.get("source_state_id") == "burn"
        ]
        self.assertTrue(ticks)
        for event in ticks:
            # 触发时按持有者实时最终减伤（50%）在冻结数字之上结算
            self.assertEqual(
                event.payload.get("requested_damage"),
                ceil(frozen * 0.5),
            )
            self.assertLess(event.payload.get("requested_damage"), frozen)

    def test_alert_not_consumed_at_application_and_triggers_at_settlement(self) -> None:
        battle = build_battle(
            parse_config(
                _config(
                    atk_intelligence=1000,
                    atk_skills=[_burn_skill(expires_round=2)],
                    def_skills=[
                        {
                            "id": "evasion_provider",
                            "type": "PASSIVE",
                            "target": "SELF",
                            "apply_states": [
                                {"state_id": "evasion", "expires_round": 1}
                            ],
                        },
                        {
                            "id": "vigilance_provider",
                            "type": "PASSIVE",
                            "target": "SELF",
                            "apply_states": [
                                {
                                    "state_id": "vigilance",
                                    "rate": 0.5,
                                    "uses": 1,
                                    "expires_round": 5,
                                }
                            ],
                        },
                    ],
                )
            ),
            seed=42,
        )
        battle.run()

        frozen = _frozen_basis(battle)["fixed_final_damage"]
        self.assertIsNotNone(frozen)
        self.assertGreaterEqual(
            frozen, 300,
            "冻结数字需达到警戒阈值（前面没有其他减伤，走到警戒时即冻结数字；"
            "最大兵力 6% = 300）",
        )

        ticks = [
            event
            for event in _events(battle, "DAMAGE_DEALT")
            if event.payload.get("source_state_id") == "burn"
        ]
        # 第 1 回合跳伤被规避（无伤害事件），第 2 回合跳伤落地
        self.assertEqual(len(ticks), 1)
        # 警戒在触发时消耗：真值 = 冻结数字 × (1 − 50%)，而非冻结数字本身
        self.assertEqual(ticks[0].payload.get("requested_damage"), ceil(frozen * 0.5))
        self.assertLess(ticks[0].payload.get("requested_damage"), frozen)

        vigilance = [
            instance
            for instance in battle.context.states.states_of("B1")
            if instance.state_id == "vigilance"
        ]
        self.assertEqual(vigilance, [], "第 2 回合跳伤消耗警戒层后状态移除")

    def test_barrier_blocked_tick_does_not_consume_alert(self) -> None:
        battle = build_battle(
            parse_config(
                _config(
                    def_speed=300,
                    atk_intelligence=1000,
                    atk_skills=[_burn_skill(expires_round=2)],
                    def_skills=[
                        {
                            "id": "barrier_provider",
                            "type": "PASSIVE",
                            "target": "SELF",
                            "apply_states": [
                                {"state_id": "barrier", "expires_round": 2}
                            ],
                        },
                        {
                            "id": "vigilance_provider",
                            "type": "PASSIVE",
                            "target": "SELF",
                            "apply_states": [
                                {
                                    "state_id": "vigilance",
                                    "rate": 0.5,
                                    "uses": 1,
                                    "expires_round": 5,
                                }
                            ],
                        },
                    ],
                )
            ),
            seed=42,
        )
        battle.run()

        frozen = _frozen_basis(battle)["fixed_final_damage"]
        self.assertGreaterEqual(frozen, 300)

        blocked = [
            event
            for event in _events(battle, "DAMAGE_DEALT")
            if event.payload.get("source_state_id") == "burn"
            and event.payload.get("barrier_zero")
        ]
        self.assertTrue(blocked, "第 1 回合跳伤应被抵御并发布 barrier_zero 事件")

        landed = [
            event
            for event in _events(battle, "DAMAGE_DEALT")
            if event.payload.get("source_state_id") == "burn"
            and not event.payload.get("barrier_zero")
        ]
        self.assertEqual(len(landed), 1)
        # 第 2 回合跳伤真实落地时才消耗警戒：真值 = 冻结数字 × (1 − 50%)
        self.assertEqual(landed[0].payload.get("requested_damage"), ceil(frozen * 0.5))
        self.assertLess(landed[0].payload.get("requested_damage"), frozen)


class DamageReceivedReactionTests(unittest.TestCase):
    def test_reaction_fires_on_barrier_zero_loss(self) -> None:
        battle = build_battle(
            parse_config(
                _config(
                    atk_skills=[],
                    def_skills=[
                        {
                            "id": "reaction_provider",
                            "type": "PASSIVE",
                            "target": "SELF",
                            "apply_states": [
                                {"state_id": "barrier", "expires_round": 2}
                            ],
                        }
                    ],
                )
            ),
            seed=42,
        )
        context = battle.context
        register_damage_received_reaction_definition(context.states)
        context.states.add(
            StateInstance(
                instance_id="reaction-000001",
                state_id="runtime_damage_received_attribute_reaction",
                owner_id="B1",
                source_id="B1",
                source_skill_id="reaction_provider",
                source_skill_slot=SkillSlot.INHERENT,
                applied_round=0,
                applied_phase="PRE_BATTLE",
                source_skill_type="PASSIVE",
                priority="NORMAL",
                application_sequence=1,
                runtime_params=DamageReceivedReactionParams(
                    probability=1.0,
                    attribute="attack",
                    steal_amount=10,
                    active_rate_reduction=0.15,
                    max_stacks=2,
                ),
            )
        )
        battle.run()

        # 双方兵力/上限相同 → 走"降低攻击者主动战法发动率"分支。
        # runtime_* 加成状态在战斗结束时会被清理，因此断言事件而非战后状态。
        applied = [
            event
            for event in _events(battle, "STATE_APPLIED")
            if event.payload.get("state_id") == ACTIVATION_RATE_BONUS_STATE_ID
            and event.payload.get("owner_id") == "A1"
        ]
        self.assertTrue(
            applied,
            "普攻被抵御（损兵 0）后受击后反应应照常触发",
        )
        params = applied[0].payload.get("runtime_params") or {}
        self.assertEqual(params.get("amount"), -0.15)


if __name__ == "__main__":
    unittest.main()
