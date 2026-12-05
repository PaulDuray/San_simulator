# -*- coding:utf-8 -*-
"""触发器 event 数组可混装任意触发时机（v4.76，2026-12-02 用户口径）。

口径（胜勇逐寇）："成功发动主动 / 突击战法后"与"造成伤害后"是同一组动作，应写成
**一条**触发器、每回合上限合计；拆成两条会导致效果计数不正确，而且不优雅。

语义：数组 = 多条单事件触发器共用动作 / 条件 / 次数上限。各时机仍按各自规则解释——
战法发动 / 普攻类事件主体缺省自己，伤害 / 受疗 / 行动类事件不套用缺省。

重入守卫按"触发器 × 时机"：自身动作执行期间同一时机不再触发，其它时机仍可
触发（与拆写一致；第①段的攻击造成伤害照旧再判一次"造成伤害后"）。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import ConfigError, parse_config
from sgs_v2.battle_core.events import EventType

SKILL_ID = "mixed_events_probe"
TINY_DAMAGE = {
    "type": "damage", "damage_type": "WEAPON", "coefficient": 0.05,
    "target": "FIXED_ALL_ENEMIES",
}
MARK_STATE = {   # 可叠加：每次触发都是一条新的 STATE_APPLIED，便于计数
    "type": "state", "state_id": "arena_incoming_down", "rate": 0.01,
    "target": "SELF", "duration": 1, "removable": True, "stack_mode": "accumulate",
}
DISARM_SELF = {
    "event": "PRE_BATTLE_SKILL", "chance": 1.0,
    "actions": [{"type": "state", "state_id": "disarm", "target": "SELF",
                 "duration": 99, "removable": True}],
}


def _skill(events, actions, *, extra_triggers=(), **trigger_fields):
    trigger = {"event": events, "chance": 1.0, "actions": actions}
    trigger.update(trigger_fields)
    return {"id": SKILL_ID, "name": "测试·混装时机", "type": "PASSIVE",
            "target": "SELF", "triggers": [trigger, *extra_triggers]}


def _general(name, position="COMMANDER", **extra):
    general = {
        "name": name, "position": position, "troops": 10000,
        "attack": 100, "defense": 100, "speed": 100, "intelligence": 100,
        "troop_type": "SPEAR", "aptitudes": {"SPEAR": "S"},
    }
    general.update(extra)
    return general


def _holder(**extra):
    return _general("持有者", inherent_skill=SKILL_ID, speed=300, **extra)


def _battle(skill, team_a, team_b, *, max_rounds=2, seed=5):
    config = parse_config({
        "max_rounds": max_rounds, "seed": seed,
        "skill_library": {SKILL_ID: skill},
        "teams": [{"generals": team_a}, {"generals": team_b}],
    })
    return build_battle(config, seed=seed)


def _collect(battle, event_type):
    events = []
    battle.context.event_bus.subscribe(event_type, lambda e: events.append(e))
    return events


def _skill_damage(events):
    return [e for e in events
            if (e.payload or {}).get("source_skill_id") == SKILL_ID]


def _marks(events):
    return [e for e in events
            if (e.payload or {}).get("source_skill_id") == SKILL_ID
            and (e.payload or {}).get("state_id") == "arena_incoming_down"]


class ParseTests(unittest.TestCase):
    def _parse(self, events, **extra):
        skill = _skill(events, [TINY_DAMAGE], **extra)
        parse_config({
            "max_rounds": 1, "skill_library": {SKILL_ID: skill},
            "teams": [{"generals": [_holder()]}, {"generals": [_general("敌")]}],
        })
        return skill

    def test_accepts_any_timing_in_array(self) -> None:
        from battle_arena.config import parse_skill_spec

        events = ["ACTIVE_SKILL_AFTER", "ASSAULT_SKILL_AFTER", "DAMAGE_DEALT"]
        skill = self._parse(events)
        spec = parse_skill_spec(SKILL_ID, f"$.skill_library.{SKILL_ID}", {SKILL_ID: skill})
        self.assertEqual(spec.triggers[0].event, "ACTIVE_SKILL_AFTER")
        self.assertEqual(spec.triggers[0].event_names, tuple(events))

    def test_still_rejects_bad_arrays(self) -> None:
        with self.assertRaises(ConfigError):
            self._parse(["ROUND_START", "ROUND_START"])          # 重复
        with self.assertRaises(ConfigError):
            self._parse([])                                       # 空
        with self.assertRaises(ConfigError):
            self._parse(["ROUND_START", "NOT_AN_EVENT"])          # 未知
        with self.assertRaises(ConfigError):
            self._parse(["ALLY_SKILL_ACTIVATED"])                 # 退役名
        with self.assertRaises(ConfigError):
            self._parse(["ACTIVE_SKILL_AFTER"], conditions={"skill_types": ["ACTIVE"]})


class DispatchTests(unittest.TestCase):
    """专用派发器（战前 / 回合 / 行动…）按观察集合匹配，不再只看数组首项。"""

    def _run(self, skill, team_a=None, team_b=None, *, max_rounds=2):
        battle = _battle(skill, team_a or [_holder()],
                         team_b or [_general("敌", attack=1, speed=10)],
                         max_rounds=max_rounds)
        damage = _collect(battle, EventType.DAMAGE_DEALT)
        battle.run()
        return _skill_damage(damage)

    def test_non_first_dedicated_timings_still_fire(self) -> None:
        # ROUND_START 与 ACTION_START_SKILLS 各自都是专用派发器；ROUND_START
        # 排在数组第二位也必须派发。两回合：每回合 回合开始 1 次 + 行动开始 1 次。
        hits = self._run(_skill(["ACTION_START_SKILLS", "ROUND_START"], [TINY_DAMAGE]))
        per_round = {}
        for event in hits:
            per_round[event.round_no] = per_round.get(event.round_no, 0) + 1
        self.assertEqual(per_round, {1: 2, 2: 2})

    def test_cap_is_shared_across_timings(self) -> None:
        # 同一条触发器挂两个时机、每回合上限 1：每回合只有先到的时机触发。
        merged = _skill(["ACTION_START_SKILLS", "ROUND_START"], [TINY_DAMAGE],
                        max_fires_per_round=1)
        self.assertEqual(len(self._run(merged)), 2)

        # 对照：拆成两条单事件触发器时上限各算（每回合 2 次）——这正是
        # 胜勇逐寇要合并成一条的原因。
        split = {
            "id": SKILL_ID, "name": "拆写", "type": "PASSIVE", "target": "SELF",
            "triggers": [
                {"event": "ACTION_START_SKILLS", "chance": 1.0,
                 "max_fires_per_round": 1, "actions": [TINY_DAMAGE]},
                {"event": "ROUND_START", "chance": 1.0,
                 "max_fires_per_round": 1, "actions": [TINY_DAMAGE]},
            ],
        }
        self.assertEqual(len(self._run(split)), 4)

    def test_action_event_relationship_inside_array(self) -> None:
        # ALLY_ACTION_START（同队含自己）+ ROUND_START：一回合内 回合开始 1 次
        # + 持有者行动 1 次 + 友军行动 1 次；敌军行动不触发。
        ally = _general("友军", position="DEPUTY_1", speed=200)
        skill = _skill(["ALLY_ACTION_START", "ROUND_START"], [TINY_DAMAGE])
        hits = self._run(skill, [_holder(), ally], max_rounds=1)
        self.assertEqual(len(hits), 3)

        # SELF_ACTION_START 只看自己：回合开始 1 次 + 持有者行动 1 次。
        skill = _skill(["SELF_ACTION_START", "ROUND_START"], [TINY_DAMAGE])
        hits = self._run(skill, [_holder(), ally], max_rounds=1)
        self.assertEqual(len(hits), 2)

    def test_default_subject_is_judged_per_event(self) -> None:
        # 持有者被缴械、无主动战法：自己从不造成伤害，每回合只挨敌军普攻。
        # 不写 subject_side：DAMAGE_DEALT 不套用"主体缺省自己" → 敌军的伤害也触发；
        # 写 subject_side: SELF → 整场不触发。
        enemy = [_general("敌", attack=200, speed=10)]

        def run(conditions):
            skill = _skill(["ACTIVE_SKILL_AFTER", "DAMAGE_DEALT"], [MARK_STATE],
                           extra_triggers=[DISARM_SELF], conditions=conditions)
            battle = _battle(skill, [_holder()], enemy)
            applied = _collect(battle, EventType.STATE_APPLIED)
            battle.run()
            return len(_marks(applied))

        self.assertGreaterEqual(run({}), 1, "敌军造成的伤害也触发（无缺省自己）")
        self.assertEqual(run({"subject_side": "SELF"}), 0, "限定自己后不触发")

    def test_reentry_guard_is_per_timing(self) -> None:
        # 重入守卫按"触发器 × 时机"：同一条触发器执行动作期间，同一时机不再
        # 触发（防无限递归），数组里其它时机仍可触发——与拆成两条时一致。
        # 持有者每回合：主动伤害(1) → 动作伤害不再触发；主动发动后(2) → 动作
        # 伤害按另一时机触发(3) → 不再触发；普攻伤害(4)。单事件对照：每回合 2。
        active = {"id": "t_active", "type": "ACTIVE", "activation_chance": 1.0,
                  "target": "SINGLE_DETERMINISTIC_ENEMY",
                  "damage": {"type": "WEAPON", "coefficient": 0.1}}

        def per_round(events):
            skill = _skill(events, [TINY_DAMAGE], conditions={"subject_side": "SELF"})
            config = parse_config({
                "max_rounds": 2, "seed": 5,
                "skill_library": {SKILL_ID: skill, "t_active": active},
                "teams": [
                    {"generals": [_holder(carried_skills=["t_active"])]},
                    {"generals": [_general("敌", attack=1, speed=10)]},
                ],
            })
            battle = build_battle(config, seed=5)
            damage = _collect(battle, EventType.DAMAGE_DEALT)
            battle.run()
            counts = {}
            for event in _skill_damage(damage):
                counts[event.round_no] = counts.get(event.round_no, 0) + 1
            return counts

        self.assertEqual(
            per_round(["ACTIVE_SKILL_AFTER", "DAMAGE_DEALT"]), {1: 4, 2: 4})
        self.assertEqual(per_round(["DAMAGE_DEALT"]), {1: 2, 2: 2})


if __name__ == "__main__":
    unittest.main()
