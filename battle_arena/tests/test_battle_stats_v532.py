# -*- coding:utf-8 -*-
"""v5.32 统计字段（result.stats.units 每单位三个新键）的回归测试。

背景（v5.32，2026-12-25）：网页端结果弹窗新增「统计」表，每名武将一行——
普攻杀敌、战法杀敌（所有战法合计）、救援（所有来源合计）、损失（初始
兵力−终局剩余兵力）、伤兵（战斗结束时刻的伤兵池）。后端在 summarize()
的单位条目上补 skill_damage / recovery_dealt / wounded_troops 三键，前端
直接按这些键名读取 /api/battle 响应里的 result.stats.units[单位编号]。

写法参照 tests/test_report_details.py 的 NormalAttackRecoveryAttribution
Tests：内联 skill_library + parse_config + simulate；需要对照引擎运行态
（伤兵池快照）时改用 build_battle 后取 battle.context。

口径说明（与任务包原文的一处出入）：技能施加的持续伤害（灼烧 burn）在
当前引擎里 tick 事件的 payload 带 source_skill_id（sgs_v2/battle_core/
trigger_system.py 的状态结算），因此 DOT 伤害**会**记入施加战法条目——
「skill_damage − Σ战法条目 damage」在纯 DOT 场景下为 0，而非任务包设想
的大于 0。本文件按引擎实际行为锁定：DOT 计入 skill_damage，且同时计入
施加战法条目。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import build_battle  # noqa: E402
from battle_arena.config import parse_config  # noqa: E402
from battle_arena.report import summarize  # noqa: E402
from battle_arena.runner import simulate  # noqa: E402


def _general(name: str, **overrides) -> dict:
    """迷你武将：字段形状同 tests/test_report_details.py 的探针武将。"""
    base = {
        "name": name,
        "position": "COMMANDER",
        "troops": 20000,
        "attack": 100,
        "defense": 100,
        "speed": 100,
        "intelligence": 100,
    }
    base.update(overrides)
    return base


def _assert_stats_invariants(testcase: unittest.TestCase, stats: dict) -> None:
    """任务 1 的通用断言：三键存在、非负 int、skill_damage 恒等式成立。"""
    units = stats["units"]
    testcase.assertTrue(units)
    for unit_id, unit in units.items():
        for key in ("skill_damage", "recovery_dealt", "wounded_troops"):
            testcase.assertIn(key, unit, f"{unit_id} 缺少 {key}")
            value = unit[key]
            testcase.assertIsInstance(
                value, int, f"{unit_id}.{key} 应是 int，实际 {type(value)}"
            )
            testcase.assertFalse(
                isinstance(value, bool), f"{unit_id}.{key} 不应是 bool"
            )
            testcase.assertGreaterEqual(value, 0, f"{unit_id}.{key} 应非负")
        testcase.assertEqual(
            unit["skill_damage"],
            unit["damage_dealt"] - unit["normal_attack_damage"],
            f"{unit_id} 的 skill_damage 应恒等于 damage_dealt 减普攻伤害",
        )


# ---------------------------------------------------------------------------
# 场景一：吸血（倒戈）+ 直接治疗 —— 治疗输出 recovery_dealt。
# ---------------------------------------------------------------------------

_LIFESTEAL_SKILL = {
    "id": "v532_lifesteal",
    "name": "倒戈探针",
    "type": "PASSIVE",
    "target": "SELF",
    "triggers": [
        {
            "event": "PRE_BATTLE_SKILL",
            "chance": 1.0,
            "actions": [
                {
                    "type": "state",
                    "state_id": "weapon_lifesteal",
                    "rate": 1.0,
                    "duration": 99,
                    "target": "SELF",
                    "removable": False,
                }
            ],
        }
    ],
}

_HEAL_SKILL = {
    "id": "v532_heal",
    "name": "治疗探针",
    "type": "ACTIVE",
    "activation_chance": 1.0,
    "cooldown_rounds": 0,
    "target": "SELF",
    "actions": [{"type": "recovery", "target": "SELF", "amount": 1000}],
}


class RecoveryDealtTests(unittest.TestCase):
    """recovery_dealt：该武将战法造成的治疗总量（输出方向）。"""

    @classmethod
    def setUpClass(cls) -> None:
        config = parse_config(
            {
                "max_rounds": 2,
                "skill_library": {
                    "v532_lifesteal": _LIFESTEAL_SKILL,
                    "v532_heal": _HEAL_SKILL,
                },
                "teams": [
                    {
                        "generals": [
                            dict(
                                _general(
                                    "甲",
                                    attack=100,
                                    defense=1,
                                    speed=50,
                                    intelligence=100,
                                ),
                                inherent_skill="v532_lifesteal",
                                carried_skills=["v532_heal"],
                            )
                        ]
                    },
                    {
                        "generals": [
                            _general(
                                "乙",
                                attack=1000,
                                defense=100,
                                speed=300,
                            )
                        ]
                    },
                ],
            }
        )
        cls.outcome = simulate(config, seed=1)

    def test_keys_identity_and_types(self) -> None:
        _assert_stats_invariants(self, self.outcome.stats)

    def test_recovery_dealt_equals_skill_entries_sum(self) -> None:
        # normal_attack_recovery 当前恒 0，故 recovery_dealt == Σ战法条目
        # recovery；对全体单位成立（无治疗战法的单位为 0）。
        for unit_id, unit in self.outcome.stats["units"].items():
            expected = unit["normal_attack_recovery"] + sum(
                skill["recovery"] for skill in unit["skills"].values()
            )
            self.assertEqual(
                unit["recovery_dealt"], expected, unit_id
            )
            self.assertEqual(unit["normal_attack_recovery"], 0, unit_id)

    def test_lifesteal_and_heal_unit_has_positive_recovery(self) -> None:
        attacker = self.outcome.stats["units"]["A1"]
        self.assertGreater(attacker["skills"]["v532_lifesteal"]["recovery"], 0)
        self.assertGreater(attacker["skills"]["v532_heal"]["recovery"], 0)
        self.assertGreater(attacker["recovery_dealt"], 0)
        # 方向相反的 troops_recovered（被治疗量）这里同额，仅确认两键并存。
        self.assertGreater(attacker["troops_recovered"], 0)


# ---------------------------------------------------------------------------
# 场景二：灼烧 DOT 计入 skill_damage（对照同阵容不带 DOT）。
# ---------------------------------------------------------------------------

_BURN_SKILL = {
    "id": "v532_burn_dot",
    "name": "灼烧探针",
    "type": "ACTIVE",
    "activation_chance": 1.0,
    "cooldown_rounds": 0,
    "target": "SELF",
    "actions": [
        {
            "type": "state",
            "state_id": "burn",
            "chance": 1.0,
            "continuous_damage_coefficient": 0.5,
            "duration": 2,
            "removable": True,
            "target": "FIXED_ALL_ENEMIES",
        }
    ],
}


def _dot_config(with_dot: bool):
    """同一阵容：带 / 不带施加灼烧的战法，其余完全一致。"""
    attacker = _general(
        "甲", speed=300, intelligence=200
    )
    if with_dot:
        attacker["inherent_skill"] = "v532_burn_dot"
    return parse_config(
        {
            "max_rounds": 4,
            "skill_library": {"v532_burn_dot": _BURN_SKILL} if with_dot else {},
            "teams": [
                {"generals": [attacker]},
                {
                    "generals": [
                        _general(
                            "乙",
                            attack=60,
                            defense=60,
                            speed=50,
                            intelligence=10,
                        )
                    ]
                },
            ],
        }
    )


class DotSkillDamageTests(unittest.TestCase):
    """DOT（持续伤害）计入 skill_damage，不与普攻混淆。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.with_dot = simulate(_dot_config(True), seed=3)
        cls.control = simulate(_dot_config(False), seed=3)

    def test_keys_identity_and_types(self) -> None:
        _assert_stats_invariants(self, self.with_dot.stats)
        _assert_stats_invariants(self, self.control.stats)

    def test_control_attacker_has_zero_skill_damage(self) -> None:
        # 对照组攻方没有任何战法，全部伤害都是普攻 → skill_damage == 0。
        attacker = self.control.stats["units"]["A1"]
        self.assertGreater(attacker["normal_attack_damage"], 0)
        self.assertEqual(attacker["skill_damage"], 0)

    def test_dot_counts_into_skill_damage(self) -> None:
        # 带 DOT 的攻方 skill_damage 明显大于对照组，差值即灼烧伤害。
        dot_attacker = self.with_dot.stats["units"]["A1"]
        control_attacker = self.control.stats["units"]["A1"]
        self.assertGreater(
            dot_attacker["skill_damage"], control_attacker["skill_damage"]
        )
        self.assertGreater(dot_attacker["skill_damage"], 0)

    def test_dot_damage_attributed_to_applying_skill_entry(self) -> None:
        # 引擎现状（见文件头口径说明）：灼烧 tick 事件带 source_skill_id，
        # DOT 伤害同时记入施加战法条目——该战法除施加灼烧外无任何直接
        # 伤害动作，故条目 damage 就是 DOT 伤害，且 == skill_damage。
        attacker = self.with_dot.stats["units"]["A1"]
        entry = attacker["skills"]["v532_burn_dot"]
        self.assertGreater(entry["damage"], 0)
        entries_sum = sum(skill["damage"] for skill in attacker["skills"].values())
        self.assertEqual(attacker["skill_damage"], entries_sum)
        self.assertGreaterEqual(
            attacker["skill_damage"] - entries_sum, 0
        )


