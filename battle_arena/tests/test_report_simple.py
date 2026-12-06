# -*- coding: utf-8 -*-
"""v4.89 简略战报渲染器（report_simple）专项——计划 §5.2 十条规则。"""
import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config
from battle_arena.report_simple import render_report_simple


def _g(name, speed=100, attack=200, defense=200, intelligence=200,
       troops=100000, **extra):
    base = {
        "name": name, "attack": attack, "defense": defense, "speed": speed,
        "intelligence": intelligence, "troops": troops,
    }
    base.update(extra)
    return base


_SPECIAL_STATES = {
    "flaw_mark": {"name": "破绽标记", "side": "debuff", "effects": []},
}


def _battle(skills, teams, *, rounds=2, seed=7):
    return build_battle(parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": skills,
        "special_states": _SPECIAL_STATES,
        "teams": teams,
    }), seed=seed)


class AptitudeLineTests(unittest.TestCase):
    """规则 1：兵种适性行只显示变化后值 + 全属性提升X%。"""

    def test_aptitude_simple_wording(self) -> None:
        battle = _battle({}, [
            {"generals": [
                _g("甲", position="COMMANDER", troop_type="SPEAR",
                   troop_aptitude="S"),
                _g("乙", position="DEPUTY_1", troop_type="SPEAR",
                   troop_aptitude="A"),
            ]},
            {"generals": [
                _g("敌", speed=50, position="COMMANDER", troop_type="SPEAR",
                   troop_aptitude="A"),
            ]},
        ], rounds=1)
        battle.run()
        text = render_report_simple(battle.context, battle.scheduler.records)
        self.assertIn("甲 以枪兵出战（适性 S），全属性提升20%：", text)
        # A 适性无变化：短行（不带属性明细）
        self.assertIn("乙 以枪兵出战（适性 A）\n", text)
        # 战前段不再有 → 箭头
        head = text.split("—— 第 1 回合 ——")[0]
        self.assertNotIn("→", head)


class BlockAggregateTests(unittest.TestCase):
    """规则 2/3/4/5/9/10：战法块聚合。"""

    def _skills(self):
        return {
            # 解烦卫式：flat 属性同量多目标（合并一行）
            "p_flat": {
                "id": "p_flat", "name": "平添探针", "type": "PASSIVE",
                "target": "SELF", "activation_chance": 1.0,
                "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                              "actions": [
                                  {"type": "attribute",
                                   "target": "FIXED_ALL_TEAM",
                                   "attribute": "speed", "mode": "flat",
                                   "amount": 36, "duration": 99},
                              ]}],
            },
            # 免疫（带明细）+ 状态施加（同目标组状态合并）
            "p_immune": {
                "id": "p_immune", "name": "免疫探针", "type": "PASSIVE",
                "target": "SELF", "activation_chance": 1.0,
                "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                              "actions": [
                                  {"type": "state", "state_id": "immunity",
                                   "immune_state": "ambush",
                                   "target": "FIXED_ALL_TEAM",
                                   "duration": 99},
                                  {"type": "state", "state_id": "insight",
                                   "target": "FIXED_ALL_TEAM",
                                   "duration": 99},
                              ]}],
            },
            # 勠力同心式：主动战法块内治疗 + flat 属性（同目标「且」连接）
            "p_together": {
                "id": "p_together", "name": "勠力探针", "type": "ACTIVE",
                "activation_chance": 1.0, "cooldown_rounds": 0,
                "target": "FIXED_ALL_TEAM",
                "actions": [
                    {"type": "recovery", "target": "FIXED_ALL_TEAM",
                     "value": 100},
                    {"type": "attribute", "target": "FIXED_ALL_TEAM",
                     "attribute": "defense", "mode": "flat", "amount": 10,
                     "duration": 2},
                ],
            },
            # 自损探针（让治疗有伤兵池）
            "p_wound": {
                "id": "p_wound", "name": "自损探针", "type": "PASSIVE",
                "target": "SELF", "activation_chance": 1.0,
                "triggers": [{"event": "ROUND_START", "chance": 1.0,
                              "conditions": {"min_round": 1, "max_round": 1},
                              "actions": [{
                                  "type": "damage", "target": "SELF",
                                  "coefficient": 0.05,
                                  "damage_type": "ATTRIBUTELESS",
                              }]}],
            },
        }

    def test_flat_targets_merged(self) -> None:
        battle = _battle(self._skills(), [
            {"generals": [
                _g("甲", speed=300, position="COMMANDER",
                   inherent_skill="p_flat", carried_skills=["p_wound"]),
                _g("乙", position="DEPUTY_1", speed=200),
            ]},
            {"generals": [
                _g("丙", speed=50, position="COMMANDER",
                   inherent_skill="p_immune"),
            ]},
        ], rounds=1)
        battle.run()
        text = render_report_simple(battle.context, battle.scheduler.records)
        self.assertIn("甲、乙 的速度提升36点", text)
        self.assertIn("丙 获得状态【免疫（遇袭）】、【洞察】", text)

    def test_heal_and_flat_joined_by_qie(self) -> None:
        battle = _battle(self._skills(), [
            {"generals": [
                _g("甲", speed=300, position="COMMANDER",
                   inherent_skill="p_together",
                   carried_skills=["p_wound"]),
                _g("乙", position="DEPUTY_1", speed=200,
                   carried_skills=["p_wound"]),
            ]},
            {"generals": [
                _g("丙", speed=50, position="COMMANDER"),
            ]},
        ], rounds=3, seed=3)
        battle.run()
        text = render_report_simple(battle.context, battle.scheduler.records)
        self.assertIn("甲 发动【勠力探针】", text)
        self.assertRegex(
            text,
            r"甲 为 甲 回复 \d+ 兵力且 甲 的统率提升10点",
        )
        self.assertRegex(
            text,
            r"甲 为 乙 回复 \d+ 兵力且 乙 的统率提升10点",
        )


