# -*- coding: utf-8 -*-
"""伤害率“受a影响”缩放规则回归（v4.58，2026-11-28 用户口径）。

- 谋略伤害（伤害率46%，受统率影响）= 伤害率按统率缩放（桃园结义）；
- 兵刃伤害（伤害率25%，受主将统率影响）= 伤害率按主将统率缩放（密计诛逆）；
- 谋略伤害（受智力影响）只是强调类型、不缩放（神火计 68% / 灼烧 34%）；
- attacker_attribute 攻方属性覆盖与配置校验；未知键报错。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config, ConfigError
from battle_arena.data_store import load_data_libraries


def _general(name: str, *, speed=300, attack=100, defense=100, intelligence=100,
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


def _coefficients(battle, skill_id: str) -> list[float]:
    return [
        float(event.payload["coefficient"])
        for event in battle.context.event_bus.history
        if event.event_type.name == "DAMAGE_DEALT"
        and (event.payload or {}).get("source_skill_id") == skill_id
    ]


def _run(team_a, team_b, library, *, max_rounds=1, seed=1):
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


class DataAssertionsTests(unittest.TestCase):
    """真实数据的定义断言（缩放位置与类型）。"""

    def test_taoyuan_strategy_segment_scales_by_defense(self) -> None:
        skill = load_data_libraries().skills["tao_yuan_jie_yi"]
        action = skill["triggers"][1]["actions"][0]["actions"][0]
        self.assertEqual(action["damage_type"], "STRATEGY")
        self.assertEqual(
            action["scaling"],
            {"attribute": "DEFENSE", "a": 200, "b": 300, "c": 1},
        )

    def test_miji_assault_segment_scales_and_execution_is_attributeless(self) -> None:
        skill = load_data_libraries().skills["mi_ji_zhu_ni"]
        assault = skill["triggers"][1]["actions"][0]
        self.assertEqual(assault["damage_type"], "WEAPON")
        self.assertEqual(
            assault["scaling"],
            {"attribute": "DEFENSE", "a": 150, "b": 150, "c": 1},
        )
        execution = skill["triggers"][2]
        self.assertNotIn("actor_override", execution, "斩杀执行者应为自身")
        action = execution["actions"][0]
        self.assertEqual(action["damage_type"], "ATTRIBUTELESS")

    def test_shenhuoji_has_no_plain_intelligence_scaling(self) -> None:
        skill = load_data_libraries().skills["shen_huo_ji"]
        main_hit = skill["triggers"][0]["actions"][0]
        self.assertNotIn("scaling", main_hit, "“受智力影响”不缩放")
        burn = skill["triggers"][1]["actions"][0]
        self.assertNotIn("scaling", burn, "灼烧“受智力影响”不缩放")
        followup = skill["triggers"][0]["actions"][1]["branches"][0]["actions"][0]
        self.assertEqual(
            followup["scaling"]["attribute"], "INTELLIGENCE_DIFFERENCE",
            "智力差缩放保留",
        )

    def test_jiefanwei_dynamic_type_and_handang_override(self) -> None:
        skill = load_data_libraries().skills["jie_fan_wei"]
        conditional = skill["triggers"][1]["actions"][0]
        action = conditional["actions"][0]
        self.assertEqual(action["damage_type"], "HIGHER_OF_ATTACK_AND_INTELLIGENCE")
        handang = conditional["branches"][0]
        self.assertEqual(handang["conditions"]["owner_names"], ["韩当"])
        self.assertEqual(handang["overrides"]["1"]["coefficient"], 0.72)


class DamageRateScalingTests(unittest.TestCase):
    def test_strategy_hit_scales_by_defense_of_executor(self) -> None:
        # 桃园结义谋略段：系数 = 0.46 × ((统率 + 200) / 300)。
        skill = load_data_libraries().skills["tao_yuan_jie_yi"]
        # 只保留谋略段，避免溢出治疗量加成干扰系数；触发概率固定为 1。
        skill = {**skill, "triggers": [skill["triggers"][1]]}
        skill["triggers"][0]["chance"] = 1.0
        skill["triggers"][0].pop("chance_scaling", None)
        skill["triggers"][0].pop("chance_cap", None)
        # 需要处理溢出治疗量 metadata_rate_bonus 的缺省存储器（无治疗 → 0）。
        action = skill["triggers"][0]["actions"][0]["actions"][0]
        action.pop("metadata_rate_bonus", None)
        library = {"ty_probe": skill}
        battle = _run(
            [_general("甲", defense=400, intelligence=1000)],
            # 执行者 = 己方（乙队）统率最高者：乙（统率 400）→ 系数 0.92。
            [_general("乙", defense=400, speed=50, intelligence=10,
                      skills=["ty_probe"])],
            library,
        )
        coeffs = _coefficients(battle, "ty_probe")
        self.assertTrue(coeffs, "谋略段应发动")
        expected = 0.46 * ((400 + 200) / 300)
        self.assertAlmostEqual(coeffs[0], expected, places=6)

    def test_plain_intelligence_influence_does_not_scale(self) -> None:
        # “谋略伤害（受智力影响）”不缩放：智力翻倍后系数不变。
        probe = {
            "id": "int_probe",
            "name": "智力探针",
            "type": "ACTIVE",
            "activation_chance": 1.0,
            "cooldown_rounds": 0,
            "target": "SINGLE_RANDOM_ENEMY",
            "actions": [
                {"type": "damage", "damage_type": "STRATEGY", "coefficient": 0.68}
            ],
        }
        buff = {
            "id": "int_buff",
            "name": "智力增益",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "PRE_BATTLE_SKILL",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "attribute",
                            "attribute": "intelligence",
                            "mode": "flat",
                            "amount": 5000,
                            "duration": 99,
                            "removable": False,
                        }
                    ],
                }
            ],
        }
        library = {"int_probe": probe, "int_buff": buff}

        def coeffs(with_buff: bool) -> list[float]:
            skills = ["int_probe", "int_buff"] if with_buff else ["int_probe"]
            battle = _run(
                [_general("甲", intelligence=100, speed=300, skills=skills)],
                [_general("乙", defense=10, speed=10)],
                library,
            )
            return _coefficients(battle, "int_probe")

        self.assertEqual(coeffs(False), coeffs(True), "智力抬升不应改变系数")


class AttackerAttributeTests(unittest.TestCase):
    def _library(self) -> dict:
        return {
            "atk_probe": {
                "id": "atk_probe",
                "name": "攻方属性探针",
                "type": "ACTIVE",
                "activation_chance": 1.0,
                "cooldown_rounds": 0,
                "target": "SINGLE_RANDOM_ENEMY",
                "actions": [
                    {
                        "type": "damage",
                        "damage_type": "STRATEGY",
                        "coefficient": 1.0,
                        "attacker_attribute": "DEFENSE",
                    }
                ],
            },
            "def_buff": {
                "id": "def_buff",
                "name": "统率增益",
                "type": "PASSIVE",
                "target": "SELF",
                "triggers": [
                    {
                        "event": "PRE_BATTLE_SKILL",
                        "chance": 1.0,
                        "actions": [
                            {
                                "type": "attribute",
                                "attribute": "defense",
                                "mode": "flat",
                                "amount": 3000,
                                "duration": 99,
                                "removable": False,
                            }
                        ],
                    }
                ],
            },
        }

    def _base_damage(self, with_buff: bool) -> float:
        library = self._library()
        skills = ["atk_probe", "def_buff"] if with_buff else ["atk_probe"]
        battle = _run(
            [_general("甲", defense=200, speed=300, intelligence=10,
                      skills=skills)],
            [_general("乙", defense=10, speed=10, intelligence=100)],
            library,
        )
        damages = [
            event.payload
            for event in battle.context.event_bus.history
            if event.event_type.name == "DAMAGE_DEALT"
            and (event.payload or {}).get("source_skill_id") == "atk_probe"
        ]
        self.assertTrue(damages)
        return float(damages[0]["base_damage"])

    def test_defense_override_feeds_offense_attribute(self) -> None:
        # 攻方属性=统率：统率 +3000 → 属性伤害显著变大；智力只有 10。
        self.assertGreater(self._base_damage(True), self._base_damage(False) * 5)

    def test_attributeless_rejects_attacker_attribute(self) -> None:
        raw = {
            "id": "bad_probe",
            "name": "非法探针",
            "type": "ACTIVE",
            "activation_chance": 1.0,
            "target": "SINGLE_RANDOM_ENEMY",
            "actions": [
                {
                    "type": "damage",
                    "damage_type": "ATTRIBUTELESS",
                    "coefficient": 1.0,
                    "attacker_attribute": "DEFENSE",
                }
            ],
        }
        with self.assertRaises(ConfigError):
            parse_config(
                {
                    "max_rounds": 1,
                    "skill_library": {"bad_probe": raw},
                    "teams": [
                        {"generals": [_general("甲", skills=["bad_probe"])]},
                        {"generals": [_general("乙", speed=10)]},
                    ],
                }
            )

    def test_unknown_damage_key_is_rejected(self) -> None:
        raw = {
            "id": "legacy_probe",
            "name": "死键探针",
            "type": "ACTIVE",
            "activation_chance": 1.0,
            "target": "SINGLE_RANDOM_ENEMY",
            "actions": [
                {
                    "type": "damage",
                    "damage_type": "WEAPON",
                    "coefficient": 1.0,
                    "output_scaling": {"attribute": "DEFENSE", "a": 1, "b": 1, "c": 1},
                }
            ],
        }
        with self.assertRaises(ConfigError) as ctx:
            parse_config(
                {
                    "max_rounds": 1,
                    "skill_library": {"legacy_probe": raw},
                    "teams": [
                        {"generals": [_general("甲", skills=["legacy_probe"])]},
                        {"generals": [_general("乙", speed=10)]},
                    ],
                }
            )
        self.assertIn("output_scaling", str(ctx.exception))

    def test_invalid_attacker_attribute_is_rejected(self) -> None:
        raw = {
            "id": "bad_attr",
            "name": "非法属性探针",
            "type": "ACTIVE",
            "activation_chance": 1.0,
            "target": "SINGLE_RANDOM_ENEMY",
            "actions": [
                {
                    "type": "damage",
                    "damage_type": "STRATEGY",
                    "coefficient": 1.0,
                    "attacker_attribute": "CHARISMA",
                }
            ],
        }
        with self.assertRaises(ConfigError):
            parse_config(
                {
                    "max_rounds": 1,
                    "skill_library": {"bad_attr": raw},
                    "teams": [
                        {"generals": [_general("甲", skills=["bad_attr"])]},
                        {"generals": [_general("乙", speed=10)]},
                    ],
                }
            )


if __name__ == "__main__":
    unittest.main()