# ---------------------------------------------------------------------------
# 场景三：伤兵池快照 + 损失口径（需要引擎运行态对照，走 build_battle）。
# ---------------------------------------------------------------------------


def _run_with_context(config, *, seed: int):
    battle = build_battle(config, seed=seed)
    result = battle.run()
    stats = summarize(battle.context, battle.scheduler.records, result)
    return stats, battle


class WoundedTroopsGrindTests(unittest.TestCase):
    """磨血局：双方受伤但未阵亡 → 伤兵池 > 0 且等于运行态终值。"""

    INITIAL_TROOPS = 20000

    @classmethod
    def setUpClass(cls) -> None:
        config = parse_config(
            {
                "max_rounds": 4,
                "teams": [
                    {
                        "generals": [
                            _general("甲", speed=300, intelligence=200)
                        ]
                    },
                    {
                        "generals": [
                            _general(
                                "乙",
                                attack=60,
                                defense=60,
                                speed=50,
                                intelligence=10,
                            )
                        ]
                    },
                ],
            }
        )
        cls.stats, cls.battle = _run_with_context(config, seed=3)

    def test_keys_identity_and_types(self) -> None:
        _assert_stats_invariants(self, self.stats)

    def test_wounded_matches_runtime_for_every_unit(self) -> None:
        for unit_id, unit in self.stats["units"].items():
            runtime = self.battle.context.units[unit_id]
            self.assertEqual(
                unit["wounded_troops"],
                runtime.wounded_troops,
                f"{unit_id} 的伤兵池应等于运行态终值",
            )

    def test_injured_alive_units_have_positive_wounded(self) -> None:
        # 双方都掉血且未阵亡：伤兵池 > 0、阵亡回合为 None。
        for unit_id, unit in self.stats["units"].items():
            self.assertIsNone(unit["defeated_round"], unit_id)
            self.assertGreater(unit["damage_taken"], 0, unit_id)
            self.assertLess(unit["final_troops"], unit["max_troops"], unit_id)
            self.assertGreater(unit["wounded_troops"], 0, unit_id)

    def test_loss_semantics_max_minus_final(self) -> None:
        # 损失口径：max_troops 即开战兵力（= 配置初始兵力），损失 =
        # max_troops − final_troops，与运行态差值一致。
        for unit_id, unit in self.stats["units"].items():
            runtime = self.battle.context.units[unit_id]
            self.assertEqual(unit["max_troops"], self.INITIAL_TROOPS, unit_id)
            self.assertEqual(
                unit["max_troops"] - unit["final_troops"],
                runtime.max_troops - runtime.troops,
                f"{unit_id} 的损失应等于初始兵力减终局兵力",
            )


