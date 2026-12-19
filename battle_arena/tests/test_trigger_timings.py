# -*- coding:utf-8 -*-
"""New trigger timing and subject-scope tests."""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config


def _general(name, position, skills, *, speed=100, troops=5000):
    return {
        "name": name,
        "position": position,
        "troops": troops,
        "attack": 100,
        "defense": 100,
        "speed": speed,
        "intelligence": 100,
        "skills": skills,
    }


def _trigger_skill(event, *, conditions=None, state="insight", skill_id="trigger_probe"):
    effect = {
        "type": "state",
        "state_id": state,
        "target": "SELF",
        "duration": 10,
    }
    return {
        "id": skill_id,
        "name": "触发探针",
        "type": "COMMAND",
        "target": "SELF",
        "triggers": [
            {
                "event": event,
                "conditions": conditions or {},
                "chance": 1.0,
                "actions": [effect],
            }
        ],
    }


def _trigger_skill_many(events, *, state="insight", skill_id="trigger_multi"):
    effect = {
        "type": "state",
        "state_id": state,
        "target": "SELF",
        "duration": 10,
    }
    return {
        "id": skill_id,
        "name": "触发探针",
        "type": "COMMAND",
        "target": "SELF",
        "triggers": [
            {"event": event, "chance": 1.0, "actions": [effect]}
            for event in events
        ],
    }


def _active(skill_id="active_probe", *, prepared=False):
    skill = {
        "id": skill_id,
        "name": "主动探针",
        "type": "ACTIVE",
        "activation_chance": 1.0,
        "target": "SINGLE_RANDOM_ENEMY",
        "damage": {"type": "WEAPON", "coefficient": 0.2},
    }
    if prepared:
        skill["preparation"] = "REQUIRED"
        skill["prepare_effects"] = [
            {
                "type": "state",
                "state_id": "barrier",
                "target": "SELF",
                "duration": 2,
            }
        ]
    return skill


def _battle(a1_skills, b1_skills=None, *, rounds=2, a1_speed=300, b1_speed=50):
    raw = {
        "max_rounds": rounds,
        "teams": [
            {
                "team_id": "A",
                "generals": [
                    _general("甲", "COMMANDER", a1_skills, speed=a1_speed)
                ],
            },
            {
                "team_id": "B",
                "generals": [
                    _general(
                        "敌",
                        "COMMANDER",
                        b1_skills or [],
                        speed=b1_speed,
                    )
                ],
            },
        ],
    }
    return build_battle(parse_config(raw), seed=7)


def _state_events(battle, state_id="insight"):
    return [
        event
        for event in battle.context.event_bus.history
        if event.event_type.name in ("STATE_APPLIED", "STATE_REFRESHED")
        and event.payload.get("state_id") == state_id
    ]


class TriggerConditionParsingTests(unittest.TestCase):
    def test_new_trigger_condition_fields_parse(self) -> None:
        trigger = _trigger_skill(
            "ACTIVE_SKILL_BEFORE",
            conditions={
                "subject_side": "TEAM",
                "skill_slot": "CARRIED",
                "damage_source_types": ["SKILL"],
            },
        )
        battle = _battle([_active("active_probe"), trigger])
        self.assertTrue(
            any(
                runtime.definition.skill_id == "trigger_probe"
                for runtime in battle.context.skill_runtimes.values()
            )
        )


