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
        # v4.90：状态行带来源前缀后，免疫/洞察行不再并入状态组聚合；
        # v4.91：同目标两状态合并成一行（免疫明细保留）。
        self.assertIn("由于丙的【免疫探针】的作用，丙 获得状态【免疫（遇袭）】、【洞察】", text)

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
        # 行动开始行保留（v4.89 §10.2 由前端渲染成小节标题）
        self.assertIn("开始行动", text)
        self.assertNotIn("行动顺序", text)
        self.assertIn("战斗结束：", text)


def _active_skill(skill_id, name, rate=1.0, cooldown=0):
    return {
        "id": skill_id, "name": name, "type": "ACTIVE",
        "activation_chance": rate, "cooldown_rounds": cooldown,
        "target": "SELF",
        "actions": [{"type": "damage", "damage_type": "WEAPON",
                     "coefficient": 0.5}],
    }


class HideActivationFailedTests(unittest.TestCase):
    """v4.90：简版隐藏「未发动」行（详版保留）；其余 cast 行保留。"""

    def _skills(self):
        return {
            # 发动率 0%：必未发动（简版不显示）
            "a_never": _active_skill("a_never", "必败探针", rate=0.0),
            # 发动率 100%：必发动（简版显示块头）
            "a_always": _active_skill("a_always", "必成探针", rate=1.0),
        }

    def test_failed_cast_hidden_simple_kept_full(self) -> None:
        skills = self._skills()
        config = parse_config({
            "max_rounds": 1, "seed": 7, "skill_library": skills,
            "teams": [
                {"generals": [
                    _g("甲", speed=300, position="COMMANDER",
                       inherent_skill="a_always",
                       carried_skills=["a_never"]),
                ]},
                {"generals": [
                    _g("乙", speed=50, position="COMMANDER"),
                ]},
            ],
        })
        battle = build_battle(config, seed=7)
        battle.run()
        from battle_arena.report import render_report
        simple = render_report_simple(
            battle.context, battle.scheduler.records
        )
        full = render_report(battle.context, battle.scheduler.records)
        self.assertNotIn("未发动", simple)
        self.assertIn("未发动", full)
        # 发动成功行（主动施放块头「X 发动【Y】」）简版保留
        self.assertIn("发动【必成探针】", simple)

    def test_prepare_and_denied_kept(self) -> None:
        skills = {
            # 准备战法（下回合结算）：「准备发动」行简版保留
            "a_prep": {
                "id": "a_prep", "name": "蓄力探针", "type": "ACTIVE",
                "activation_chance": 1.0, "cooldown_rounds": 0,
                "target": "SELF", "preparation": "REQUIRED",
                "prepare_effects": [
                    {"type": "state", "state_id": "sure_hit",
                     "expires_round": 2, "target": "SELF",
                     "removable": True},
                ],
                "effects": [{"type": "damage", "damage_type": "WEAPON",
                             "coefficient": 0.5}],
            },
        }
        config = parse_config({
            "max_rounds": 2, "seed": 7, "skill_library": skills,
            "teams": [
                {"generals": [
                    _g("甲", speed=300, position="COMMANDER",
                       inherent_skill="a_prep"),
                ]},
                {"generals": [
                    _g("乙", speed=50, position="COMMANDER"),
                ]},
            ],
        })
        battle = build_battle(config, seed=7)
        battle.run()
        text = render_report_simple(battle.context, battle.scheduler.records)
        self.assertIn("准备", text)


class StateSourcePrefixTests(unittest.TestCase):
    """v4.90：块内状态施加带来源前缀行（简版与详版句式一致）。"""

    def _skills(self):
        return {
            "p_state": {
                "id": "p_state", "name": "缴械探针", "type": "PASSIVE",
                "target": "SELF", "activation_chance": 1.0,
                "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                              "actions": [
                                  {"type": "state", "state_id": "disarm",
                                   "target": "FIXED_ALL_ENEMIES",
                                   "duration": 2, "removable": True},
                              ]}],
            },
        }

    def test_prefixed_state_line_in_block(self) -> None:
        battle = _battle(self._skills(), [
            {"generals": [
                _g("甲", speed=300, position="COMMANDER",
                   inherent_skill="p_state"),
            ]},
            {"generals": [
                _g("乙", speed=50, position="COMMANDER"),
            ]},
        ], rounds=1)
        battle.run()
        text = render_report_simple(battle.context, battle.scheduler.records)
        self.assertIn("由于甲的【缴械探针】的作用，乙 获得状态【缴械】", text)

    def test_full_report_prefix_wording(self) -> None:
        battle = _battle(self._skills(), [
            {"generals": [
                _g("甲", speed=300, position="COMMANDER",
                   inherent_skill="p_state"),
            ]},
            {"generals": [
                _g("乙", speed=50, position="COMMANDER"),
            ]},
        ], rounds=1)
        battle.run()
        from battle_arena.report import render_report
        text = render_report(battle.context, battle.scheduler.records)
        self.assertIn("由于甲的【缴械探针】的作用，乙 获得状态【缴械】", text)


