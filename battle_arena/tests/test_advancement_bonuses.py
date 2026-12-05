# -*- coding:utf-8 -*-
"""来源加成数组：进阶 / 典藏 / 动态对发动率、施加/触发概率、事件触发与幅度的加成。

统一写法：``activation_chance_bonus`` / ``chance_bonus`` / ``effect_chance_bonus`` /
``rate_bonus`` / ``trigger_chance_bonus`` 都是 ``{"source", "amount"}`` 对象数组；
ADVANCEMENT 按「amount × 进阶数」累计，COLLECTION / DYNAMIC 在武将激活
典藏 / 动态皮肤时各加一次 amount（与进阶数无关），同 source 多条逐条累加。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.action_specs import BonusSpec, TriggerSpec
from battle_arena.activation_rules import (
    ACTIVATION_CHANCE_BONUS_KEY,
    SKIN_FLAGS_KEY,
    effective_activation_chance,
)
from battle_arena.action_executor import ActionExecutor
from battle_arena.config import (
    AttributeScaling,
    ConfigError,
    parse_config,
    parse_skill_spec,
    parse_state_spec,
)
from battle_arena.skill_trigger_system import SkillTriggerSystem, TriggerBinding


def _config(
    *,
    advancement: int = 3,
    collection_skin: bool = False,
    dynamic_skin: bool = False,
) -> dict:
    return {
        "max_rounds": 1,
        "teams": [
            {
                "generals": [
                    {
                        "name": "甲",
                        "position": "COMMANDER",
                        "troops": 5000,
                        "attack": 100,
                        "defense": 250,
                        "speed": 100,
                        "intelligence": 100,
                        "advancement": advancement,
                        "collection_skin": collection_skin,
                        "dynamic_skin": dynamic_skin,
                        "inherent_skill": {
                            "id": "bonus_probe",
                            "type": "ACTIVE",
                            "activation_chance": 0.5,
                            "activation_chance_bonus": [
                                {"source": "ADVANCEMENT", "amount": 0.02},
                                {"source": "COLLECTION", "amount": 0.05},
                                {"source": "DYNAMIC", "amount": 0.03},
                            ],
                            "damage": {
                                "type": "WEAPON",
                                "coefficient": 1.0,
                            },
                        },
                    }
                ]
            },
            {
                "generals": [
                    {
                        "name": "乙",
                        "position": "COMMANDER",
                        "troops": 5000,
                        "attack": 100,
                        "defense": 100,
                        "speed": 100,
                        "intelligence": 100,
                    }
                ]
            },
        ],
    }


class AdvancementBonusTests(unittest.TestCase):
    def _battle(self, **kwargs):
        return build_battle(
            parse_config(_config(**kwargs)), seed=1
        )

    def _activation(self, battle) -> float:
        runtime = next(
            item
            for item in battle.context.skill_runtimes.values()
            if item.owner_id == "A1"
        )
        return effective_activation_chance(
            battle.context, battle.systems, runtime
        )

    def test_advancement_bonus_array_is_multiplied_by_stars(self) -> None:
        # 0.5 + 0.02 × 3 = 0.56；未激活典/动时另外两条贡献为 0。
        self.assertAlmostEqual(self._activation(self._battle()), 0.56)

    def test_collection_and_dynamic_apply_once_when_activated(self) -> None:
        # 0.5 + 0.02×3 + 0.05 + 0.03 = 0.64
        battle = self._battle(collection_skin=True, dynamic_skin=True)
        self.assertAlmostEqual(self._activation(battle), 0.64)

    def test_inactive_skin_flags_add_nothing(self) -> None:
        # 进阶 0、典/动未激活 → 只有基础发动率。
        self.assertAlmostEqual(
            self._activation(
                self._battle(advancement=0, collection_skin=False)
            ),
            0.5,
        )

    def test_skin_flags_are_recorded_in_metadata(self) -> None:
        battle = self._battle(collection_skin=True)
        self.assertEqual(
            battle.context.metadata[SKIN_FLAGS_KEY]["A1"],
            (True, False),
        )
        self.assertIn("bonus_probe", battle.context.metadata[ACTIVATION_CHANCE_BONUS_KEY])

    def test_activation_chance_bonus_amounts_are_customizable(self) -> None:
        spec = parse_skill_spec(
            {
                "id": "probe",
                "type": "ACTIVE",
                "activation_chance": 0.4,
                "activation_chance_bonus": [
                    {"source": "ADVANCEMENT", "amount": 0.03},
                    {"source": "COLLECTION", "amount": 0.07},
                ],
                "damage": {"type": "WEAPON", "coefficient": 1.0},
            },
            "$.skill",
        )
        self.assertEqual(
            [(item.source, item.amount) for item in spec.activation_chance_bonus],
            [("ADVANCEMENT", 0.03), ("COLLECTION", 0.07)],
        )

    def test_numeric_bonus_shorthand_is_rejected(self) -> None:
        with self.assertRaisesRegex(ConfigError, "对象数组"):
            parse_skill_spec(
                {
                    "id": "probe",
                    "type": "ACTIVE",
                    "activation_chance": 0.4,
                    "activation_chance_bonus": 0.02,
                },
                "$.skill",
            )

    def test_state_apply_and_effect_bonuses_are_added_after_scaling(self) -> None:
        # v4.81：统一执行路径——施加概率由执行器逐目标求值，
        # 生效概率在施加时冻结进状态生效闸门的实例表。
        from battle_arena.state_effect_gate import ARENA_EFFECT_CHANCES_KEY

        battle = self._battle()
        executor = ActionExecutor(battle.context, battle.systems)
        unit = battle.context.get_unit("A1")
        target = battle.context.get_unit("B1")

        apply_spec = parse_state_spec(
            {
                "state_id": "stun",
                "chance": 0.4,
                "chance_bonus": [{"source": "ADVANCEMENT", "amount": 0.02}],
                "expires_round": 2,
            },
            "$.state",
        )
        # 施加：0.4 × 1.0 + 0.02×3 = 0.46
        self.assertAlmostEqual(
            executor._state_apply_chance(apply_spec, unit, target), 0.46
        )

        effect_spec = parse_state_spec(
            {
                "state_id": "weakness",
                "chance": 1.0,
                "effect_chance": 0.6,
                "effect_chance_bonus": [
                    {"source": "ADVANCEMENT", "amount": 0.02}
                ],
                "effect_chance_scaling": {
                    "attribute": "DEFENSE", "a": 500, "b": 500
                },
                "expires_round": 2,
            },
            "$.state",
        )
        executor.execute(
            [effect_spec], actor=unit, source_skill_id="bonus_probe"
        )
        values = [
            chance
            for chance in (
                battle.context.metadata.get(ARENA_EFFECT_CHANCES_KEY) or {}
            ).values()
        ]
        # 触发：0.6 × 1.5(统率缩放) + 0.02×3 = 0.96
        self.assertEqual(values, [0.96])

    def test_skin_bonus_applies_only_when_flag_set(self) -> None:
        # v4.81：施加概率由执行器逐目标求值（_state_apply_chance）。
        battle = self._battle()
        executor = ActionExecutor(battle.context, battle.systems)
        unit = battle.context.get_unit("A1")
        target = battle.context.get_unit("B1")
        spec = parse_state_spec(
            {
                "state_id": "stun",
                "chance": 0.4,
                "bonus": [
                    {"source": "COLLECTION", "amount": 0.05},
                    {"source": "DYNAMIC", "amount": 0.03},
                ],
                "expires_round": 2,
            },
            "$.state",
        )
        # 默认未激活 → 无加成。
        self.assertAlmostEqual(
            executor._state_apply_chance(spec, unit, target), 0.4
        )
        # 激活典藏 → 只加 COLLECTION 条目。
        battle.context.metadata[SKIN_FLAGS_KEY]["A1"] = (True, False)
        self.assertAlmostEqual(
            executor._state_apply_chance(spec, unit, target), 0.45
        )
        # 双激活 → 两条相加。
        battle.context.metadata[SKIN_FLAGS_KEY]["A1"] = (True, True)
        self.assertAlmostEqual(
            executor._state_apply_chance(spec, unit, target), 0.48
        )

    def test_trigger_chance_bonus_is_added_after_scaling(self) -> None:
        battle = self._battle()
        trigger = TriggerSpec(
            event="NORMAL_ATTACK_AFTER",
            chance=0.6,
            trigger_chance_bonus=(
                BonusSpec(source="ADVANCEMENT", amount=0.02),
            ),
            chance_scaling=AttributeScaling(
                attribute="DEFENSE", a=500, b=500
            ),
        )
        binding = TriggerBinding("A1", "bonus_probe", None, trigger, 0)
        system = SkillTriggerSystem(battle.context, battle.systems)
        # 0.6 × 1.5 + 0.02×3 = 0.96
        self.assertAlmostEqual(
            system._chance(binding, battle.context.get_unit("A1")),
            0.96,
        )

    def test_rate_bonus_only_applies_to_real_damage_modifier_states(self) -> None:
        # v4.81：幅度加成在动作执行器施加时求值——从 STATE_APPLIED 读参数。
        from sgs_v2.battle_core.events import EventType

        def applied_rate(battle, state_id) -> float:
            executor = ActionExecutor(battle.context, battle.systems)
            unit = battle.context.get_unit("A1")
            spec = parse_state_spec(
                {
                    "state_id": state_id,
                    "rate": 0.3,
                    "rate_bonus": [{"source": "ADVANCEMENT", "amount": 0.02}],
                    "expires_round": 2,
                },
                "$.state",
            )
            applied = []
            battle.context.event_bus.subscribe(
                EventType.STATE_APPLIED,
                lambda e: applied.append(e) if e.payload.get("state_id") == state_id else None,
            )
            executor.execute(
                [spec], actor=unit, source_skill_id="bonus_probe",
                forced_targets=[battle.context.get_unit("A1")],
            )
            params = applied[0].payload.get("runtime_params")
            rate = (params.get("rate") if isinstance(params, dict)
                    else getattr(params, "rate"))
            return float(rate)

        battle = self._battle()
        # 增减伤类：0.3 + 0.02×3 = 0.36
        self.assertAlmostEqual(
            applied_rate(battle, "arena_incoming_down"), 0.36
        )
        # 发动率类不吃幅度加成：0.3
        self.assertAlmostEqual(
            applied_rate(battle, "arena_activation_up"), 0.3
        )

    def test_state_action_supports_collection_and_dynamic_sources(self) -> None:
        battle = self._battle(collection_skin=True)
        executor = ActionExecutor(battle.context, battle.systems)
        spec = parse_state_spec(
            {
                "state_id": "stun",
                "chance": 0.3,
                "bonus": [
                    {"source": "COLLECTION", "amount": 0.1},
                    {"source": "DYNAMIC", "amount": 0.2},
                ],
            },
            "$.state",
        )
        actor = battle.context.get_unit("A1")
        target = battle.context.get_unit("B1")
        # 0.3 + 0.1(典藏激活) = 0.4；动态未激活不加。
        self.assertAlmostEqual(
            executor._state_apply_chance(spec, actor, target),
            0.4,
        )


if __name__ == "__main__":
    unittest.main()