class ActiveSkillTimingTests(unittest.TestCase):
    def test_skill_before_fires_on_own_cast(self) -> None:
        trigger = _trigger_skill("ACTIVE_SKILL_BEFORE")
        battle = _battle([_active(), trigger])
        battle.run()
        ready_events = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("state_id") == "insight"
        ]
        self.assertGreaterEqual(len(ready_events), 1)

    def test_skill_before_can_filter_carried_skill_slot(self) -> None:
        trigger = _trigger_skill(
            "ACTIVE_SKILL_BEFORE",
            conditions={"skill_slot": "CARRIED"},
        )
        # 第一个战法是自带，第二个是携带；主动战法在第二个槽位。
        battle = _battle([trigger, _active()])
        battle.run()
        self.assertTrue(_state_events(battle))

    def test_cancel_active_skill_prevents_effect(self) -> None:
        trigger = _trigger_skill(
            "ACTIVE_SKILL_BEFORE",
            conditions={"subject_side": "ENEMY"},
        )
        trigger["triggers"][0]["actions"] = [
            {"type": "cancel_active_skill"}
        ]
        battle = _battle(
            [trigger], [_active()], a1_speed=300, b1_speed=10
        )
        battle.run()
        records = [
            record
            for record in battle.scheduler.records
            if record.actor_id == "B1" and record.skill_id == "active_probe"
        ]
        self.assertTrue(records)
        self.assertEqual(records[0].status, "ACTIVATION_FAILED")

    def test_skill_before_precedes_skill_after(self) -> None:
        ready = _trigger_skill(
            "ACTIVE_SKILL_BEFORE", skill_id="trigger_ready"
        )
        activated = _trigger_skill(
            "ACTIVE_SKILL_AFTER",
            state="barrier",
            skill_id="trigger_activated",
        )
        battle = _battle([_active(), ready, activated])
        battle.run()
        ready_seq = [
            event.sequence
            for event in _state_events(battle, "insight")
        ]
        activated_seq = [
            event.sequence
            for event in _state_events(battle, "barrier")
        ]
        self.assertTrue(ready_seq)
        self.assertTrue(activated_seq)
        self.assertLess(min(ready_seq), min(activated_seq))

    def test_preparing_skill_timing_sequence(self) -> None:
        # v5.14 准备类战法事件流程：准备回合 = 发动战法（BEFORE，取消窗口）
        # → 准备开始（PREPARE_SKILL_START）→ 准备前效果（其目标选择后发布
        # 一次 CAST）；第二回合 = 正式效果目标选择后发布 CAST → 发动后
        # （AFTER，只在正式效果结算完发一次）。四个时机合计触发 5 次。
        # v4.62 重施规则：洞察不可叠加、不可刷新——同一持有者只落地 1 个，
        # 其余 4 次判定无效。
        trigger = _trigger_skill_many(
            [
                "PREPARE_SKILL_START",
                "ACTIVE_SKILL_BEFORE",
                "ACTIVE_SKILL_CAST",
                "ACTIVE_SKILL_AFTER",
            ]
        )
        battle = _battle([_active("prepared_probe", prepared=True), trigger])
        battle.run()
        events = _state_events(battle)
        self.assertEqual(len(events), 1)
        rejected = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLICATION_REJECTED"
            and event.payload.get("state_id") == "insight"
            and event.payload.get("reason") == "REAPPLY_ALREADY_HELD"
        ]
        self.assertEqual(len(rejected), 4)

    def test_prepared_actual_resolution_does_not_trigger_after_again(self) -> None:
        trigger = _trigger_skill("ACTIVE_SKILL_AFTER")
        battle = _battle(
            [_active("prepared_probe", prepared=True), trigger], rounds=2
        )
        battle.run()
        self.assertTrue(_state_events(battle))
        # v5.14：准备类战法的「发动后」只在正式效果结算完（第二回合）触发
        # 一次；准备回合不再提前触发。
        self.assertEqual(len(_state_events(battle)), 1)

    def test_prepare_probe_precedes_prepare_effects(self) -> None:
        # v5.14：「准备开始」保留在准备前效果之前（用户裁决），位于神机
        # 妙算取消窗口之后。
        trigger = _trigger_skill("PREPARE_SKILL_START")
        battle = _battle(
            [_active("prepared_probe", prepared=True), trigger], rounds=2
        )
        battle.run()
        probe = [
            event.sequence
            for event in _state_events(battle, "insight")
            if event.event_type.name == "STATE_APPLIED"
        ]
        prepared = [
            event.sequence
            for event in _state_events(battle, "barrier")
            if event.event_type.name == "STATE_APPLIED"
        ]
        self.assertTrue(probe)
        self.assertTrue(prepared)
        self.assertLess(min(probe), min(prepared))


