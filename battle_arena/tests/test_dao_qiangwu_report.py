# -*- coding:utf-8 -*-
"""刀出如霆/枪舞如风/锦囊妙计战报（2026-11-16 用户确认口径）。

- 刀出如霆：3 次重复每次“伤害+掠阵”、目标逐次随机（回归锚定）；
  倒戈目标=数组条目 [自身, 随机友军优先张苞]；
- 枪舞如风：本回合门控=qiang_wu_mark duration=1（回归锚定）；
- 锦囊妙计：跳过判定成功/失败写入战报行（BATTLE_NOTE）。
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


def _collect(battle, event_type):
    events: list = []
    battle.context.event_bus.subscribe(event_type, events.append)
    return events


def _lve_targets(applied):
    return [
        e.payload.get("owner_id")
        for e in applied
        if e.payload.get("state_id") == "lve_zhen"
    ]


DAO_COPY = {
    "id": "dao_probe", "type": "ACTIVE", "activation_chance": 1.0,
    "preparation": "REQUIRED", "target": "SELF",
    "actions": [
        {"type": "group",
         "target": [
             {"target": "SELF"},
             {"target": "SINGLE_RANDOM_ALLY",
              "priority_names": ["张苞"]},
         ],
         "actions": [{"type": "state", "state_id": "weapon_lifesteal",
                      "rate": 0.3, "duration": 2, "removable": True}]},
        {"type": "repeat", "min": 3, "max": 3, "actions": [
            {"type": "group", "target": "SINGLE_RANDOM_ENEMY", "actions": [
                {"type": "damage", "damage_type": "WEAPON",
                 "coefficient": 1.8},
                {"type": "state", "state_id": "lve_zhen", "duration": 99,
                 "stack_mode": "instance", "max_stacks": 2,
                 "removable": True}]},
        ]},
    ],
    "triggers": [
        {"event": "STATE_STACKS_REACHED", "chance": 1.0,
         "conditions": {"stack_state_id": "lve_zhen",
                        "stack_threshold": 2},
         "actions": [
             {"type": "remove_state", "state_id": "lve_zhen",
              "target": "TRIGGER_TARGET"},
             {"type": "state", "state_id": "arena_incoming_up",
              "rate": 0.3, "damage_type": "WEAPON",
              "target": "TRIGGER_TARGET", "duration": 2,
              "stack_mode": "instance", "max_stacks": 10,
              "removable": True}]},
    ],
}


class DaoLveZhenRepeatTests(unittest.TestCase):
    """回归：3 次重复每次伤害+掠阵，目标逐次随机，叠满移除+受伤提升。"""

    def test_three_repeats_each_apply_lve_zhen(self) -> None:
        config = {
            "max_rounds": 2,
            "teams": [
                {"generals": [
                    _general("关兴", speed=110, inherent=DAO_COPY),
                    _general("张苞", position="DEPUTY_1", speed=105),
                ]},
                {"generals": [
                    _general("敌1"), _general("敌2", position="DEPUTY_1"),
                ]},
            ],
        }
        battle = build_battle(parse_config(config), seed=3)
        applied = _collect(battle, EventType.STATE_APPLIED)
        removed = _collect(battle, EventType.STATE_REMOVED)
        battle.run()
        targets = _lve_targets(applied)
        self.assertEqual(len(targets), 3, "三次重复应各施加 1 层掠阵")
        removed_count = sum(
            1 for e in removed if e.payload.get("state_id") == "lve_zhen"
        )
        self.assertEqual(removed_count, 2, "叠满 2 层应移除两实例")
        buffed = [
            e for e in applied
            if e.payload.get("state_id") == "arena_incoming_up"
            and e.payload.get("source_skill_id") == "dao_probe"
        ]
        self.assertTrue(buffed, "叠满目标应获得受到兵刃伤害提升 30%")
        # 目标随机且可能重复，但只应落在敌军（B1/B2）
        self.assertTrue(
            set(targets) <= {"B1", "B2"}, "掠阵只应落在敌军"
        )


class DaoLifestealTargetTests(unittest.TestCase):
    """倒戈数组目标：固定自身 + 随机友军（有张苞必选张苞）。"""

    def test_zhang_bao_present_is_picked(self) -> None:
        config = {
            "max_rounds": 2,
            "teams": [
                {"generals": [
                    _general("关兴", speed=110, inherent=DAO_COPY),
                    _general("张苞", position="DEPUTY_1", speed=105),
                    _general("张飞", position="DEPUTY_2", speed=104),
                ]},
                {"generals": [_general("敌1")]},
            ],
        }
        battle = build_battle(parse_config(config), seed=3)
        applied = _collect(battle, EventType.STATE_APPLIED)
        battle.run()
        holders = {
            e.payload.get("owner_id")
            for e in applied
            if e.payload.get("state_id") == "weapon_lifesteal"
        }
        ids = {u.name: u.unit_id for u in battle.context.units.values()}
        self.assertEqual(holders, {ids["关兴"], ids["张苞"]},
                         "有张苞时倒戈应为 关兴+张苞")

    def test_zhang_bao_absent_picks_random_ally(self) -> None:
        config = {
            "max_rounds": 2,
            "teams": [
                {"generals": [
                    _general("关兴", speed=110, inherent=DAO_COPY),
                    _general("张飞", position="DEPUTY_1", speed=105),
                ]},
                {"generals": [_general("敌1")]},
            ],
        }
        battle = build_battle(parse_config(config), seed=3)
        applied = _collect(battle, EventType.STATE_APPLIED)
        battle.run()
        holders = {
            e.payload.get("owner_id")
            for e in applied
            if e.payload.get("state_id") == "weapon_lifesteal"
        }
        ids = {u.name: u.unit_id for u in battle.context.units.values()}
        self.assertIn(ids["关兴"], holders, "自身条目固定获得倒戈")
        self.assertEqual(len(holders), 2, "无张苞时随机友军条目取另一人")
        self.assertNotEqual(holders, {ids["关兴"]}, "随机友军不应再选中自己")

    def test_solo_owner_gets_lifesteal_alone(self) -> None:
        config = {
            "max_rounds": 2,
            "teams": [
                {"generals": [
                    _general("关兴", speed=110, inherent=DAO_COPY),
                ]},
                {"generals": [_general("敌1")]},
            ],
        }
        battle = build_battle(parse_config(config), seed=3)
        applied = _collect(battle, EventType.STATE_APPLIED)
        battle.run()
        holders = {
            e.payload.get("owner_id")
            for e in applied
            if e.payload.get("state_id") == "weapon_lifesteal"
        }
        ids = {u.name: u.unit_id for u in battle.context.units.values()}
        self.assertEqual(holders, {ids["关兴"]},
                         "队内无友军时随机友军条目跳过，仅自身获得")


class QiangWuRoundGateTests(unittest.TestCase):
    """回归：枪舞如风本回合门控=qiang_wu_mark duration=1。"""

    def test_mark_last_one_round(self) -> None:
        qiangwu = {
            "id": "qiangwu_probe", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "FIXED_ALL_TEAM",
            "apply_states": [{"state_id": "barrier", "uses": 2,
                              "duration": 2, "removable": True}],
            "triggers": [
                {"event": "ACTIVE_SKILL_AFTER", "chance": 1.0,
                 "conditions": {"source_skill_self": True},
                 "actions": [{"type": "state", "state_id": "qiang_wu_mark",
                              "target": "SELF", "duration": 1,
                              "removable": False}]},
            ],
        }
        config = {
            "max_rounds": 2,
            "teams": [
                {"generals": [
                    _general("张苞", speed=110, inherent=qiangwu),
                ]},
                {"generals": [_general("敌1")]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        applied = _collect(battle, EventType.STATE_APPLIED)
        battle.run()
        marks = [
            e for e in applied
            if e.payload.get("state_id") == "qiang_wu_mark"
        ]
        self.assertTrue(marks, "发动后应获得枪舞标记（本回合门控）")


class JinNangReportNoteTests(unittest.TestCase):
    """锦囊妙计跳过判定写入战报行（成功/失败文案逐字）。"""

    @staticmethod
    def _jin_nang(skip_chance: float) -> dict:
        return {
            "id": "jinnang_probe", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "ROUND_START", "chance": 1.0, "trigger_round": 1,
                 "actions": [{"type": "state", "state_id":
                              "arena_activation_up", "rate": 1.0,
                              "skill_type": "ACTIVE",
                              "skill_slot": "INHERENT",
                              "skip_prepare_chance": skip_chance,
                              "target": "SINGLE_RANDOM_ALLY",
                              "duration": 1, "removable": True}]},
            ],
        }

    PREP_SKILL = {
        "id": "蓄势一击", "type": "ACTIVE", "activation_chance": 1.0,
        "preparation": "REQUIRED", "target": "SINGLE_RANDOM_ENEMY",
        "damages": [{"damage_type": "WEAPON", "coefficient": 1.0}],
    }

    def _run(self, skip_chance: float):
        config = {
            "max_rounds": 2,
            "teams": [
                {"generals": [
                    _general("军师", speed=110,
                             inherent=self._jin_nang(skip_chance)),
                    _general("猛将", position="DEPUTY_1", speed=105,
                             inherent=self.PREP_SKILL),
                ]},
                {"generals": [_general("敌1")]},
            ],
        }
        battle = build_battle(parse_config(config), seed=9)
        notes = _collect(battle, EventType.BATTLE_NOTE)
        battle.run()
        report_text = rpt.render_report(battle.context,
                                        battle.scheduler.records)
        messages = [e.payload.get("message") for e in notes]
        return report_text, messages

    def test_success_note_in_report(self) -> None:
        report_text, messages = self._run(1.0)
        self.assertIn("锦囊妙计判定成功，蓄势一击跳过准备", messages)
        self.assertIn("锦囊妙计判定成功，蓄势一击跳过准备", report_text)
        self.assertNotIn("锦囊妙计判定失败", messages)

    def test_failure_note_in_report(self) -> None:
        report_text, messages = self._run(0.0)
        self.assertIn("锦囊妙计判定失败", messages)
        self.assertIn("锦囊妙计判定失败", report_text)
        self.assertFalse(
            any("判定成功" in m for m in messages),
            "判定失败时不应出现成功文案",
        )


if __name__ == "__main__":
    unittest.main()
