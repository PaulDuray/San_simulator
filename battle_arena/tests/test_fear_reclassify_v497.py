# -*- coding: utf-8 -*-
"""v4.97 恐惧重分类回归测试（2026-12-13 用户口径）。

恐惧 = 负面状态 + 控制状态：可净化（走等级净化机制）、驱散不作用、
重复施加 = 施加无效（不刷新）、刚毅 / 洞察对它一并生效（拦截新施加、
施加时净化已有）。
"""
import unittest

from battle_arena.builder import build_battle
from battle_arena.config import parse_config
from battle_arena.removability import CONTROL_STATE_IDS, state_side


def _general(name, pos, atk=10, dfn=100, spd=90):
    return {"name": name, "position": pos, "troops": 8000, "attack": atk,
            "defense": dfn, "speed": spd, "intelligence": 120}


FEAR_HIT = {"type": "state", "state_id": "fear",
            "target": "FIXED_ALL_ENEMIES",
            "duration": 99, "removable": True, "effect_chance": 1.0}


def _battle(skills, a_inherent=None, seed=7):
    battle = build_battle(parse_config({
        "skill_library": skills,
        "teams": [
            {"generals": [dict(_general("甲", "COMMANDER"),
                                **({"inherent_skill": a_inherent}
                                   if a_inherent else {}))]},
            {"generals": [dict(_general("乙", "COMMANDER", 400, 10, 300),
                               inherent_skill="fear_src")]},
        ],
    }), seed=seed)
    battle.run()
    return battle


def _fear_events(battle):
    return [e for e in battle.context.event_bus.history
            if (e.payload or {}).get("state_id") == "fear"]


class FearClassificationTests(unittest.TestCase):
    """恐惧的归类：负面（可净化）+ 控制（重施 ONCE / 刚毅洞察范围）。"""

    def test_state_side_debuff(self):
        self.assertEqual(state_side("fear"), "debuff")

    def test_in_framework_control_list(self):
        self.assertIn("fear", CONTROL_STATE_IDS)


class FearCleanseTests(unittest.TestCase):
    """净化走等级净化机制；驱散不作用。"""

    def test_cleanse_removes_active_source_fear(self):
        skills = {
            "fear_src": {"id": "fear_src", "name": "恐吓", "type": "PASSIVE",
                         "target": "SELF",
                         "triggers": [{"event": "PRE_BATTLE_SKILL",
                                       "actions": [dict(FEAR_HIT)]}]},
            "cleanse": {"id": "cleanse", "name": "净化", "type": "PASSIVE",
                        "target": "SELF",
                        "triggers": [{"event": "ROUND_START",
                                      "conditions": {"all": [{"min_round": 2,
                                                              "max_round": 2}]},
                                      "actions": [{"type": "cleanse",
                                                   "target": "SELF"}]}]},
        }
        battle = _battle(skills, a_inherent="cleanse")
        cleansed = [e for e in _fear_events(battle)
                    if e.event_type.name == "STATE_REMOVED"
                    and (e.payload or {}).get("reason") == "CLEANSE"]
        self.assertTrue(cleansed)

    def test_rank_table_blocks_lower_level_cleanse(self):
        # COMMAND 来源恐惧（净化等级 2）：ACTIVE 净化者（等级 1）被拒、
        # COMMAND 净化者（等级 2）可移除——证明走的是等级表。
        fear_src = {"id": "fear_src", "name": "恐吓", "type": "COMMAND",
                    "target": "SELF",
                    "triggers": [{"event": "PRE_BATTLE_SKILL",
                                  "actions": [dict(FEAR_HIT)]}]}
        active_cleanse = {"id": "cleanse", "name": "净化打击", "type": "ACTIVE",
                          "activation_chance": 1.0, "cooldown_rounds": 0,
                          "target": "SELF", "cleanse": {}}
        command_cleanse = {"id": "cleanse", "name": "净化号令", "type": "COMMAND",
                           "target": "SELF",
                           "triggers": [{"event": "ROUND_START",
                                         "conditions": {"all": [{"min_round": 2,
                                                                 "max_round": 2}]},
                                         "actions": [{"type": "cleanse",
                                                      "target": "SELF"}]}]}
        # ACTIVE 净化者：R1 发动 → 净化被等级表拒绝（恐惧仍在）。
        battle = _battle({"fear_src": fear_src, "cleanse": active_cleanse},
                         a_inherent="cleanse")
        self.assertTrue([e for e in _fear_events(battle)
                         if e.event_type.name == "STATE_APPLIED"
                         and e.target_id == "A1"])
        self.assertFalse([e for e in _fear_events(battle)
                          if e.event_type.name == "STATE_REMOVED"
                          and (e.payload or {}).get("reason") == "CLEANSE"])
        # COMMAND 净化者：战前净化 → 恐惧被移除。
        battle = _battle({"fear_src": fear_src, "cleanse": command_cleanse},
                         a_inherent="cleanse")
        self.assertTrue([e for e in _fear_events(battle)
                         if e.event_type.name == "STATE_REMOVED"
                         and (e.payload or {}).get("reason") == "CLEANSE"])

    def test_dispel_does_not_touch_fear(self):
        skills = {
            "fear_src": {"id": "fear_src", "name": "恐吓", "type": "PASSIVE",
                         "target": "SELF",
                         "triggers": [{"event": "PRE_BATTLE_SKILL",
                                       "actions": [dict(FEAR_HIT)]}]},
            "dispel": {"id": "dispel", "name": "驱散", "type": "PASSIVE",
                       "target": "SELF",
                       "triggers": [{"event": "ROUND_START",
                                     "conditions": {"all": [{"min_round": 2,
                                                             "max_round": 2}]},
                                     "actions": [{"type": "dispel", "max": 5,
                                                  "target": "SELF"}]}]},
        }
        battle = _battle(skills, a_inherent="dispel")
        dispelled = [e for e in _fear_events(battle)
                     if e.event_type.name == "STATE_REMOVED"]
        self.assertFalse(dispelled)


