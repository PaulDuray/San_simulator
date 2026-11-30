# -*- coding:utf-8 -*-
"""普通攻击命中后（NORMAL_ATTACK_AFTER）的主体筛选与命中口径。"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config
from sgs_v2.battle_core.damage_system import DamageResult
from sgs_v2.battle_core.enums import DamageSourceType, DamageType
from sgs_v2.battle_core.normal_attack_system import NormalAttackResult


def _config(conditions) -> dict:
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
                                    "event": "NORMAL_ATTACK_AFTER",
                                    "conditions": conditions,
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


# 我军造成或受到普攻后
TEAM_DEALT_OR_RECEIVED = {
    "any": [{"subject_side": "TEAM"}, {"target_side": "TEAM"}]
}


def _hit(actor_id: str, target_id: str, *, prevented_by: str | None = None):
    """构造一次普攻伤害结果；prevented_by 给出规避 / 抵御等防止来源。"""

    return DamageResult(
        source_id=actor_id,
        target_id=target_id,
        damage_type=DamageType.WEAPON,
        source_type=DamageSourceType.NORMAL_ATTACK,
        coefficient=1.0,
        base_damage=1.0,
        scaled_damage=1.0,
        final_damage=1,
        prevented=prevented_by is not None,
        prevented_by_state_id=prevented_by,
    )


def _insight_events(context) -> list:
    return [
        event
        for event in context.event_bus.history
        if event.event_type.name in ("STATE_APPLIED", "STATE_REFRESHED")
        and event.payload.get("state_id") == "insight"
        and event.payload.get("owner_id") == "A1"
    ]


class NormalAttackTriggerTests(unittest.TestCase):
    def _battle(self, conditions=TEAM_DEALT_OR_RECEIVED):
        return build_battle(parse_config(_config(conditions)), seed=1)

    def _notify(self, battle, result) -> None:
        battle.systems.arena_normal_attack_system._notify_normal_attack_result(
            battle.context, battle.context.get_unit("A1"), result
        )

    def test_fires_when_our_unit_deals_attack(self) -> None:
        battle = self._battle()
        context = battle.context
        battle.systems.skill_trigger_system.on_normal_attack_after(
            context, context.get_unit("A1"), "B1"
        )
        self.assertTrue(
            context.states.find(owner_id="A1", state_id="insight")
        )

    def test_fires_when_our_unit_receives_attack(self) -> None:
        battle = self._battle()
        context = battle.context
        battle.systems.skill_trigger_system.on_normal_attack_after(
            context, context.get_unit("B1"), "A1"
        )
        self.assertTrue(
            context.states.find(owner_id="A1", state_id="insight")
        )

    def test_default_subject_is_own_attack_only(self) -> None:
        """不写条件时主体缺省为自己：只有自己普攻才触发。"""

        battle = self._battle({})
        context = battle.context
        trigger_system = battle.systems.skill_trigger_system
        trigger_system.on_normal_attack_after(
            context, context.get_unit("B1"), "A1"
        )
        self.assertFalse(
            context.states.find(owner_id="A1", state_id="insight")
        )
        trigger_system.on_normal_attack_after(
            context, context.get_unit("A1"), "B1"
        )
        self.assertTrue(
            context.states.find(owner_id="A1", state_id="insight")
        )

    def test_combo_second_hit_notifies_separately(self) -> None:
        battle = self._battle()
        second = NormalAttackResult(
            actor_id="A1",
            target_id="B1",
            damage=_hit("A1", "B1"),
            troop_change=None,
        )
        main = NormalAttackResult(
            actor_id="A1",
            target_id="B1",
            damage=_hit("A1", "B1"),
            troop_change=None,
            combo_attack_result=second,
        )
        self._notify(battle, main)
        # v4.62 重施规则：洞察不可叠加、不可刷新——主击落地，连击第二击
        # 的重复施加判定无效（战报出"施加无效"行）。
        self.assertEqual(len(_insight_events(battle.context)), 1)
        rejected = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLICATION_REJECTED"
            and event.payload.get("state_id") == "insight"
            and event.payload.get("reason") == "REAPPLY_ALREADY_HELD"
        ]
        self.assertEqual(len(rejected), 1)

    def test_evaded_attack_does_not_notify(self) -> None:
        """被规避的普攻不算命中，不触发“普攻命中后”。"""

        battle = self._battle()
        self._notify(
            battle,
            NormalAttackResult(
                actor_id="A1",
                target_id="B1",
                damage=_hit("A1", "B1", prevented_by="evasion"),
                troop_change=None,
            ),
        )
        self.assertEqual(_insight_events(battle.context), [])

    def test_barrier_zero_damage_counts_as_hit(self) -> None:
        """抵御（伤害降为 0）按命中拓扑算命中，照常触发。"""

        battle = self._battle()
        self._notify(
            battle,
            NormalAttackResult(
                actor_id="A1",
                target_id="B1",
                damage=_hit("A1", "B1", prevented_by="barrier"),
                troop_change=None,
            ),
        )
        self.assertEqual(len(_insight_events(battle.context)), 1)

    def test_result_without_damage_does_not_notify(self) -> None:
        battle = self._battle()
        self._notify(
            battle,
            NormalAttackResult(
                actor_id="A1",
                target_id="B1",
                damage=None,
                troop_change=None,
            ),
        )
        self.assertEqual(_insight_events(battle.context), [])


if __name__ == "__main__":
    unittest.main()
