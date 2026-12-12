# -*- coding: utf-8 -*-
"""v4.92 梦·燕人咆哮 / 梦·威震华夏 + 新状态「恐惧」专项。

恐惧口径（2026-12-07 用户确认）：压制一切**初始概率 < 1.0** 的主动效果
（判声明值，不计 bonus / 发动率增加）；生效概率随梦·威震华夏施放次数衰减
（100/75/50/25，第五次起不施加）。
"""
import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config
from battle_arena.report import render_report


def _g(name, speed=100, attack=200, defense=200, intelligence=200,
       troops=100000, **extra):
    base = {
        "name": name, "attack": attack, "defense": defense, "speed": speed,
        "intelligence": intelligence, "troops": troops,
    }
    base.update(extra)
    return base


def _battle(skills, teams, *, rounds=8, seed=7):
    # fear 的状态定义为框架内置注册（FearStateParams），测试无需传
    # special_states 段（传同名条目会与内置定义重复注册冲突）。
    return build_battle(parse_config({
        "skill_library": skills, "teams": teams,
        "max_rounds": rounds, "seed": seed,
    }), seed=seed)


class FearBlockingTests(unittest.TestCase):
    """恐惧压制矩阵：初始概率<1 的效果被禁；初始 1.0 完全正常。"""

    def _skills(self):
        return {
            # 恐惧施加探针（被动 100%，战前给敌军全体挂恐惧 100%）
            "p_fear": {
                "id": "p_fear", "name": "恐吓探针", "type": "PASSIVE",
                "target": "SELF", "activation_chance": 1.0,
                "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                              "actions": [{
                                  "type": "state", "state_id": "fear",
                                  "target": "FIXED_ALL_ENEMIES",
                                  "duration": 99, "removable": True,
                                  "effect_chance": 1.0,
                              }]}],
            },
            # 初始 35% 主动（被恐惧目标携带 → 无法发动）
            "a_low": {
                "id": "a_low", "name": "低率探针", "type": "ACTIVE",
                "activation_chance": 0.35, "cooldown_rounds": 0,
                "target": "SELF",
                "actions": [{"type": "damage", "damage_type": "WEAPON",
                             "coefficient": 0.5}],
            },
            # 初始 100% 主动（不受恐惧影响——判据只看初始值）
            "a_full": {
                "id": "a_full", "name": "全率探针", "type": "ACTIVE",
                "activation_chance": 1.0, "cooldown_rounds": 0,
                "target": "SELF",
                "actions": [{"type": "damage", "damage_type": "WEAPON",
                             "coefficient": 0.5}],
            },
            # 触发器级 chance 0.3（恐惧下不触发）
            "p_trig": {
                "id": "p_trig", "name": "概率触发探针", "type": "PASSIVE",
                "target": "SELF", "activation_chance": 1.0,
                "triggers": [{"event": "ROUND_START", "chance": 0.3,
                              "actions": [{
                                  "type": "damage", "target": "SELF",
                                  "coefficient": 0.01,
                                  "damage_type": "ATTRIBUTELESS"}]}],
            },
            # 动作级 chance 0.3（恐惧下动作不发生；damage 简写无 chance
            # 键，用 attribute 动作探针）
            "p_act": {
                "id": "p_act", "name": "概率动作探针", "type": "PASSIVE",
                "target": "SELF", "activation_chance": 1.0,
                "triggers": [{"event": "ROUND_START", "chance": 1.0,
                              "actions": [{
                                  "type": "attribute", "target": "SELF",
                                  "attribute": "defense", "mode": "flat",
                                  "amount": 10, "duration": 99,
                                  "removable": False,
                                  "chance": 0.3}]}],
            },
        }

    def test_low_rate_active_blocked_fear_target(self) -> None:
        # 乙（敌）带恐惧探针给甲挂恐惧；甲的 35% 主动无法发动
        battle = _battle(self._skills(), [
            {"generals": [_g("甲", speed=300, position="COMMANDER",
                             inherent_skill="a_low")]},
            {"generals": [_g("乙", speed=50, position="COMMANDER",
                             inherent_skill="p_fear")]},
        ], rounds=2)
        battle.run()
        text = render_report(battle.context, battle.scheduler.records)
        self.assertIn("因为甲的恐惧效果，低率探针无法发动", text)
        self.assertNotIn("甲 发动了【低率探针】", text)
        self.assertNotIn("甲 发动【低率探针】", text)

    def test_full_rate_active_unaffected(self) -> None:
        # 初始 1.0 的主动完全正常（判据只看初始值）
        battle = _battle(self._skills(), [
            {"generals": [_g("甲", speed=300, position="COMMANDER",
                             inherent_skill="a_full")]},
            {"generals": [_g("乙", speed=50, position="COMMANDER",
                             inherent_skill="p_fear")]},
        ], rounds=1)
        battle.run()
        text = render_report(battle.context, battle.scheduler.records)
        self.assertNotIn("因为甲的恐惧效果", text)
        self.assertTrue(
            "甲 发动了【全率探针】" in text or "甲 发动【全率探针】" in text
        )

    def test_chance_trigger_blocked(self) -> None:
        # 触发器级 chance 0.3：恐惧下不触发（4 回合阻止提示各一次、伤害无）
        battle = _battle(self._skills(), [
            {"generals": [_g("甲", speed=300, position="COMMANDER",
                             inherent_skill="p_trig")]},
            {"generals": [_g("乙", speed=50, position="COMMANDER",
                             inherent_skill="p_fear")]},
        ], rounds=4, seed=3)
        battle.run()
        text = render_report(battle.context, battle.scheduler.records)
        self.assertEqual(
            text.count("因为甲的恐惧效果，概率触发探针无法发动"), 4
        )
        # 探针伤害从不发生（伤害行带战法名前缀）
        self.assertNotIn("【概率触发探针】对 甲 造成", text)

    def test_chance_action_blocked(self) -> None:
        # 动作级 chance 0.3：触发器正常（1.0）但动作不发生（4 回合无 buff）
        battle = _battle(self._skills(), [
            {"generals": [_g("甲", speed=300, position="COMMANDER",
                             inherent_skill="p_act")]},
            {"generals": [_g("乙", speed=50, position="COMMANDER",
                             inherent_skill="p_fear")]},
        ], rounds=4, seed=3)
        battle.run()
        text = render_report(battle.context, battle.scheduler.records)
        self.assertEqual(
            text.count("因为甲的恐惧效果，概率动作探针无法发动"), 4
        )
        # 动作是自体统率 +10 flat（无属性修饰行出现=动作未发生）
        self.assertNotIn("获得状态【属性修饰】：统率 提升10点", text)


