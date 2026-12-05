# -*- coding:utf-8 -*-
"""万军取将（v4.74，2026-12-02 用户口径，张飞候选自带）。

描述："战斗中，自身无法普通攻击但获得30%倒戈，且每回合有80%概率（受武力影响）
对敌军全体造成兵刃伤害（伤害率116%）。"（受武力影响 a=b=1600, c=1）

- 自身无法普通攻击 = 给自身施加缴械（持有即 100% 封普攻；库内首个负面自挂）；
- 30% 倒戈 = weapon_lifesteal；
- 每回合 = ACTION_START_SKILLS 触发器（持有者行动开始；v4.76 由 ROUND_START 改，
  按指南 5.4.2 "每回合"口径，用户 2026-12-02 确认）。

张飞携带万军取将须先经 inherent_skill_choice 切换（自带战法多选一）。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena.config import parse_config
from battle_arena.web_data import load_catalog
from sgs_v2.battle_core.events import EventType

ROOT = Path(__file__).resolve().parents[1]
SKILL_ID = "wan_jun_qu_jiang"


def _entry():
    raw = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
    skill = json.loads(json.dumps(raw["skill_library"][SKILL_ID]))
    skill["id"] = SKILL_ID
    return skill


def _battle(*, zhang_speed=100, enemy_attack=1, max_rounds=2, seed=5):
    skill = _entry()
    config = parse_config({
        "max_rounds": max_rounds, "seed": seed, "skill_library": {SKILL_ID: skill},
        "teams": [
            {"generals": [{
                "name": "张飞", "position": "COMMANDER", "troops": 10000,
                "attack": 400, "defense": 200, "speed": zhang_speed,
                "intelligence": 100, "inherent_skill": SKILL_ID,
                "troop_type": "SPEAR", "aptitudes": {"SPEAR": "S"},
            }]},
            {"generals": [
                {"name": "敌", "position": "COMMANDER", "troops": 10000,
                 "attack": enemy_attack, "defense": 100, "speed": 10,
                 "intelligence": 100, "troop_type": "SPEAR",
                 "aptitudes": {"SPEAR": "S"}},
                {"name": "敌2", "position": "DEPUTY_1", "troops": 10000,
                 "attack": 1, "defense": 100, "speed": 10, "intelligence": 100,
                 "troop_type": "SPEAR", "aptitudes": {"SPEAR": "S"}},
            ]},
        ],
    })
    return build_battle(config, seed=seed)


def _unit(battle, name):
    for unit in battle.context.units.values():
        if getattr(unit, "name", None) == name:
            return unit
    raise AssertionError(f"unit not found: {name}")


class WanJunQuJiangTests(unittest.TestCase):
    def test_cannot_normal_attack_but_can_cast_active(self) -> None:
        # 无法普通攻击：整个战斗张飞没有任何 NORMAL_ATTACK 事件；
        # 战法（若有主动）仍可发动——此处至少验证缴械落地。
        battle = _battle(max_rounds=2)
        normal_attacks = []
        applied = []
        battle.context.event_bus.subscribe(
            EventType.NORMAL_ATTACK, lambda e: normal_attacks.append(e))
        battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED, lambda e: applied.append(e))
        battle.run()
        zhang = _unit(battle, "张飞")
        self.assertEqual([e for e in normal_attacks if e.actor_id == zhang.unit_id], [],
                         "万军取将：自身无法普通攻击")
        disarms = [e for e in applied
                   if (e.payload or {}).get("state_id") == "disarm"
                   and e.target_id == zhang.unit_id]
        self.assertTrue(disarms, "缴械已施加给自身")

    def test_lifesteal_granted(self) -> None:
        battle = _battle(max_rounds=2)
        applied = []
        battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED, lambda e: applied.append(e))
        battle.run()
        zhang = _unit(battle, "张飞")
        lifesteal = [e for e in applied
                     if (e.payload or {}).get("state_id") == "weapon_lifesteal"
                     and e.target_id == zhang.unit_id]
        self.assertTrue(lifesteal, "30% 倒戈已施加")

    def test_action_start_aoe_damage_scales_with_attack(self) -> None:
        # 第 1 回合持有者行动开始：80% × (400+1600)/1600 = 100% → 概率触发并伤害
        # 敌军全体；每回合一次，且全部发生在持有者行动期间（不是回合开始时）。
        battle = _battle(max_rounds=2)
        damage, acting = [], []
        current = {"actor": None}

        def on_event(event):
            if event.event_type == EventType.UNIT_ACTION_STARTED:
                current["actor"] = event.actor_id
                acting.append(("start", event.round_no, event.actor_id))
            elif event.event_type == EventType.UNIT_ACTION_ENDED:
                if current["actor"] == event.actor_id:
                    current["actor"] = None
            elif event.event_type == EventType.DAMAGE_DEALT:
                damage.append((event, current["actor"]))

        for event_type in (EventType.UNIT_ACTION_STARTED, EventType.UNIT_ACTION_ENDED,
                           EventType.DAMAGE_DEALT):
            battle.context.event_bus.subscribe(event_type, on_event)
        battle.run()
        zhang = _unit(battle, "张飞")
        self.assertGreaterEqual(len(acting), 2, "持有者两回合都有行动")
        aoe = [(event, actor) for event, actor in damage
               if (event.payload or {}).get("source_skill_id") == SKILL_ID]
        self.assertTrue(aoe, "每回合全体兵刃应触发")
        self.assertEqual({actor for _event, actor in aoe}, {zhang.unit_id},
                         "全体兵刃全部在持有者行动期间触发")
        self.assertEqual({event.round_no for event, _actor in aoe}, {1, 2}, "每回合都有")
        self.assertEqual({event.target_id for event, _actor in aoe},
                         {u.unit_id for u in battle.context.units.values()
                          if u.team_id != zhang.team_id},
                         "对敌军全体")
        for event, _actor in aoe:
            self.assertEqual((event.payload or {}).get("damage_type"), "WEAPON")
            self.assertAlmostEqual((event.payload or {}).get("coefficient"), 1.16)

    def test_holder_suppressed_by_false_report(self) -> None:
        # 指挥战法被伪报 → 回合内触发器（ACTION_START_SKILLS 全体兵刃）停发。
        # 注意：PRE_BATTLE_SKILL 的缴械 / 倒戈在先手方战前阶段先于敌方伪报
        # 触发，合法落地（战前顺序），不在断言范围。
        fr = {"id": "fr_src", "type": "COMMAND", "target": "SELF",
              "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
                  {"type": "state", "state_id": "false_report",
                   "target": "SINGLE_DETERMINISTIC_ENEMY",
                   "expires_round": 9, "removable": True}]}]}
        skill = _entry()
        config = parse_config({
            "max_rounds": 2, "seed": 5,
            "skill_library": {SKILL_ID: skill, "fr_src": fr},
            "teams": [
                {"generals": [{
                    "name": "张飞", "position": "COMMANDER", "troops": 10000,
                    "attack": 400, "defense": 200, "speed": 100,
                    "intelligence": 100, "inherent_skill": SKILL_ID,
                    "troop_type": "SPEAR", "aptitudes": {"SPEAR": "S"},
                }]},
                {"generals": [
                    {"name": "敌", "position": "COMMANDER", "troops": 10000,
                     "attack": 1, "defense": 100, "speed": 10,
                     "intelligence": 100, "inherent_skill": fr,
                     "troop_type": "SPEAR", "aptitudes": {"SPEAR": "S"}},
                    {"name": "敌2", "position": "DEPUTY_1", "troops": 10000,
                     "attack": 1, "defense": 100, "speed": 10,
                     "intelligence": 100, "troop_type": "SPEAR",
                     "aptitudes": {"SPEAR": "S"}},
                ]},
            ],
        })
        battle = build_battle(config, seed=5)
        damage = []
        battle.context.event_bus.subscribe(
            EventType.DAMAGE_DEALT, lambda e: damage.append(e))
        battle.run()
        aoe = [e for e in damage
               if (e.payload or {}).get("source_skill_id") == SKILL_ID]
        self.assertEqual(aoe, [], "被伪报期间 ACTION_START_SKILLS 兵刃停发")


if __name__ == "__main__":
    unittest.main()