class TransferHealAttributionTests(unittest.TestCase):
    """v4.90：块内治疗转移行不聚合——保留「由于【Y】的作用」归因。"""

    def _skills(self):
        return {
            # 治疗方：100% 发动，治疗敌军单体（丙，丙身上有丁给的治疗转移）
            "a_heal": {
                "id": "a_heal", "name": "救急探针", "type": "ACTIVE",
                "activation_chance": 1.0, "cooldown_rounds": 0,
                "target": "SELF",
                "actions": [
                    {"type": "recovery", "target": "ALL_SINGLE_ENEMY",
                     "value": 200},
                ],
            },
            # 丁给丙（主将）挂治疗转移：rate=1.0 全额转给施加者丁
            # （transfer_target 只支持 SELF=施加者，冻结为丁）
            "p_transfer": {
                "id": "p_transfer", "name": "移疗探针", "type": "PASSIVE",
                "target": "SELF", "activation_chance": 1.0,
                "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                              "actions": [
                                  {"type": "state", "state_id": "heal_transfer",
                                   "rate": 1.0,
                                   "transfer_target": "SELF",
                                   "target": "FIXED_ALL_TEAM",
                                   "duration": 99, "removable": True},
                              ]}],
            },
            # 甲、丁先自损（让治疗/转移有伤兵池）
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

    def test_transfer_heal_line_kept_in_simple(self) -> None:
        battle = _battle(self._skills(), [
            {"generals": [
                _g("甲", speed=300, position="COMMANDER",
                   inherent_skill="a_heal", carried_skills=["p_wound"]),
                _g("乙", position="DEPUTY_1"),
            ]},
            {"generals": [
                _g("丙", speed=50, position="COMMANDER",
                   carried_skills=["p_wound"]),
                _g("丁", position="DEPUTY_1",
                   inherent_skill="p_transfer", carried_skills=["p_wound"]),
            ]},
        ], rounds=1)
        battle.run()
        text = render_report_simple(battle.context, battle.scheduler.records)
        self.assertIn("由于【移疗探针】的作用，甲为丁恢复", text)
        # 丙的治疗被全额转移——不能出现把转移治疗读成原战法治疗丙的
        # 裸聚合行（丁保留的零头是直接治疗，聚合行合法）。
        self.assertNotIn("甲 为 丙 回复", text)