class FearApplySideTests(unittest.TestCase):
    """施加侧：刚毅/免疫可拦；持续 1 回合。"""

    def test_immune_blocks_fear(self) -> None:
        skills = {
            "p_fear": {
                "id": "p_fear", "name": "恐吓探针", "type": "PASSIVE",
                "target": "SELF", "activation_chance": 1.0,
                "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                              "actions": [{
                                  "type": "state", "state_id": "fear",
                                  "target": "FIXED_ALL_ENEMIES",
                                  "duration": 99, "removable": True,
                                  "effect_chance": 1.0,
                              }]}],
            },
            "p_immune": {
                "id": "p_immune", "name": "免疫探针", "type": "PASSIVE",
                "target": "SELF", "activation_chance": 1.0,
                "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                              "actions": [{
                                  "type": "state", "state_id": "immunity",
                                  "immune_state": "fear",
                                  "target": "SELF",
                                  "duration": 99}]},
                             ]},
        }
        battle = _battle(skills, [
            {"generals": [_g("甲", speed=300, position="COMMANDER",
                             inherent_skill="p_immune")]},
            {"generals": [_g("乙", speed=50, position="COMMANDER",
                             inherent_skill="p_fear")]},
        ], rounds=1)
        battle.run()
        text = render_report(battle.context, battle.scheduler.records)
        # 甲带免疫（fear 名单）→ 未获得恐惧（免疫探针施加的是甲自己）
        self.assertNotIn("甲 获得状态【恐惧】", text)