class FearReapplicationTests(unittest.TestCase):
    """重复施加恐惧 = 施加无效（不刷新、不发新施加事件）。"""

    def test_reapplication_is_ineffective(self):
        skills = {
            "fear_src": {"id": "fear_src", "name": "恐吓", "type": "PASSIVE",
                         "target": "SELF",
                         "triggers": [{"event": "PRE_BATTLE_SKILL",
                                       "actions": [dict(FEAR_HIT)]}]},
            "fear_again": {"id": "fear_again", "name": "恐吓2",
                           "type": "COMMAND", "target": "SELF",
                           "triggers": [{"event": "ROUND_START",
                                         "actions": [dict(FEAR_HIT)]}]},
        }
        battle = _battle(skills)
        applied = [e for e in _fear_events(battle)
                   if e.event_type.name == "STATE_APPLIED"
                   and e.target_id == "A1"]
        # 战前 1 次落地；R1 的重复施加 = 无效（无新 STATE_APPLIED）。
        self.assertEqual(len(applied), 1)
        self.assertEqual(applied[0].payload.get("applied_round"), 0)


class FearGangYiInsightTests(unittest.TestCase):
    """P1：刚毅 / 洞察对恐惧一并生效。"""

    _GANGYI = {"id": "gangyi", "name": "刚毅", "type": "COMMAND",
               "target": "SELF",
               "apply_states": [{"state_id": "gang_yi", "effect_chance": 1.0,
                                 "duration": 99, "removable": False}]}
    _INSIGHT = {"id": "insight", "name": "洞察", "type": "COMMAND",
                "target": "SELF",
                "apply_states": [{"state_id": "insight", "duration": 99,
                                  "removable": False}]}

    def test_gang_yi_purges_existing_fear(self):
        skills = {
            "fear_src": {"id": "fear_src", "name": "恐吓", "type": "PASSIVE",
                         "target": "SELF",
                         "triggers": [{"event": "PRE_BATTLE_SKILL",
                                       "actions": [dict(FEAR_HIT)]}]},
            "gangyi": dict(self._GANGYI),
        }
        battle = _battle(skills, a_inherent="gangyi")
        purged = [e for e in _fear_events(battle)
                  if e.event_type.name == "STATE_REMOVED"
                  and (e.payload or {}).get("reason") == "GANG_YI_PURGE"]
        self.assertTrue(purged)

    def test_gang_yi_blocks_new_fear(self):
        skills = {
            "fear_src": {"id": "fear_src", "name": "恐吓", "type": "COMMAND",
                         "target": "SELF",
                         "triggers": [{"event": "ROUND_START",
                                       "actions": [dict(FEAR_HIT)]}]},
            "gangyi": dict(self._GANGYI),
        }
        battle = _battle(skills, a_inherent="gangyi")
        rejected = [e for e in _fear_events(battle)
                    if e.event_type.name == "STATE_APPLICATION_REJECTED"
                    and (e.payload or {}).get("reason") == "GANG_YI_PROTECTION"]
        self.assertTrue(rejected)

    def test_insight_purges_existing_fear(self):
        skills = {
            "fear_src": {"id": "fear_src", "name": "恐吓", "type": "PASSIVE",
                         "target": "SELF",
                         "triggers": [{"event": "PRE_BATTLE_SKILL",
                                       "actions": [dict(FEAR_HIT)]}]},
            "insight": dict(self._INSIGHT),
        }
        battle = _battle(skills, a_inherent="insight")
        purged = [e for e in _fear_events(battle)
                  if e.event_type.name == "STATE_REMOVED"
                  and (e.payload or {}).get("reason") == "INSIGHT_PURGE"]
        self.assertTrue(purged)


if __name__ == "__main__":
    unittest.main()