class LineMergePassTests(unittest.TestCase):
    """v4.91：最终行列表相邻合并 pass（前缀状态 / 到期 / 块外属性修饰）。"""

    def _merge(self, lines):
        from battle_arena.report_simple import (
            merge_prefixed_state_runs,
            merge_expire_runs,
            merge_attribute_modifier_runs,
        )
        lines = merge_prefixed_state_runs(lines)
        lines = merge_expire_runs(lines)
        lines = merge_attribute_modifier_runs(lines)
        return lines

    def test_prefixed_states_merged(self) -> None:
        # 用户示例口径：单目标多状态并一行、状态集合相同的目标并一行
        lines = [
            "于吉 发动了【锋矢阵】",
            "由于于吉的【锋矢阵】的作用，张角 获得状态【造成伤害增加】",
            "由于于吉的【锋矢阵】的作用，张角 获得状态【受到伤害增加】",
            "由于于吉的【锋矢阵】的作用，于吉 获得状态【造成伤害降低】",
            "由于于吉的【锋矢阵】的作用，于吉 获得状态【受到伤害降低】",
            "由于于吉的【锋矢阵】的作用，左慈 获得状态【造成伤害降低】",
            "由于于吉的【锋矢阵】的作用，左慈 获得状态【受到伤害降低】",
        ]
        out = self._merge(lines)
        self.assertEqual(out[1],
            "由于于吉的【锋矢阵】的作用，张角 获得状态【造成伤害增加】、【受到伤害增加】")
        self.assertEqual(out[2],
            "由于于吉的【锋矢阵】的作用，于吉、左慈 获得状态【造成伤害降低】、【受到伤害降低】")

    def test_prefixed_states_break_on_other_line(self) -> None:
        # 中间插入其它行即断开；层数尾缀参与键（在【】外）
        lines = [
            "由于甲的【探针】的作用，乙 获得状态【缴械】（2 层）",
            "甲 对 乙 发动普通攻击，造成 100 点兵力伤害（剩余 900）",
            "由于甲的【探针】的作用，乙 获得状态【缴械】",
        ]
        self.assertEqual(self._merge(lines), lines)

    def test_prefixed_states_layers_and_detail_keys(self) -> None:
        # 层数相同可合并；免疫明细参与键（带明细与裸名不合）
        lines = [
            "由于甲的【探针】的作用，乙 获得状态【缴械】（2 层）",
            "由于甲的【探针】的作用，丙 获得状态【缴械】（2 层）",
            "由于甲的【探针】的作用，丁 获得状态【免疫】",
            "由于甲的【探针】的作用，戊 获得状态【免疫（遇袭）】",
        ]
        out = self._merge(lines)
        self.assertEqual(out[0],
            "由于甲的【探针】的作用，乙、丙 获得状态【缴械】（2 层）")
        self.assertEqual(out[1], "由于甲的【探针】的作用，丁 获得状态【免疫】")
        self.assertEqual(out[2],
            "由于甲的【探针】的作用，戊 获得状态【免疫（遇袭）】")

    def test_expire_lines_merged(self) -> None:
        lines = [
            "刘宏 的状态【受到治疗提升】到期",
            "刘宏 的状态【治疗转移】到期",
            "刘宏 的状态【伪报】到期",
        ]
        out = self._merge(lines)
        self.assertEqual(out,
            ["刘宏 的状态【受到治疗提升】、【治疗转移】、【伪报】到期"])

    def test_removed_lines_not_merged(self) -> None:
        # 被净化/被移除各有语义，不参与到期合并
        lines = [
            "SP皇甫嵩 的状态【水攻（预备）】被净化",
            "SP皇甫嵩 的状态【造成伤害降低】被净化",
        ]
        self.assertEqual(self._merge(lines), lines)

    def test_attribute_modifiers_merged_full_attr(self) -> None:
        lines = [
            "SP皇甫嵩 获得状态【属性修饰】：武力 提高当前值（116.4）的4.3%（116.4 → 121.4）（来源 SP皇甫嵩，扶危定倾）",
            "SP皇甫嵩 获得状态【属性修饰】：智力 提高当前值（175.4）的4.3%（175.4 → 183.0）（来源 SP皇甫嵩，扶危定倾）",
            "SP皇甫嵩 获得状态【属性修饰】：统率 提高当前值（327.1）的4.4%（327.1 → 341.4）（来源 SP皇甫嵩，扶危定倾）",
            "SP皇甫嵩 获得状态【属性修饰】：速度 提高当前值（70.9）的4.4%（70.9 → 74.0）（来源 SP皇甫嵩，扶危定倾）",
        ]
        out = self._merge(lines)
        self.assertEqual(len(out), 1)
        self.assertIn("全属性提升4.3%", out[0])
        self.assertIn("（来源 SP皇甫嵩，扶危定倾）", out[0])
        # 变化后值逐属性列举
        self.assertIn("武力121.4", out[0])

    def test_attribute_modifiers_rate_mismatch_kept(self) -> None:
        # 率不一致（>0.2pp）保持原样；不同目标/来源断开
        lines = [
            "丙 获得状态【属性修饰】：武力 提高当前值（100）的5%（100 → 105）（来源 丙，探针）",
            "丙 获得状态【属性修饰】：智力 提高当前值（200）的30%（200 → 260）（来源 丙，探针）",
        ]
        self.assertEqual(self._merge(lines), lines)

    def test_battle_level_merged_output(self) -> None:
        # 战斗级：真实对局里不再出现连续同前缀状态行/连续同目标到期行
        skills = {
            "p_multi": {
                "id": "p_multi", "name": "多状态探针", "type": "PASSIVE",
                "target": "SELF", "activation_chance": 1.0,
                "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                              "actions": [
                                  {"type": "state", "state_id": "evasion",
                                   "target": "FIXED_ALL_TEAM",
                                   "duration": 99, "removable": True},
                                  {"type": "state", "state_id": "insight",
                                   "target": "FIXED_ALL_TEAM",
                                   "duration": 99, "removable": True},
                              ]}],
            },
        }
        battle = _battle(skills, [
            {"generals": [
                _g("甲", speed=300, position="COMMANDER",
                   inherent_skill="p_multi"),
                _g("乙", position="DEPUTY_1"),
            ]},
            {"generals": [_g("丙", speed=50, position="COMMANDER")]},
        ], rounds=1)
        battle.run()
        text = render_report_simple(battle.context, battle.scheduler.records)
        self.assertIn("甲、乙 获得状态【规避】、【洞察】", text)


if __name__ == "__main__":
    unittest.main()