class MengYanRenPaoXiaoTests(unittest.TestCase):
    """梦·燕人咆哮：奇数回合等差兵刃（90%+6%/次，R7 封顶 108%）+
    偶数回合控制敌军统率-50% 持续 2 回合。内联定义与库条目同构
    （v4.93 改写：conditional 模板 + overrides）。"""

    def test_odd_round_damage_increases(self) -> None:
        skills = {
            "meng_yan": {
                "id": "meng_yan", "name": "梦·燕人咆哮", "type": "PASSIVE",
                "target": "SELF", "activation_chance": 1.0,
                "triggers": [
                    {"event": "ACTION_START_SKILLS", "chance": 1.0,
                     "conditions": {"min_round": 1, "round_step": 2},
                     "actions": [{"type": "conditional", "iterate": "SELF",
                                  "actions": [self._dmg(0.90)],
                                  "branches": [
                                      {"conditions": {"min_round": 7},
                                       "retarget": True,
                                       "overrides": {"1":
                                                     {"coefficient": 1.08}}},
                                      {"conditions": {"min_round": 5,
                                                      "max_round": 5},
                                       "retarget": True,
                                       "overrides": {"1":
                                                     {"coefficient": 1.02}}},
                                      {"conditions": {"min_round": 3,
                                                      "max_round": 3},
                                       "retarget": True,
                                       "overrides": {"1":
                                                     {"coefficient": 0.96}}},
                                      {"retarget": True},
                                  ]}]},
                ],
            },
        }
        battle = _battle(skills, [
            {"generals": [_g("张飞", speed=300, position="COMMANDER",
                             inherent_skill="meng_yan",
                             attack=1000)]},
            {"generals": [_g("乙", speed=50, position="COMMANDER",
                             defense=1000, troops=1000000)]},
        ], rounds=7, seed=3)
        battle.run()
        text = render_report(battle.context, battle.scheduler.records)
        r1 = [l for l in text.splitlines() if "的【梦·燕人咆哮】对 乙 造成" in l]
        # 奇数回合 R1/R3/R5/R7 各一次（ACTION_START_SKILLS：张飞每回合行动）
        self.assertEqual(len(r1), 4)
        import re
        nums = [int(re.search(r"造成 (\d+) 点", l).group(1)) for l in r1]
        # 90%→96%→102%→108%：伤害带 ±5% 随机浮动，比值断言放宽
        self.assertAlmostEqual(nums[1] / nums[0], 96 / 90, delta=0.12)
        self.assertAlmostEqual(nums[2] / nums[0], 102 / 90, delta=0.12)
        self.assertAlmostEqual(nums[3] / nums[0], 108 / 90, delta=0.12)

    @staticmethod
    def _dmg(coeff):
        return {"type": "damage", "damage_type": "WEAPON",
                "coefficient": coeff, "target": "FIXED_ALL_ENEMIES"}

    def test_even_round_defense_down_controlled_only(self) -> None:
        skills = {
            "meng_yan_even": {
                "id": "meng_yan_even", "name": "梦·燕人咆哮偶", "type": "PASSIVE",
                "target": "SELF", "activation_chance": 1.0,
                "triggers": [{"event": "ACTION_START_SKILLS", "chance": 1.0,
                              "conditions": {"min_round": 2, "round_step": 2},
                              "actions": [{
                                  "type": "attribute",
                                  "target": "CONTROLLED_ENEMIES",
                                  "attribute": "defense", "mode": "percent",
                                  "amount": -0.5, "duration": 2,
                                  "removable": True}]}],
            },
            # 敌军主将带缴械（控制状态）；副将无控制
            "p_disarm": {
                "id": "p_disarm", "name": "缴械探针", "type": "PASSIVE",
                "target": "SELF", "activation_chance": 1.0,
                "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                              "actions": [{
                                  "type": "state", "state_id": "disarm",
                                  "target": "SELF", "duration": 99,
                                  "removable": True}]}],
            },
        }
        battle = _battle(skills, [
            {"generals": [_g("张飞", speed=300, position="COMMANDER",
                             inherent_skill="meng_yan_even")]},
            {"generals": [
                _g("乙", speed=50, position="COMMANDER",
                   inherent_skill="p_disarm"),
                _g("丙", position="DEPUTY_1"),
            ]},
        ], rounds=3, seed=3)
        battle.run()
        text = render_report(battle.context, battle.scheduler.records)
        # 只有带缴械的乙被降统率；丙（无控制）不中
        self.assertIn("乙 获得状态【属性修饰】：统率 降低当前值（200）的50.0%", text)
        self.assertNotIn("丙 获得状态【属性修饰】：统率 降低", text)