class DamageAndNormalTimingTests(unittest.TestCase):
    def test_damage_received_fires_for_self(self) -> None:
        trigger = _trigger_skill(
            "DAMAGE_RECEIVED",
            conditions={"subject_side": "SELF"},
        )
        battle = _battle([trigger], [], a1_speed=10, b1_speed=300)
        battle.run()
        self.assertTrue(_state_events(battle))

    def test_damage_dealt_can_match_enemy_subject(self) -> None:
        trigger = _trigger_skill(
            "DAMAGE_DEALT",
            conditions={"subject_side": "ENEMY"},
        )
        battle = _battle([trigger], [], a1_speed=10, b1_speed=300)
        battle.run()
        self.assertTrue(_state_events(battle))

    def test_damage_source_filter_ignores_normal_attack(self) -> None:
        trigger = _trigger_skill(
            "DAMAGE_DEALT",
            conditions={"damage_source_types": ["SKILL"]},
        )
        battle = _battle([trigger], [], a1_speed=10, b1_speed=300)
        battle.run()
        self.assertFalse(_state_events(battle))

    def test_damage_trigger_does_not_self_recurse(self) -> None:
        trigger = _trigger_skill("DAMAGE_RECEIVED")
        trigger["triggers"][0]["actions"] = [
            {
                "type": "damage",
                "damage_type": "WEAPON",
                "coefficient": 0.1,
                "target": "SINGLE_RANDOM_ENEMY",
            }
        ]
        battle = _battle([trigger], [], rounds=1, a1_speed=10, b1_speed=300)
        battle.run()
        self.assertTrue(
            any(
                event.event_type.name == "DAMAGE_DEALT"
                for event in battle.context.event_bus.history
            )
        )

    def test_normal_attack_before_fires_before_damage(self) -> None:
        # 主体 = 攻击者：自己即将被普攻写 target_side: SELF。
        trigger = _trigger_skill(
            "NORMAL_ATTACK_BEFORE",
            conditions={"subject_side": "ANY", "target_side": "SELF"},
        )
        battle = _battle([trigger], [], a1_speed=10, b1_speed=300)
        battle.run()
        applied = [
            event.sequence
            for event in _state_events(battle)
            if event.event_type.name == "STATE_APPLIED"
        ]
        damage = [
            event.sequence
            for event in battle.context.event_bus.history
            if event.event_type.name == "DAMAGE_DEALT"
            and event.actor_id == "B1"
            and event.target_id == "A1"
        ]
        self.assertTrue(applied)
        self.assertTrue(damage)
        self.assertLess(min(applied), min(damage))

    def test_ally_excludes_self_and_team_includes_self(self) -> None:
        ally = _trigger_skill(
            "NORMAL_ATTACK_AFTER",
            conditions={"subject_side": "ALLY"},
            skill_id="trigger_ally",
        )
        team = _trigger_skill(
            "NORMAL_ATTACK_AFTER",
            conditions={"subject_side": "TEAM"},
            state="barrier",
            skill_id="trigger_team",
        )
        battle = _battle([ally, team], [], a1_speed=300, b1_speed=10)
        battle.context.current_round = 1
        trigger_system = battle.systems.skill_trigger_system
        trigger_system.on_normal_attack_after(
            battle.context, battle.context.get_unit("A1"), "B1"
        )
        self.assertFalse(
            battle.context.states.find(owner_id="A1", state_id="insight")
        )
        self.assertTrue(
            battle.context.states.find(owner_id="A1", state_id="barrier")
        )

    def test_single_commander_filter(self) -> None:
        trigger = _trigger_skill(
            "NORMAL_ATTACK_AFTER",
            conditions={
                "subject_side": "TEAM",
                "subject_position": "COMMANDER",
            },
        )
        battle = _battle([trigger], [], a1_speed=300, b1_speed=10)
        battle.context.current_round = 1
        trigger_system = battle.systems.skill_trigger_system
        trigger_system.on_normal_attack_after(
            battle.context, battle.context.get_unit("B1"), "A1"
        )
        self.assertFalse(
            battle.context.states.find(owner_id="A1", state_id="insight")
        )
        trigger_system.on_normal_attack_after(
            battle.context, battle.context.get_unit("A1"), "B1"
        )
        self.assertTrue(
            battle.context.states.find(owner_id="A1", state_id="insight")
        )


if __name__ == "__main__":
    unittest.main()