class PercentAndRemovalTests(unittest.TestCase):
    """规则 7：percent 描述 + 状态移除与紧随属性修饰合并。"""

    def test_removal_merged_with_percent(self) -> None:
        flaw_apply = [
            {"type": "state", "state_id": "flaw_mark",
             "target": "FIXED_ALL_TEAM", "duration": 1,
             "removable": True},
            {"type": "attribute", "target": "FIXED_ALL_TEAM",
             "attribute": "combat", "mode": "percent",
             "amount": -0.046, "duration": 1,
             "stack_group": "flaw"},
        ]
        # 傲睨王侯真实形状：到期移除（REMOVED 归原施加战法）+ 同触发器
        # 重施加 —— REMOVED 与 APPLIED 同来源且事件连续，合并成立。
        skills = {
            "p_flaw": {
                "id": "p_flaw", "name": "破绽探针", "type": "PASSIVE",
                "target": "SELF", "activation_chance": 1.0,
                "triggers": [
                    {"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                     "actions": flaw_apply},
                    {"event": "ROUND_START", "chance": 1.0,
                     "conditions": {"min_round": 2, "max_round": 2},
                     "actions": [
                         {"type": "remove_state", "state_id": "flaw_mark",
                          "target": "FIXED_ALL_TEAM"},
                         *flaw_apply,
                     ]},
                ],
            },
        }
        battle = _battle(skills, [
            {"generals": [
                _g("甲", speed=300, position="COMMANDER"),
            ]},
            {"generals": [
                _g("乙", speed=50, position="COMMANDER",
                   inherent_skill="p_flaw"),
            ]},
        ], rounds=2)
        battle.run()
        text = render_report_simple(battle.context, battle.scheduler.records)
        # 战前块：乙 的全属性下降 percent 行（变化后值）
        self.assertIn("乙 全属性下降4.6%：", text)
        # R2：乙 的标记被移除 + 紧随同来源 percent 合并
        self.assertRegex(
            text,
            r"乙 的状态【破绽标记】被移除，乙 的全属性下降4\.6%："
            r"武力[\d.]+、统率[\d.]+、智力[\d.]+、速度[\d.]+",
        )


class TransferTests(unittest.TestCase):
    """规则 8：属性状态转移三连。"""

    def test_transfer_three_lines(self) -> None:
        skills = {
            "p_flaw": {
                "id": "p_flaw", "name": "破绽探针", "type": "PASSIVE",
                "target": "SELF", "activation_chance": 1.0,
                "triggers": [{
                    "event": "PRE_BATTLE_SKILL", "chance": 1.0,
                    "actions": [
                        {"type": "attribute", "target": "SELF",
                         "attribute": "combat", "mode": "percent",
                         "amount": -0.046, "duration": 99,
                         "stack_group": "flaw"},
                    ],
                }],
            },
            # 雁行阵式：把敌方主将的属性修饰状态转给自己
            "p_move": {
                "id": "p_move", "name": "转移探针", "type": "PASSIVE",
                "target": "SELF", "activation_chance": 1.0,
                "triggers": [{
                    "event": "ROUND_START", "chance": 1.0,
                    "conditions": {"min_round": 2, "max_round": 2},
                    "actions": [{
                        "type": "transfer",
                        "source": "SINGLE_ENEMY_COMMANDER",
                        "target": "SELF",
                        "state_ids": ["runtime_attribute_bonus"],
                        "duration": 99,
                    }],
                }],
            },
        }
        battle = _battle(skills, [
            {"generals": [
                _g("甲", speed=300, position="COMMANDER",
                   inherent_skill="p_move"),
            ]},
            {"generals": [
                _g("乙", speed=50, position="COMMANDER",
                   inherent_skill="p_flaw"),
            ]},
        ], rounds=2)
        battle.run()
        text = render_report_simple(battle.context, battle.scheduler.records)
        self.assertIn("甲 发动了【转移探针】", text)
        self.assertIn("乙 的全属性下降被转移至 甲", text)
        # 转出方恢复（率一致 -> percent 行）
        self.assertRegex(text, r"乙 全属性上升[\d.]+%：武力[\d.]+、统率[\d.]+、智力[\d.]+、速度[\d.]+")
        # 接收方是绝对量搬家（速度基数不同 -> 逐属性点数）
        self.assertRegex(
            text,
            r"甲 的武力降低[\d.]+点、统率降低[\d.]+点、智力降低[\d.]+点、速度降低[\d.]+点",
        )


class NormalAttackTests(unittest.TestCase):
    """规则 6：普通攻击两行并一行。"""

    def test_normal_attack_merged(self) -> None:
        battle = _battle({}, [
            {"generals": [_g("甲", speed=300, position="COMMANDER")]},
            {"generals": [_g("乙", speed=50, position="COMMANDER")]},
        ], rounds=1)
        battle.run()
        text = render_report_simple(battle.context, battle.scheduler.records)
        self.assertRegex(
            text,
            r"甲 对 乙 发动普通攻击，造成 \d+ 点兵力伤害（剩余 \d+）",
        )
        self.assertNotIn("的普通攻攻击对", text)
        self.assertNotIn("的普通攻击对", text)


class AnchorAndFallbackTests(unittest.TestCase):
    """回合锚点行保留 + 隐藏行 + 战斗结束行。"""

    def test_round_anchors_kept(self) -> None:
        battle = _battle({}, [
            {"generals": [_g("甲", speed=300, position="COMMANDER")]},
            {"generals": [_g("乙", speed=50, position="COMMANDER")]},
        ], rounds=2)
        battle.run()
        text = render_report_simple(battle.context, battle.scheduler.records)
        self.assertIn("—— 第 1 回合 ——", text)
        self.assertIn("第 1 回合结束（剩余兵力：", text)
        self.assertNotIn("[阶段]", text)
        self.assertNotIn("开始行动", text)
        self.assertNotIn("行动顺序", text)
        self.assertIn("战斗结束：", text)


if __name__ == "__main__":
    unittest.main()