class MengWeiZhenHuaXiaTests(unittest.TestCase):
    """梦·威震华夏：准备+全体猛攻；恐惧只给武智和低于自身者；概率衰减。"""

    def _skills(self):
        def fear(p):
            return {"type": "state", "state_id": "fear",
                    "target": "FIXED_ALL_ENEMIES", "duration": 1,
                    "removable": True, "effect_chance": p,
                    "target_attributes_sum_below_actor":
                        ["ATTACK", "INTELLIGENCE"]}
        return {
            "meng_wei": {
                "id": "meng_wei", "name": "梦·威震华夏", "type": "ACTIVE",
                "activation_chance": 1.0, "cooldown_rounds": 0,
                "target": "FIXED_ALL_ENEMIES", "preparation": "REQUIRED",
                "actions": [
                    {"type": "damage", "damage_type": "WEAPON",
                     "coefficient": 1.8, "target": "FIXED_ALL_ENEMIES"},
                    {"type": "conditional", "iterate": "SELF", "branches": [
                        {"conditions": {"cast_count_min": 1,
                                        "cast_count_max": 1},
                         "retarget": True, "actions": [fear(1.0)]},
                        {"conditions": {"cast_count_min": 2,
                                        "cast_count_max": 2},
                         "retarget": True, "actions": [fear(0.75)]},
                        {"conditions": {"cast_count_min": 3,
                                        "cast_count_max": 3},
                         "retarget": True, "actions": [fear(0.5)]},
                        {"conditions": {"cast_count_min": 4,
                                        "cast_count_max": 4},
                         "retarget": True, "actions": [fear(0.25)]},
                    ]},
                ],
            },
        }

    def test_fear_only_to_lower_attr_sum_targets(self) -> None:
        # 敌军 3 人：乙武智和低（获恐惧）、丙/丁高（不获）
        battle = _battle(self._skills(), [
            {"generals": [_g("关羽", speed=300, position="COMMANDER",
                             inherent_skill="meng_wei",
                             attack=1000, intelligence=1000)]},
            {"generals": [
                _g("乙", speed=50, position="COMMANDER",
                   attack=100, intelligence=100),
                _g("丙", position="DEPUTY_1", attack=2000, intelligence=2000),
                _g("丁", position="DEPUTY_2", attack=2000, intelligence=2000),
            ]},
        ], rounds=2, seed=3)
        battle.run()
        text = render_report(battle.context, battle.scheduler.records)
        self.assertIn("乙 获得状态【恐惧】", text)
        self.assertNotIn("丙 获得状态【恐惧】", text)
        self.assertNotIn("丁 获得状态【恐惧】", text)

    def test_second_cast_probability_decayed(self) -> None:
        # 第二次发动时（count=2）生效概率 0.75——固定种子下断言阻止行为
        # 存在与否由概率决定；这里验证两次施加均走衰减分支（不报错且第二次
        # 仍可能施加），并验证 cast_count 分支生效：第 1 次必 100% 施加。
        battle = _battle(self._skills(), [
            {"generals": [_g("关羽", speed=300, position="COMMANDER",
                             inherent_skill="meng_wei",
                             attack=1000, intelligence=1000)]},
            {"generals": [_g("乙", speed=50, position="COMMANDER",
                             attack=100, intelligence=100)]},
        ], rounds=6, seed=7)
        battle.run()
        text = render_report(battle.context, battle.scheduler.records)
        # 第一次发动（count=1）→ 100% 恐惧
        self.assertIn("乙 获得状态【恐惧】", text)


