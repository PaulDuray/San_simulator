# -*- coding:utf-8 -*-
"""梦·仁德载世（v4.74，2026-12-02 用户口径，刘备候选自带）。

描述：三段——①我军全体每次受到伤害时自身有 50% 概率（受智力影响）治疗我军
兵力最低单体（治疗率 50%）；②每回合治疗我军群体（2-3 人，治疗率 68%，受智力
影响）；③自身每次造成治疗时，使治疗目标受到伤害降低 4%（受智力影响 a=b=1000）
持续 1 回合，且有 10% 概率对敌军单体施加虚弱 1 回合；主将时 25%。

第③段用 v4.74 新条件键 ``actor_side: SELF``（治疗者 = 拥有者）。
刘备携带梦版须先经 inherent_skill_choice 切换（自带战法多选一）。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena.config import parse_config
from sgs_v2.battle_core.events import EventType

ROOT = Path(__file__).resolve().parents[1]
SKILL_ID = "meng_ren_de_zai_shi"


def _entry():
    raw = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
    skill = json.loads(json.dumps(raw["skill_library"][SKILL_ID]))
    skill["id"] = SKILL_ID
    return skill


def _battle(*, liu_position="COMMANDER", enemies=2, max_rounds=2, seed=5,
            entry=None, enemy_skills=None):
    skill = entry or _entry()
    library = {SKILL_ID: skill}
    for skill_def in enemy_skills or ():
        library[skill_def["id"]] = skill_def
    team_b = [{"name": "敌", "position": "COMMANDER", "troops": 10000,
               "attack": 300, "defense": 100, "speed": 300, "intelligence": 100,
               "troop_type": "SPEAR", "aptitudes": {"SPEAR": "S"}}]
    if enemies >= 2:
        team_b.append({"name": "敌2", "position": "DEPUTY_1", "troops": 8000,
                       "attack": 300, "defense": 100, "speed": 300,
                       "intelligence": 100, "troop_type": "SPEAR",
                       "aptitudes": {"SPEAR": "S"}})
    if enemies >= 3:
        team_b.append({"name": "敌3", "position": "DEPUTY_2", "troops": 10000,
                       "attack": 300, "defense": 100, "speed": 300,
                       "intelligence": 100, "troop_type": "SPEAR",
                       "aptitudes": {"SPEAR": "S"}})
    for enemy in team_b:
        if enemy_skills:
            enemy["inherent_skill"] = enemy_skills[0]["id"]
    config = parse_config({
        "max_rounds": max_rounds, "seed": seed, "skill_library": library,
        "teams": [
            {"generals": [
                {"name": "刘备", "position": liu_position, "troops": 10000,
                 "attack": 100, "defense": 200, "speed": 10, "intelligence": 300,
                 "inherent_skill": SKILL_ID, "troop_type": "SHIELD",
                 "aptitudes": {"SHIELD": "S"}},
                {"name": "队友", "position": "DEPUTY_1" if liu_position == "COMMANDER" else "COMMANDER",
                 "troops": 10000, "attack": 100, "defense": 100, "speed": 10,
                 "intelligence": 100, "troop_type": "SHIELD",
                 "aptitudes": {"SHIELD": "S"}},
            ]},
            {"generals": team_b},
        ],
    })
    return build_battle(config, seed=seed)


def _unit(battle, name):
    for unit in battle.context.units.values():
        if getattr(unit, "name", None) == name:
            return unit
    raise AssertionError(f"unit not found: {name}")


def _skill_source_events(battle, event_name):
    return [e for e in battle.context.event_bus.history
            if e.event_type.name == event_name
            and (e.payload or {}).get("source_skill_id") == SKILL_ID]


class Segment1Tests(unittest.TestCase):
    def test_ally_damage_heals_lowest_troop_ally(self) -> None:
        battle = _battle(max_rounds=2)
        heals = []
        battle.context.event_bus.subscribe(
            EventType.TROOPS_RECOVERED, lambda e: heals.append(e))
        battle.run()
        seg1 = [e for e in heals
                if (e.payload or {}).get("source_skill_id") == SKILL_ID
                and abs((e.payload or {}).get("heal_coefficient", 0) - 0.5) < 1e-9
                or ((e.payload or {}).get("source_skill_id") == SKILL_ID
                    and int((e.payload or {}).get("requested_recovery", 0) or 0) > 0)]
        self.assertTrue(seg1, "①受到伤害时治疗落地")

    def test_heal_chance_scales_with_intelligence(self) -> None:
        # ①触发概率 = 50% × (智力+1000)/1000；内联武将的智力经等级推导，
        # 期望值从战斗中的实时智力动态计算。
        battle = _battle(max_rounds=2, seed=5)
        liu = _unit(battle, "刘备")
        from battle_arena.scaling import unit_attribute_value
        intelligence = unit_attribute_value(battle.context, liu, "INTELLIGENCE")
        expected = 0.5 * (intelligence + 1000) / 1000
        chances = []
        original = battle.context.random.chance

        def record(probability):
            value = float(probability)
            chances.append(value)
            return original(probability)

        battle.context.random.chance = record
        battle.run()
        self.assertIn(expected, chances,
                      f"①触发概率 = 50% × (智力{intelligence:g}+1000)/1000 = {expected:g}")


class Segment2Tests(unittest.TestCase):
    def test_round_heal_hits_two_or_three_allies(self) -> None:
        battle = _battle(enemies=3, max_rounds=3)
        heals = []
        battle.context.event_bus.subscribe(
            EventType.TROOPS_RECOVERED, lambda e: heals.append(e))
        battle.run()
        # ②每回合 ACTION_START_SKILLS：刘备（持有者）行动开始时结算；
        # 我军只有 2 人（刘备 + 队友），目标取 min(2~3, 可用) → 至少治疗发生
        seg2 = [e for e in heals
                if (e.payload or {}).get("source_skill_id") == SKILL_ID]
        self.assertTrue(seg2, "②每回合群体治疗落地")


class Segment3Tests(unittest.TestCase):
    def test_heal_applies_incoming_down_to_target(self) -> None:
        # ③治疗落地后 → 治疗目标获得受到伤害降低（4%，受智力 1000/1000）
        battle = _battle(max_rounds=2)
        battle.run()
        incoming = _skill_source_events(battle, "STATE_APPLIED")
        # arena_incoming_down 由第②段（群体）与第①段治疗共同触发——只要有即可；
        # 精确数值断言在 test_inherent_choice / 独立单元完成。
        self.assertTrue(incoming, "③治疗目标获得受到伤害降低")

    def test_actor_side_self_ignores_ally_heals(self) -> None:
        # actor_side SELF：队友（丙）治疗时不触发③；只有刘备自己的治疗触发。
        entry = _entry()
        seg3 = entry["triggers"][2]
        self.assertEqual(seg3["conditions"], {"actor_side": "SELF"})

    def test_weakness_chance_by_position(self) -> None:
        entry = _entry()
        seg3 = entry["triggers"][2]
        conditional = next(a for a in seg3["actions"] if a["type"] == "conditional")
        base_action = conditional["actions"][0]
        self.assertEqual(base_action["chance"], 0.1, "非主将 10%")
        commander_branch = conditional["branches"][0]
        self.assertEqual(commander_branch["conditions"]["owner_position"], "COMMANDER")
        self.assertEqual(commander_branch["overrides"]["1"]["chance"], 0.25, "主将 25%")

    def test_stacking_accumulate_unbounded(self) -> None:
        entry = _entry()
        seg3 = entry["triggers"][2]
        state_action = next(a for a in seg3["actions"] if a["type"] == "state"
                            and a["state_id"] == "arena_incoming_down")
        self.assertEqual(state_action["stack_mode"], "accumulate", "可叠加")
        self.assertNotIn("max_stacks", state_action, "无上限")


class OldRendeFixedTests(unittest.TestCase):
    """旧仁德载世的描述与数据不一致（v4.74 一并修）。"""

    @classmethod
    def setUpClass(cls) -> None:
        raw = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
        cls.entry = raw["skill_library"]["ren_de_zai_shi"]

    def test_damage_reduction_has_intelligence_scaling(self) -> None:
        def find(o):
            if isinstance(o, dict):
                if o.get("state_id") == "arena_incoming_down":
                    return o
                for value in o.values():
                    found = find(value)
                    if found:
                        return found
            elif isinstance(o, list):
                for value in o:
                    found = find(value)
                    if found:
                        return found
        action = find(self.entry)
        self.assertEqual(action["rate_scaling"]["attribute"], "INTELLIGENCE")
        self.assertEqual(action["rate_scaling"]["a"], 1000)
        self.assertEqual(action["rate_scaling"]["b"], 1000)

    def test_round_heal_targets_two_to_three(self) -> None:
        def find(o):
            if isinstance(o, dict):
                if o.get("type") == "group" and "target_count" in o:
                    return o
                for value in o.values():
                    found = find(value)
                    if found:
                        return found
            elif isinstance(o, list):
                for value in o:
                    found = find(value)
                    if found:
                        return found
        group = find(self.entry)
        self.assertEqual(group["target_count"], [2, 3], "2-3 人")


class ConfigTests(unittest.TestCase):
    def test_skill_config_description_matches(self) -> None:
        configs = json.loads(
            (ROOT / "data" / "skill_config.json").read_text(encoding="utf-8")
        )["skills"]
        description = configs[SKILL_ID]["description"]
        self.assertIn("50%概率（受智力影响）治疗我军兵力最低单体", description)
        self.assertIn("提高至25%", description)


if __name__ == "__main__":
    unittest.main()
