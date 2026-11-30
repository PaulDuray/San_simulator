# -*- coding:utf-8 -*-
"""coefficient_bonus（伤害系数按累计量×进度加成）回归（v4.59）。

- 8 种累计量记账与读取（含持续伤害跳伤归施加者、多段伤害每段计次）；
- 消费（consume）= 触发后账本推进到触发前读数，两战法共用互不干扰、
  镜像对局各算各的；无目标不消费；
- 状态来源判定（SELF / 执行者改写仍归拥有者）；旧键报错。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config, ConfigError
from battle_arena.meters import METERS_KEY


def _general(name: str, *, speed=100, attack=100, defense=10, intelligence=100,
             troops=100000, skills=(), **extra) -> dict:
    general = {
        "name": name,
        "position": extra.pop("position", "COMMANDER"),
        "troops": troops,
        "attack": attack,
        "defense": defense,
        "speed": speed,
        "intelligence": intelligence,
        "carried_skills": list(skills),
    }
    general.update(extra)
    return general


def _meter_damage(meter: str, per_unit: float, *, consume=False, scope="UNIT",
                  state_id=None, source_skill=None, skill_id="cb_probe") -> dict:
    bonus = {"meter": meter, "per_unit": per_unit}
    if scope != "UNIT":
        bonus["scope"] = scope
    if consume:
        bonus["consume"] = True
    if state_id:
        bonus["state_id"] = state_id
    if source_skill:
        bonus["source_skill"] = source_skill
    return {
        "id": skill_id,
        "name": "加成探针",
        "type": "ACTIVE",
        "activation_chance": 1.0,
        "cooldown_rounds": 0,
        "target": "SINGLE_RANDOM_ENEMY",
        "actions": [
            {"type": "damage", "damage_type": "ATTRIBUTELESS",
             "coefficient": 0.01, "coefficient_bonus": bonus}
        ],
    }


def _run(team_a, team_b, library, *, max_rounds=2, seed=1):
    config = parse_config(
        {
            "max_rounds": max_rounds,
            "seed": seed,
            "skill_library": library,
            "teams": [{"generals": team_a}, {"generals": team_b}],
        }
    )
    battle = build_battle(config, seed=seed)
    battle.run()
    return battle


def _coefficients(battle, skill_id="cb_probe"):
    return [
        (e.round_no, e.actor_id, round(float(e.payload["coefficient"]), 6))
        for e in battle.context.event_bus.history
        if e.event_type.name == "DAMAGE_DEALT"
        and (e.payload or {}).get("source_skill_id") == skill_id
    ]


def _heal_overflow_pair(*, consume: bool) -> dict:
    """满血治疗探针（溢出记账）+ 加成探针。"""
    heal = {
        "id": "heal_probe",
        "name": "满血治疗",
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {"event": "ROUND_START", "chance": 1.0, "actions": [
                {"type": "recovery", "attribute": "INTELLIGENCE",
                 "heal_coefficient": 5.0, "target": "SELF"}]}
        ],
    }
    return {"heal_probe": heal, "cb_probe": _meter_damage("heal_overflow", 0.001, consume=consume)}


class HealOverflowTests(unittest.TestCase):
    def test_accumulates_and_bonuses(self) -> None:
        library = _heal_overflow_pair(consume=False)
        battle = _run(
            [_general("甲", skills=["heal_probe", "cb_probe"], speed=300)],
            [_general("乙", speed=10)],
            library,
            max_rounds=2,
        )
        meters = battle.context.metadata.get(METERS_KEY) or {}
        overflow = (meters.get("heal_overflow") or {}).get("A1", 0)
        self.assertGreater(overflow, 0, "满血治疗应产生溢出累计")
        coeffs = _coefficients(battle)
        self.assertTrue(coeffs)
        bonus_coeff = coeffs[0][2] - 0.01
        self.assertGreater(bonus_coeff, 0, "系数应带溢出加成")

    def test_consume_resets_progress_between_rounds(self) -> None:
        library = _heal_overflow_pair(consume=True)
        battle = _run(
            [_general("甲", skills=["heal_probe", "cb_probe"], speed=300)],
            [_general("乙", speed=10)],
            library,
            max_rounds=3,
        )
        coeffs = _coefficients(battle)
        self.assertGreaterEqual(len(coeffs), 3, "应有多次触发")
        bonus_values = [c - 0.01 for _, _, c in coeffs]
        # 每次触发都只用「触发前新增」：首回合加成最大，之后回落后再涨。
        self.assertGreater(bonus_values[0], bonus_values[1], "消费后加成应回落")
        self.assertGreater(bonus_values[2], bonus_values[1], "新一轮溢出后再增长")

    def test_two_skills_share_meter_independently(self) -> None:
        probe_a = _meter_damage("heal_overflow", 0.001, consume=True, skill_id="probe_a")
        probe_b = _meter_damage("heal_overflow", 0.002, consume=True, skill_id="probe_b")
        library = {"heal_probe": _heal_overflow_pair(consume=False)["heal_probe"],
                   "probe_a": probe_a, "probe_b": probe_b}
        general = _general("甲", skills=["probe_a", "probe_b"], speed=300)
        general["inherent_skill"] = "heal_probe"
        battle = _run(
            [general],
            [_general("乙", speed=10)],
            library,
            max_rounds=2,
        )
        # 同一读数下：B 的 per_unit 是 A 的两倍 → 系数增量也应约两倍。
        bonus_a = [c - 0.01 for _, _, c in _coefficients(battle, "probe_a")]
        bonus_b = [c - 0.01 for _, _, c in _coefficients(battle, "probe_b")]
        self.assertTrue(bonus_a and bonus_b)
        self.assertAlmostEqual(bonus_b[0], bonus_a[0] * 2, places=3,
                               msg="两战法独立账本：同读数下按各自 per_unit 加成")

    def test_mirror_battles_isolate_progress(self) -> None:
        probe = _meter_damage("heal_overflow", 0.001, consume=True)
        heal = _heal_overflow_pair(consume=False)["heal_probe"]
        library = {"cb_probe": probe, "heal_probe": heal}
        battle = _run(
            [_general("甲", skills=["cb_probe", "heal_probe"], speed=300)],
            [_general("乙", skills=["cb_probe", "heal_probe"], speed=200)],
            library,
            max_rounds=2,
        )
        coeffs = _coefficients(battle)
        by_actor = {}
        for round_no, actor_id, coefficient in coeffs:
            by_actor.setdefault(actor_id, []).append(coefficient)
        self.assertIn("A1", by_actor)
        self.assertIn("B1", by_actor)
        # 双方各自消费、互不串台：首次加成应同为满溢出（数值相同）。
        self.assertAlmostEqual(by_actor["A1"][0], by_actor["B1"][0], places=3,
                               msg="镜像对局双方加成应独立且对称")


class DamageMeterTests(unittest.TestCase):
    def test_damage_dealt_meter_scales_with_dealt(self) -> None:
        # 「伤害受造成伤害量影响」合成战法：被动先砍一刀，加成探针随后发动。
        chip = {
            "id": "chip",
            "name": "先砍一刀",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {"event": "ACTION_START_SKILLS", "chance": 1.0, "actions": [
                    {"type": "damage", "damage_type": "WEAPON", "coefficient": 2.0,
                     "target": "SINGLE_RANDOM_ENEMY"}]}
            ],
        }
        probe = _meter_damage("damage_dealt", 0.001)
        library = {"chip": chip, "cb_probe": probe}
        battle = _run(
            [_general("甲", skills=["chip", "cb_probe"], speed=300, attack=500)],
            [_general("乙", speed=10, defense=10)],
            library,
            max_rounds=2,
        )
        coeffs = _coefficients(battle)
        self.assertTrue(coeffs)
        bonus = coeffs[0][2] - 0.01
        self.assertGreater(bonus, 0.2, "系数应带上一次造成的伤害量加成")

    def test_count_meters(self) -> None:
        # 次数口径：被规避不记、被抵御/伤害 0 记、多段各计。
        probe = _meter_damage("damage_dealt_count", 0.1)
        library = {"cb_probe": probe}
        battle = _run(
            [_general("甲", skills=["cb_probe"], speed=300, attack=2000)],
            [_general("乙", speed=10, defense=100000, troops=100000)],
            library,
            max_rounds=2,
        )
        meters = battle.context.metadata.get(METERS_KEY) or {}
        dealt_count = (meters.get("damage_dealt_count") or {}).get("A1", 0)
        self.assertGreaterEqual(dealt_count, 3, "每次 DAMAGE_DEALT（含 0 伤）应各计一次")
        # 触发时序：探针（ACTION_START_SKILLS）先于普攻。第 1 回合触发时
        # A1 的历史次数为 0 → 加成 0；第 2 回合触发时已有第 1 回合的探针 +
        # 普攻共 2 次 → 加成 0.2。
        coeffs = _coefficients(battle)
        self.assertTrue(coeffs)
        self.assertAlmostEqual(coeffs[0][2], 0.01, places=3, msg="首次触发无历史次数")
        self.assertAlmostEqual(coeffs[1][2], 0.21, places=3,
                               msg="第二次触发按此前 2 次伤害计次加成")

    def test_state_applied_counts_only_own_skill(self) -> None:
        # 密计诛逆场景：数「自己施加的某状态」次数；他战法施加同名状态不数。
        debuffer = {
            "id": "debuff_probe",
            "name": "降伤探针",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {"event": "ROUND_START", "chance": 1.0, "actions": [
                    {"type": "state", "state_id": "arena_final_down", "rate": 0.1,
                     "target": "SINGLE_RANDOM_ENEMY", "duration": 5, "removable": True}]}
            ],
        }
        probe = _meter_damage("state_applied", 0.1, state_id="arena_final_down")
        library = {"debuff_probe": debuffer, "cb_probe": probe}
        battle = _run(
            [_general("甲", skills=["cb_probe"], speed=300)],
            [_general("乙", skills=["debuff_probe"], speed=10)],
            library,
            max_rounds=2,
        )
        coeffs = _coefficients(battle)
        self.assertTrue(coeffs)
        # 加成应恒为 0.01（甲从未自己施加过 arena_final_down）。
        self.assertTrue(all(c == 0.01 for _, _, c in coeffs),
                        "他战法施加的同名状态不应计入")

    def test_state_applied_owner_attribution_via_override(self) -> None:
        # 执行者被 actor_override 改写时，state_applied 仍归战法拥有者。
        owner_debuff = {
            "id": "owner_debuff",
            "name": "主将降伤",
            "type": "COMMAND",
            "target": "SELF",
            "triggers": [
                {"event": "ACTION_START_SKILLS", "chance": 1.0,
                 "actor_override": "COMMANDER",
                 "actions": [
                     {"type": "state", "state_id": "arena_final_down", "rate": 0.1,
                      "target": "SINGLE_RANDOM_ENEMY", "duration": 5,
                      "removable": True}]}
            ],
        }
        # 探针用 ANY：数「丙施加的 arena_final_down」——验证执行者被
        # actor_override 改写时，施加仍归战法拥有者丙（而非主将甲）。
        probe = _meter_damage("state_applied", 0.1, state_id="arena_final_down",
                              source_skill="ANY")
        library = {"owner_debuff": owner_debuff, "cb_probe": probe}
        battle = _run(
            # 丙（副将）带降伤战法，主将位是甲：actor_override 让主将执行，
            # 但 state_applied 仍应记在丙（拥有者）头上。
            [
                _general("甲", speed=300),
                _general("丙", speed=290, skills=["owner_debuff", "cb_probe"],
                         position="DEPUTY_1"),
            ],
            [_general("乙", speed=10)],
            library,
            max_rounds=2,
        )
        meters = battle.context.metadata.get(METERS_KEY) or {}
        applied = (meters.get("state_applied") or {})
        owned = [k for k in applied if k.startswith("A2|arena_final_down|")]
        self.assertTrue(owned, "应记在战法拥有者丙头上（A2 维度键）")


class ConsumeTimingTests(unittest.TestCase):
    def test_no_target_no_consume(self) -> None:
        # 无可选目标（敌方全灭式场景用空目标模式模拟）：不读也不消费。
        probe = {
            "id": "cb_probe",
            "name": "加成探针",
            "type": "ACTIVE",
            "activation_chance": 1.0,
            "cooldown_rounds": 0,
            "target": "SINGLE_RANDOM_ENEMY",
            "actions": [
                {"type": "damage", "damage_type": "ATTRIBUTELESS", "coefficient": 0.01,
                 "target": "SINGLE_ENEMY_SPEED_BELOW_SELF",
                 "coefficient_bonus": {"meter": "heal_overflow", "per_unit": 0.001,
                                       "consume": True}}
            ],
        }
        heal = _heal_overflow_pair(consume=False)["heal_probe"]
        library = {"cb_probe": probe, "heal_probe": heal}
        battle = _run(
            # 乙速度不低于甲 → 无可选目标。
            [_general("甲", skills=["cb_probe", "heal_probe"], speed=100)],
            [_general("乙", speed=100)],
            library,
            max_rounds=2,
        )
        progress = battle.context.metadata.get("arena_bonus_progress") or {}
        self.assertEqual(progress, {}, "无目标触发不应推进任何账本")


class ConfigValidationTests(unittest.TestCase):
    def test_old_key_is_rejected_with_rename_hint(self) -> None:
        with self.assertRaises(ConfigError) as ctx:
            parse_config(
                {
                    "max_rounds": 1,
                    "skill_library": {
                        "bad": {
                            "id": "bad", "name": "旧键", "type": "ACTIVE",
                            "activation_chance": 1.0, "target": "SELF",
                            "actions": [
                                {"type": "damage", "damage_type": "WEAPON",
                                 "coefficient": 1.0,
                                 "metadata_rate_bonus": {"per_unit": 0.1}}
                            ],
                        }
                    },
                    "teams": [
                        {"generals": [_general("甲", skills=["bad"])]},
                        {"generals": [_general("乙", speed=10)]},
                    ],
                }
            )
        self.assertIn("coefficient_bonus", str(ctx.exception))

    def test_state_applied_requires_state_id(self) -> None:
        with self.assertRaises(ConfigError):
            parse_config(
                {
                    "max_rounds": 1,
                    "skill_library": {
                        "bad": {
                            "id": "bad", "name": "缺状态", "type": "ACTIVE",
                            "activation_chance": 1.0, "target": "SELF",
                            "actions": [
                                {"type": "damage", "damage_type": "WEAPON",
                                 "coefficient": 1.0,
                                 "coefficient_bonus": {"meter": "state_applied",
                                                       "per_unit": 0.1}}
                            ],
                        }
                    },
                    "teams": [
                        {"generals": [_general("甲", skills=["bad"])]},
                        {"generals": [_general("乙", speed=10)]},
                    ],
                }
            )

    def test_real_data_migration_assertions(self) -> None:
        # 结构断言（per_unit 数值用户可在网页端随时调整，不锁具体值）。
        from battle_arena.data_store import load_data_libraries

        skills = load_data_libraries().skills
        bonus = skills["tao_yuan_jie_yi"]["triggers"][2]["actions"][0]["actions"][0]["coefficient_bonus"]
        self.assertEqual(bonus["meter"], "heal_overflow")
        self.assertEqual(bonus["scope"], "TEAM")
        self.assertTrue(bonus["consume"])
        self.assertGreater(bonus["per_unit"], 0)
        bonus = skills["li_yue"]["triggers"][2]["actions"][0]["coefficient_bonus"]
        self.assertEqual(bonus["meter"], "heal_overflow")
        self.assertTrue(bonus["consume"])
        bonus = skills["fei_xiong_jun"]["triggers"][1]["actions"][0]["coefficient_bonus"]
        self.assertEqual(bonus["meter"], "heal_dealt")
        self.assertEqual(bonus["scope"], "TEAM")
        self.assertTrue(bonus["consume"])
        bonus = skills["cheng_tian_jing_shi"]["triggers"][2]["actions"][0]["coefficient_bonus"]
        self.assertEqual(bonus["meter"], "state_applied")
        self.assertEqual(bonus["state_id"], "intimidation")
        bonus = skills["mi_ji_zhu_ni"]["triggers"][2]["actions"][0]["coefficient_bonus"]
        self.assertEqual(bonus["meter"], "state_applied")
        self.assertEqual(bonus["state_id"], "arena_final_down")


if __name__ == "__main__":
    unittest.main()
