# -*- coding:utf-8 -*-
"""治疗触发时机（UNIT_HEALED）、溢出治疗量统计与 max_fires_per_round。"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import (
    AttributeScaling,
    ConfigError,
    parse_config,
    parse_damage_spec,
)
from battle_arena.action_specs import BonusSpec, TriggerSpec
from battle_arena.activation_rules import SKIN_FLAGS_KEY
from battle_arena.meters import METERS_KEY
from battle_arena.web_data import run_web_battle
from sgs_v2.battle_core.events import EventType
from battle_arena.skill_trigger_system import TriggerBinding


def _collect_state_applied(battle) -> list[tuple[str, str]]:
    """订阅 STATE_APPLIED，收集 (state_id, owner_id) 应用记录。"""

    applied: list[tuple[str, str]] = []

    def _on_state(event) -> None:
        payload = event.payload or {}
        applied.append(
            (payload.get("state_id"), payload.get("owner_id"))
        )

    battle.context.event_bus.subscribe(EventType.STATE_APPLIED, _on_state)
    return applied


def _config(*, probe_triggers, heal_actions, max_rounds=1) -> dict:
    return {
        "max_rounds": max_rounds,
        "teams": [
            {
                "generals": [
                    {
                        "name": "甲",
                        "position": "COMMANDER",
                        "troops": 10000,
                        "attack": 100,
                        "defense": 100,
                        "speed": 100,
                        "intelligence": 100,
                        "inherent_skill": {
                            "id": "heal_probe",
                            "type": "PASSIVE",
                            "triggers": probe_triggers,
                        },
                        "carried_skills": [
                            {
                                "id": "heal_action",
                                "type": "ACTIVE",
                                "activation_chance": 1.0,
                                "target": "SELF",
                                "actions": heal_actions,
                            }
                        ],
                        "star": 3,
                        "advancement": 0,
                    },
                    {
                        "name": "乙",
                        "position": "DEPUTY_1",
                        "troops": 10000,
                        "attack": 80,
                        "defense": 80,
                        "speed": 80,
                        "intelligence": 80,
                    },
                ]
            },
            {
                "generals": [
                    {
                        "name": "丙",
                        "position": "COMMANDER",
                        "troops": 10000,
                        "attack": 90,
                        "defense": 90,
                        "speed": 90,
                        "intelligence": 90,
                    }
                ]
            },
        ],
    }


def _battle(*, probe_triggers, heal_actions, max_rounds=1):
    return build_battle(
        parse_config(
            _config(
                probe_triggers=probe_triggers,
                heal_actions=heal_actions,
                max_rounds=max_rounds,
            )
        ),
        seed=3,
    )


class HealOverflowTests(unittest.TestCase):
    def test_overflow_accumulates_on_wasted_heal(self) -> None:
        # 甲满血治疗自己：actual=0，治疗全部溢出（引擎不发布
        # TROOPS_RECOVERED 的场景，观察器必须仍记录）。
        battle = _battle(
            probe_triggers=[
                {
                    "event": "UNIT_HEALED",
                    "chance": 1.0,
                    "conditions": {"subject_side": "SELF"},
                    "actions": [],
                }
            ],
            heal_actions=[
                {"type": "recovery", "heal_coefficient": 5.0, "attribute": "INTELLIGENCE"}
            ],
        )
        battle.run()
        meters = battle.context.metadata.get(METERS_KEY) or {}
        accumulators = meters.get("heal_overflow") or {}
        self.assertGreater(accumulators.get("A1", 0), 0)

    def test_unit_healed_subject_filters(self) -> None:
        # 一段施放同时治疗自己与友军：SELF 分支只对自身受疗生效，
        # ALLY 分支只对友军受疗生效（各 1 次）。战斗结束时状态会被
        # 清理，因此以 STATE_APPLIED 事件计数为准。
        battle = _battle(
            probe_triggers=[
                {
                    "event": "UNIT_HEALED",
                    "chance": 1.0,
                    "conditions": {"subject_side": "SELF"},
                    "actions": [
                        {"type": "state", "state_id": "vigilance",
                         "target": "SELF", "duration": 99,
                         "stack_mode": "instance", "removable": False},
                    ],
                },
                {
                    "event": "UNIT_HEALED",
                    "chance": 1.0,
                    "conditions": {"subject_side": "ALLY"},
                    "actions": [
                        {"type": "state", "state_id": "insight",
                         "target": "SELF", "duration": 99,
                         "stack_mode": "instance", "removable": False},
                    ],
                },
            ],
            heal_actions=[
                {"type": "recovery", "heal_coefficient": 5.0, "attribute": "INTELLIGENCE"},
                {"type": "recovery", "heal_coefficient": 5.0, "attribute": "INTELLIGENCE",
                 "target": "SINGLE_RANDOM_ALLY"},
            ],
        )
        applied = _collect_state_applied(battle)
        battle.run()
        self.assertEqual(applied.count(("vigilance", "A1")), 1)
        self.assertEqual(applied.count(("insight", "A1")), 1)

    def test_max_fires_per_round_caps_triggers(self) -> None:
        # 一次施放连续治疗 3 次；每回合上限 2 → 只有 2 次触发。
        battle = _battle(
            probe_triggers=[
                {
                    "event": "UNIT_HEALED",
                    "chance": 1.0,
                    "max_fires_per_round": 2,
                    "conditions": {"subject_side": "SELF"},
                    "actions": [
                        {"type": "state", "state_id": "insight",
                         "target": "SELF", "duration": 99,
                         "stack_mode": "instance", "removable": False},
                    ],
                }
            ],
            heal_actions=[
                {"type": "repeat", "min": 3, "max": 3, "actions": [
                    {"type": "group", "target": "SELF", "actions": [
                        {"type": "recovery", "heal_coefficient": 5.0,
                         "attribute": "INTELLIGENCE"},
                    ]},
                ]},
            ],
        )
        applied = _collect_state_applied(battle)
        battle.run()
        self.assertEqual(applied.count(("insight", "A1")), 2)


class CoefficientBonusConsumptionTests(unittest.TestCase):
    """v4.59：consume 触发后账本推进到触发前读数；累计量只增不减。"""

    def _probe(self, *, consume: bool) -> dict:
        return [
            {
                "event": "UNIT_HEALED",
                "chance": 1.0,
                "conditions": {"subject_side": "SELF"},
                "actions": [
                    {"type": "damage", "damage_type": "STRATEGY",
                     "coefficient": 0.5, "target": "SINGLE_RANDOM_ENEMY",
                     "coefficient_bonus": {
                         "meter": "heal_overflow",
                         "per_unit": 0.0,
                         "consume": consume,
                     }},
                ],
            }
        ]

    def test_consume_advances_ledger(self) -> None:
        battle = _battle(
            probe_triggers=self._probe(consume=True),
            heal_actions=[
                {"type": "recovery", "heal_coefficient": 5.0, "attribute": "INTELLIGENCE"}
            ],
        )
        battle.context.metadata["arena_meters"] = {
            "heal_overflow": {"A1": 777.0}
        }
        battle.context.metadata["arena_bonus_progress"] = {}
        battle.run()
        meters = battle.context.metadata.get(METERS_KEY) or {}
        overflow = (meters.get("heal_overflow") or {}).get("A1", 0)
        self.assertGreaterEqual(overflow, 777, "累计量只增不减")
        progress = battle.context.metadata.get("arena_bonus_progress") or {}
        self.assertTrue(
            any(key.startswith("A1|") for key in progress),
            "触发后应推进本动作的进度账本",
        )

    def test_without_consume_meter_is_kept(self) -> None:
        battle = _battle(
            probe_triggers=self._probe(consume=False),
            heal_actions=[
                {"type": "recovery", "heal_coefficient": 5.0, "attribute": "INTELLIGENCE"}
            ],
        )
        battle.context.metadata["arena_meters"] = {
            "heal_overflow": {"A1": 777.0}
        }
        battle.run()
        meters = battle.context.metadata.get(METERS_KEY) or {}
        overflow = (meters.get("heal_overflow") or {}).get("A1", 0)
        self.assertGreaterEqual(overflow, 777)
        progress = battle.context.metadata.get("arena_bonus_progress") or {}
        self.assertEqual(progress, {}, "未写 consume 不推进账本")

    def test_coefficient_bonus_parsing(self) -> None:
        spec = parse_damage_spec(
            {
                "type": "STRATEGY",
                "coefficient": 0.68,
                "coefficient_bonus": {
                    "meter": "heal_overflow",
                    "per_unit": 0.001,
                    "cap": 2.0,
                    "consume": True,
                },
            },
            "$.damage",
        )
        self.assertIsNotNone(spec.coefficient_bonus)
        self.assertEqual(spec.coefficient_bonus.meter, "heal_overflow")
        self.assertEqual(spec.coefficient_bonus.per_unit, 0.001)
        self.assertEqual(spec.coefficient_bonus.cap, 2.0)
        self.assertTrue(spec.coefficient_bonus.consume)

        with self.assertRaises(ConfigError):
            parse_damage_spec(
                {
                    "type": "STRATEGY",
                    "coefficient_bonus": {"per_unit": -0.1, "meter": "heal_overflow"},
                },
                "$.damage",
            )


class LiYueChanceScalingTests(unittest.TestCase):
    """双属性概率连乘与进阶/典藏/动态加成（离月影响公式）。"""

    def _battle(self) -> object:
        config = {
            "max_rounds": 1,
            "teams": [
                {
                    "generals": [
                        {
                            "name": "甲",
                            "position": "COMMANDER",
                            "troops": 10000,
                            "attack": 100,
                            "defense": 100,
                            "speed": 100,
                            "intelligence": 100,
                            "charisma": 200,
                            "advancement": 3,
                            "collection_skin": True,
                            "dynamic_skin": True,
                        }
                    ]
                },
                {
                    "generals": [
                        {
                            "name": "乙",
                            "position": "COMMANDER",
                            "troops": 10000,
                            "attack": 90,
                            "defense": 90,
                            "speed": 90,
                            "intelligence": 90,
                        }
                    ]
                },
            ],
        }
        return build_battle(parse_config(config), seed=1)

    def test_dual_attribute_scaling_sums(self) -> None:
        battle = self._battle()
        trigger = TriggerSpec(
            event="UNIT_HEALED",
            chance=0.4,
            chance_scaling=(
                AttributeScaling("INTELLIGENCE", 1853, 1853, 1),
                AttributeScaling("CHARISMA", 2000, 2000, 1),
            ),
        )
        binding = TriggerBinding("A1", "heal_probe", None, trigger, 0)
        system = battle.systems.skill_trigger_system
        # 甲：智力 100、魅力 200；多属性影响因子相加（用户口径）：
        # factor = (100+1853)/1853 + (200+2000)/2000 ≈ 1.05397 + 1.1
        self.assertAlmostEqual(
            system._chance(binding, battle.context.get_unit("A1")),
            0.4 * (1953 / 1853 + 2200 / 2000),
        )

    def test_trigger_bonuses_add_after_scaling(self) -> None:
        battle = self._battle()
        self.assertEqual(
            battle.context.metadata[SKIN_FLAGS_KEY]["A1"],
            (True, True),
        )
        trigger = TriggerSpec(
            event="UNIT_HEALED",
            chance=0.4,
            chance_scaling=(
                AttributeScaling("INTELLIGENCE", 1853, 1853, 1),
                AttributeScaling("CHARISMA", 2000, 2000, 1),
            ),
            trigger_chance_bonus=(
                BonusSpec(source="ADVANCEMENT", amount=0.02),
                BonusSpec(source="COLLECTION", amount=0.05),
                BonusSpec(source="DYNAMIC", amount=0.03),
            ),
            chance_cap=0.95,
        )
        binding = TriggerBinding("A1", "heal_probe", None, trigger, 0)
        system = battle.systems.skill_trigger_system
        base = 0.4 * (1953 / 1853 + 2200 / 2000)
        # 进阶 3 × 0.02 + 典藏 0.05 + 动态 0.03 = 0.14；
        # base + 0.14 = 1.0016 → 被 chance_cap 0.95 封顶。
        self.assertAlmostEqual(
            system._chance(binding, battle.context.get_unit("A1")),
            0.95,
        )

    def test_chance_scaling_array_parses(self) -> None:
        from battle_arena.config import parse_skill_spec

        spec = parse_skill_spec(
            {
                "id": "probe",
                "type": "PASSIVE",
                "triggers": [
                    {
                        "event": "ROUND_START",
                        "chance": 0.5,
                        "chance_scaling": [
                            {"attribute": "INTELLIGENCE",
                             "a": 1853, "b": 1853, "c": 1},
                            {"attribute": "CHARISMA",
                             "a": 2000, "b": 2000, "c": 1},
                        ],
                        "actions": [{"type": "damage",
                                     "damage_type": "STRATEGY",
                                     "coefficient": 1.0,
                                     "target": "SINGLE_RANDOM_ENEMY"}],
                    }
                ],
            },
            "$.skill",
        )
        scalings = spec.triggers[0].chance_scaling
        # v4.72：裸数组解析为 ScalingGroup（缺省相加）——不再是 tuple。
        from battle_arena.config import ScalingGroup
        self.assertIsInstance(scalings, ScalingGroup)
        self.assertEqual(scalings.combine, "add", "裸数组缺省相加")
        self.assertEqual(len(scalings.factors), 2)
        self.assertEqual(scalings.factors[0].attribute, "INTELLIGENCE")
        self.assertEqual(scalings.factors[1].attribute, "CHARISMA")


class LiYueIntegrationTests(unittest.TestCase):
    def test_li_yue_runs_with_new_triggers(self) -> None:
        result = run_web_battle(
            {
                "seed": 7,
                "max_rounds": 8,
                "teams": [
                    {
                        "generals": [
                            {"uid": "sp_diao_chan", "troops": 8000},
                            # v4.91：显式清空携带——活数据里刘备/关羽可能被
                            # 用户在网页端配置携带战法（如勠力同心），与貂蝉
                            # 同队同名会被拒（同队同名战法校验）。
                            {"uid": "liu_bei", "troops": 8000,
                             "carried_skill_uids": []},
                            {"uid": "guan_yu", "troops": 8000,
                             "carried_skill_uids": []},
                        ]
                    },
                    {
                        "generals": [
                            {"uid": "cao_cao", "troops": 8000,
                             "carried_skill_uids": []},
                            {"uid": "si_ma_yi", "troops": 8000,
                             "carried_skill_uids": []},
                            {"uid": "sp_zhou_yu", "troops": 8000,
                             "carried_skill_uids": []},
                        ]
                    },
                ],
            }
        )
        self.assertTrue(result["ok"])
        # 貂蝉的第三段在 3 回合后每次行动结束重置自身溢出累计。
        battle_metadata = result["result"]["stats"]
        self.assertTrue(battle_metadata)


if __name__ == "__main__":
    unittest.main()
