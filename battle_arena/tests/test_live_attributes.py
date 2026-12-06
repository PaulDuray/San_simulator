# -*- coding: utf-8 -*-
"""实时属性口径回归（v4.58，2026-11-28 用户规则）。

- 计算伤害、概率、治疗、选人、比较等数值一律用含属性增减状态的实际值；
- 只有"属性增减/偷取状态的增减数值"用不含状态修正的基础值。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config
from battle_arena.scaling import (
    unit_attribute_value,
    unit_base_attribute_value,
)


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


def _flat_buff(attribute: str, amount: float, skill_id: str) -> dict:
    return {
        "id": skill_id,
        "name": f"{attribute}增益",
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {
                "event": "PRE_BATTLE_SKILL",
                "chance": 1.0,
                "actions": [
                    {
                        "type": "attribute",
                        "attribute": attribute,
                        "mode": "flat",
                        "amount": amount,
                        "duration": 99,
                        "removable": False,
                    }
                ],
            }
        ],
    }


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


class LiveAttributeReadTests(unittest.TestCase):
    def test_unit_attribute_value_reads_live_and_base_helper_reads_base(self) -> None:
        probe = {
            "id": "noop",
            "name": "空探针",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "ROUND_START",
                    "chance": 0.0,
                    "actions": [
                        {
                            "type": "damage",
                            "damage_type": "ATTRIBUTELESS",
                            "coefficient": 0.0,
                            "target": "SELF",
                        }
                    ],
                }
            ],
        }
        buff = _flat_buff("intelligence", 500, "int_buff")
        library = {"noop": probe, "int_buff": buff}
        config = parse_config(
            {
                "max_rounds": 2,
                "seed": 1,
                "skill_library": library,
                "teams": [
                    {"generals": [_general("甲", intelligence=100, skills=["noop", "int_buff"])]},
                    {"generals": [_general("乙", speed=10)]},
                ],
            }
        )
        battle = build_battle(config, seed=1)
        context = battle.context
        system = context.metadata.get("arena_attribute_system")
        self.assertIsNotNone(system, "builder 应登记属性系统")
        sampled = {}

        def _sample(event) -> None:
            # 战斗中采样（战斗结束会清场）：实时 600 / 基础 100。
            unit = context.units["A1"]
            sampled["live"] = unit_attribute_value(context, unit, "INTELLIGENCE")
            sampled["base"] = unit_base_attribute_value(
                context, unit, "INTELLIGENCE"
            )

        from sgs_v2.battle_core.events import EventType

        context.event_bus.subscribe(EventType.ACTION_ORDER_DECIDED, _sample)
        battle.run()
        self.assertEqual(sampled.get("live"), 600.0, "实时智力应含 +500")
        self.assertEqual(sampled.get("base"), 100.0, "基础智力不含状态")

    def test_damage_scaling_uses_live_intelligence(self) -> None:
        # scaling INTELLIGENCE a=b=100：倍率 = 智力/100。挂 +500 智力后
        # 系数应从 1.0 变 6.0。
        probe = {
            "id": "scale_probe",
            "name": "缩放探针",
            "type": "ACTIVE",
            "activation_chance": 1.0,
            "cooldown_rounds": 0,
            "target": "SINGLE_RANDOM_ENEMY",
            "actions": [
                {
                    "type": "damage",
                    "damage_type": "STRATEGY",
                    "coefficient": 0.1,
                    "scaling": {"attribute": "INTELLIGENCE", "a": 0, "b": 100, "c": 1},
                }
            ],
        }
        buff = _flat_buff("intelligence", 500, "int_buff")
        library = {"scale_probe": probe, "int_buff": buff}

        def coefficient(with_buff: bool) -> float:
            skills = ["scale_probe", "int_buff"] if with_buff else ["scale_probe"]
            battle = _run(
                [_general("甲", intelligence=100, skills=skills)],
                [_general("乙", speed=10, intelligence=10)],
                library,
            )
            payloads = [
                event.payload
                for event in battle.context.event_bus.history
                if event.event_type.name == "DAMAGE_DEALT"
                and (event.payload or {}).get("source_skill_id") == "scale_probe"
            ]
            self.assertTrue(payloads)
            return float(payloads[0]["coefficient"])

        self.assertAlmostEqual(coefficient(False), 0.1, places=6)
        self.assertAlmostEqual(coefficient(True), 0.6, places=6)

    def test_healing_uses_live_intelligence(self) -> None:
        heal = {
            "id": "heal_probe",
            "name": "治疗探针",
            "type": "ACTIVE",
            "activation_chance": 1.0,
            "cooldown_rounds": 0,
            "target": "SELF",
            "actions": [
                {
                    "type": "recovery",
                    "attribute": "INTELLIGENCE",
                    "heal_coefficient": 1.0,
                }
            ],
        }
        damage_stub = {
            "id": "chip",
            "name": "磨血",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "ROUND_START",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "damage",
                            "damage_type": "ATTRIBUTELESS",
                            "coefficient": 0.5,
                            "target": "SELF",
                        }
                    ],
                }
            ],
        }
        buff = _flat_buff("intelligence", 500, "int_buff")
        library = {"heal_probe": heal, "chip": damage_stub, "int_buff": buff}

        def healed(with_buff: bool) -> int:
            skills = ["heal_probe", "int_buff"] if with_buff else ["heal_probe"]
            general = _general(
                "甲", intelligence=100, skills=skills, troops=10000
            )
            general["inherent_skill"] = "chip"
            battle = _run(
                [general],
                [_general("乙", speed=10)],
                library,
                max_rounds=2,
            )
            recoveries = [
                event.payload
                for event in battle.context.event_bus.history
                if event.event_type.name == "TROOPS_RECOVERED"
                and (event.payload or {}).get("source_skill_id") == "heal_probe"
            ]
            self.assertTrue(recoveries)
            # 名义治疗量 = (兵力回复 + 实时智力) × 回复系数——影响属性值
            # 是加法项：实时智力 +500 → 名义量增加约 500。
            return int(recoveries[-1]["requested_recovery"])

        without = healed(False)
        with_buff_value = healed(True)
        self.assertAlmostEqual(with_buff_value - without, 500.0, delta=30)

    def test_target_selection_uses_live_intelligence(self) -> None:
        # 敌军两人：乙智力 300、丙智力 100。给丙（敌方智力最低者）挂
        # +500 智力后，SINGLE_HIGHEST_INTELLIGENCE_ENEMY 应从乙改为丙。
        nuke = {
            "id": "nuke",
            "name": "轰炸",
            "type": "ACTIVE",
            "activation_chance": 1.0,
            "cooldown_rounds": 0,
            "target": "SINGLE_HIGHEST_INTELLIGENCE_ENEMY",
            "actions": [
                {
                    "type": "damage",
                    "damage_type": "STRATEGY",
                    "coefficient": 0.1,
                    "target": "SINGLE_HIGHEST_INTELLIGENCE_ENEMY",
                }
            ],
        }
        enemy_buff = {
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
                            "amount": 500,
                            "target": "SINGLE_LOWEST_INTELLIGENCE_ENEMY",
                            "duration": 99,
                            "removable": False,
                        }
                    ],
                }
            ],
        }
        library = {"nuke": nuke, "int_buff": enemy_buff}

        def target(with_buff: bool) -> str:
            skills = ["nuke"] + (["int_buff"] if with_buff else [])
            battle = _run(
                [_general("甲", speed=300, skills=skills)],
                [
                    _general("乙", speed=50, intelligence=300),
                    _general("丙", speed=40, intelligence=100, position="DEPUTY_1"),
                ],
                library,
            )
            payloads = [
                event
                for event in battle.context.event_bus.history
                if event.event_type.name == "DAMAGE_DEALT"
                and (event.payload or {}).get("source_skill_id") == "nuke"
            ]
            self.assertTrue(payloads)
            return payloads[0].target_id

        self.assertEqual(target(False), "B1")
        self.assertEqual(target(True), "B2", "实时智力反超后应改选丙")


class BaseValueRuleTests(unittest.TestCase):
    def test_attribute_reduction_amount_uses_base_value(self) -> None:
        # v4.87 口径 7：属性增减数值缩放一律读施加者实时属性（基础值例外
        # 取消，滚雪球 = "施加时定死"哲学）。percent -10% × scaling(智力/100)，
        # 攻击者带 +500 智力状态 → 实时 600、因子 6 → 目标实时 100 × -60%
        # = -60。
        debuff = {
            "id": "debuff_probe",
            "name": "减智探针",
            "type": "ACTIVE",
            "activation_chance": 1.0,
            "cooldown_rounds": 0,
            "target": "SINGLE_RANDOM_ENEMY",
            "actions": [
                {
                    "type": "attribute",
                    "attribute": "intelligence",
                    "mode": "percent",
                    "amount": -0.1,
                    "target": "SINGLE_RANDOM_ENEMY",
                    "scaling": {"attribute": "INTELLIGENCE", "a": 0, "b": 100, "c": 1},
                    "duration": 2,
                    "removable": True,
                }
            ],
        }
        buff = _flat_buff("intelligence", 500, "int_buff")
        library = {"debuff_probe": debuff, "int_buff": buff}
        battle = _run(
            [_general("甲", intelligence=100, skills=["debuff_probe", "int_buff"])],
            [_general("乙", intelligence=100, speed=10)],
            library,
        )
        applied = [
            event.payload
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and (event.payload or {}).get("state_id") == "runtime_attribute_bonus"
            and (event.payload or {}).get("source_skill_id") == "debuff_probe"
        ]
        self.assertTrue(applied, "应施加属性降低")
        changes = applied[0].get("attribute_changes") or {}
        deltas = [
            item.get("delta")
            for item in changes.get("changes") or ()
            if item.get("attribute") == "intelligence"
        ]
        self.assertTrue(deltas)
        # 实时 600 × -10% = -60（v4.87 前旧口径读基础 100 → -10）。
        self.assertAlmostEqual(deltas[0], -60.0, places=6)


if __name__ == "__main__":
    unittest.main()