class WoundedTroopsOneshotTests(unittest.TestCase):
    """秒杀局：满血单位伤兵池为 0；阵亡单位兵力归零、伤兵池清零。"""

    @classmethod
    def setUpClass(cls) -> None:
        config = parse_config(
            {
                "max_rounds": 3,
                "teams": [
                    {
                        "generals": [
                            _general(
                                "猛将",
                                troops=10000,
                                attack=3000,
                                defense=200,
                                speed=400,
                            )
                        ]
                    },
                    {
                        "generals": [
                            _general(
                                "弱兵",
                                troops=500,
                                attack=10,
                                defense=1,
                                speed=10,
                                intelligence=1,
                            )
                        ]
                    },
                ],
            }
        )
        cls.stats, cls.battle = _run_with_context(config, seed=1)

    def test_keys_identity_and_types(self) -> None:
        _assert_stats_invariants(self, self.stats)

    def test_full_hp_unit_has_zero_wounded(self) -> None:
        # 胜方全程未被打（damage_taken == 0、兵力未掉）→ 伤兵池为 0。
        attacker = self.stats["units"]["A1"]
        self.assertEqual(attacker["damage_taken"], 0)
        self.assertEqual(attacker["final_troops"], attacker["max_troops"])
        self.assertEqual(attacker["wounded_troops"], 0)

    def test_defeated_unit_has_zero_wounded_and_troops(self) -> None:
        # 兵力归零时伤兵池清零（sgs_v2/battle_core/troop_system.py 的
        # apply_damage： defeated units do not retain recoverable capacity）。
        victim = self.stats["units"]["B1"]
        self.assertIsNotNone(victim["defeated_round"])
        self.assertGreater(victim["damage_taken"], 0)
        self.assertEqual(victim["final_troops"], 0)
        self.assertEqual(victim["wounded_troops"], 0)
        self.assertEqual(
            self.battle.context.units["B1"].wounded_troops, 0
        )

    def test_wounded_matches_runtime_for_every_unit(self) -> None:
        for unit_id, unit in self.stats["units"].items():
            runtime = self.battle.context.units[unit_id]
            self.assertEqual(
                unit["wounded_troops"], runtime.wounded_troops, unit_id
            )


if __name__ == "__main__":
    unittest.main()