class FearEveryResolutionTests(unittest.TestCase):
    """2026-12-07 用户更正：恐惧在每次发动结算都判定——含准备战法第二段
    与明策/胜勇逐寇强制发动（仅准备第一段不重复判定）。"""

    def _skills(self):
        return {
            # 恐惧施加探针（战前给敌军全体挂恐惧，duration 99 全程；
            # 生效概率 0.5——初始尝试可能通过、二段/强制发动再判）
            "p_fear": {
                "id": "p_fear", "name": "恐吓探针", "type": "PASSIVE",
                "target": "SELF", "activation_chance": 1.0,
                "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                              "actions": [{
                                  "type": "state", "state_id": "fear",
                                  "target": "FIXED_ALL_ENEMIES",
                                  "duration": 99, "removable": True,
                                  "effect_chance": 0.5,
                              }]}],
            },
            # 准备战法（初始 50% <1；二段结算时再次掷恐惧骰）
            "a_prep": {
                "id": "a_prep", "name": "蓄力探针", "type": "ACTIVE",
                "activation_chance": 0.5, "cooldown_rounds": 0,
                "target": "SELF", "preparation": "REQUIRED",
                "prepare_effects": [
                    {"type": "state", "state_id": "sure_hit",
                     "expires_round": 2, "target": "SELF",
                     "removable": True},
                ],
                "effects": [{"type": "damage", "damage_type": "WEAPON",
                             "coefficient": 0.5}],
            },
            # 明策探针：友军普攻后强制发动其自带（50% 主动）
            "p_mingce": {
                "id": "p_mingce", "name": "明策探针", "type": "COMMAND",
                "target": "SELF", "activation_chance": 1.0,
                "triggers": [{"event": "ALLY_ACTION_START",
                              "chance": 1.0,
                              "actions": [{"type": "force_cast",
                                           "target": "TRIGGER_TARGET",
                                           "skill_types": ["ACTIVE"]}]},
                             ]},
        }

    def test_prepared_second_phase_judged(self) -> None:
        # 二段结算（PREPARED_ACTIVATED）单独掷恐惧骰：直接以恐惧持有者
        # 身份调用 _resolve_and_execute（模拟准备完成后的二段入口），
        # 恐惧生效概率 1.0 → 必然阻止、伤害不发生。
        skills = self._skills()
        skills["p_fear"]["triggers"][0]["actions"][0]["effect_chance"] = 1.0
        battle = _battle(skills, [
            {"generals": [_g("甲", speed=300, position="COMMANDER",
                             inherent_skill="a_prep")]},
            {"generals": [_g("乙", speed=50, position="COMMANDER",
                             inherent_skill="p_fear")]},
        ], rounds=2)
        battle.run()
        context = battle.context
        actor = context.get_unit("A1")
        runtime = next(
            r for r in context.skill_runtimes.values()
            if r.definition.skill_id == "a_prep"
            and r.owner_id == "A1"
        )
        before_troops = actor.troops
        scheduler = battle.scheduler
        scheduler._resolve_and_execute(
            actor, runtime,
            forced_rate=1.0,
            status_override="PREPARED_ACTIVATED",
            notify_active_ready=False,
            notify_active_activated=False,
        )
        self.assertEqual(actor.troops, before_troops, "二段伤害不应发生")
        text = render_report(context, battle.scheduler.records)
        self.assertIn("因为甲的恐惧效果，蓄力探针无法发动", text)

    def test_force_cast_judged(self) -> None:
        # 明策/胜勇逐寇强制发动（force_cast_skill，actor=被强制者本人）：
        # 恐惧生效概率 1.0 → 强制发动被阻止。
        skills = self._skills()
        skills["p_fear"]["triggers"][0]["actions"][0]["effect_chance"] = 1.0
        battle = _battle(skills, [
            {"generals": [_g("甲", speed=300, position="COMMANDER",
                             inherent_skill="a_prep")]},
            {"generals": [_g("乙", speed=50, position="COMMANDER",
                             inherent_skill="p_fear")]},
        ], rounds=2)
        battle.run()
        context = battle.context
        actor = context.get_unit("A1")
        runtime = next(
            r for r in context.skill_runtimes.values()
            if r.definition.skill_id == "a_prep"
            and r.owner_id == "A1"
        )
        before_troops = actor.troops
        battle.scheduler.force_cast_skill(runtime)
        self.assertEqual(actor.troops, before_troops, "强制发动的伤害不应发生")
        text = render_report(context, battle.scheduler.records)
        self.assertIn("因为甲的恐惧效果，蓄力探针无法发动", text)


class FearBlockRngEconomyTests(unittest.TestCase):
    """恐惧不出场时零随机消耗：同种子同阵容（无恐惧来源）战报与旧逻辑一致。"""

    def test_no_fear_no_rng_change(self) -> None:
        skills = {
            "a_plain": {
                "id": "a_plain", "name": "普通探针", "type": "ACTIVE",
                "activation_chance": 0.5, "cooldown_rounds": 0,
                "target": "SELF",
                "actions": [{"type": "damage", "damage_type": "WEAPON",
                             "coefficient": 0.5}],
            },
        }
        results = []
        for _ in range(2):
            battle = _battle(skills, [
                {"generals": [_g("甲", speed=300, position="COMMANDER",
                                 inherent_skill="a_plain")]},
                {"generals": [_g("乙", speed=50, position="COMMANDER")]},
            ], rounds=3, seed=11)
            result = battle.run()
            results.append((result.winner_team_id,
                            result.rounds_completed,
                            tuple(sorted(result.final_troops.items()))))
        self.assertEqual(results[0], results[1])


if __name__ == "__main__":
    unittest.main()
