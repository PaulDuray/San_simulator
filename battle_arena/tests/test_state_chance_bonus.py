# -*- coding:utf-8 -*-
"""状态施加概率的 ``bonus`` 数组：解析、进阶、目标状态与逐目标判定。"""

from __future__ import annotations

import json
import unittest
from dataclasses import replace
from pathlib import Path

from battle_arena import build_battle
from battle_arena.action_specs import BonusSpec
from battle_arena.config import (
    ConfigError,
    StateSpec,
    parse_skill_spec,
    parse_state_spec,
)
from battle_arena.custom_skills import CustomSkillError, build_skill_plan
from sgs_v2.battle_core.stage10_state_params import ContinuousDamageStateParams
from sgs_v2.battle_core.state_instance import StateInstance


def _general(name, position, *, advancement=0, speed=100):
    return {
        "name": name,
        "position": position,
        "troops": 5000,
        "attack": 100,
        "defense": 100,
        "speed": speed,
        "intelligence": 100,
        "advancement": advancement,
    }


def _battle(*, advancement=0, ally_count=1, enemy_count=2):
    ally_positions = ("COMMANDER", "DEPUTY_1", "DEPUTY_2")[:ally_count]
    enemy_positions = ("COMMANDER", "DEPUTY_1", "DEPUTY_2")[:enemy_count]
    raw = {
        "max_rounds": 1,
        "teams": [
            {
                "team_id": "A",
                "generals": [
                    _general(
                        f"甲{index}",
                        position,
                        advancement=advancement if position == "COMMANDER" else 0,
                    )
                    for index, position in enumerate(ally_positions)
                ],
            },
            {
                "team_id": "B",
                "generals": [
                    _general(f"乙{index}", position)
                    for index, position in enumerate(enemy_positions)
                ],
            },
        ],
    }
    return build_battle(raw, seed=1)


def _apply_state(battle, target_id, state_id, times=1):
    actor = battle.context.get_unit("A1")
    target = battle.context.get_unit(target_id)
    spec = StateSpec(
        state_id,
        expires_round=3,
        continuous_damage_coefficient=0.1,
        chance=1.0,
        stack_mode="instance",
    )
    for _ in range(times):
        battle.systems.action_executor.execute(
            [spec],
            actor=actor,
            source_skill_id="state_probe",
            forced_targets=[target],
        )


def _add_state_layers(battle, target_id, state_id, layers):
    """直接写入多个状态实例，模拟引擎允许同状态多层的场景。"""

    for index in range(layers):
        battle.context.states.add(
            StateInstance(
                instance_id=f"probe_{state_id}_{index}",
                state_id=state_id,
                owner_id=target_id,
                source_id="A1",
                source_skill_id="state_probe",
                applied_round=1,
                applied_phase="ROUND_START",
                runtime_params=ContinuousDamageStateParams(),
            )
        )


def _bonus_spec(*entries):
    return StateSpec(
        "stun",
        chance=0.3,
        expires_round=1,
        bonus=tuple(entries),
    )


class WuLeiSkillIntegrationTests(unittest.TestCase):
    def test_wu_lei_hong_ding_makes_five_independent_hits(self) -> None:
        data_path = Path(__file__).resolve().parents[1] / "data" / "skills.json"
        skill = json.loads(data_path.read_text(encoding="utf-8"))[
            "skill_library"
        ]["wu_lei_hong_ding"]
        skill = {
            **skill,
            "id": "wu_lei_hong_ding",
            "activation_chance": 1.0,
        }
        raw = {
            "max_rounds": 3,
            "teams": [
                {
                    "team_id": "A",
                    "generals": [
                        {
                            **_general("甲", "COMMANDER"),
                            "speed": 300,
                            "intelligence": 200,
                            "inherent_skill": skill,
                            "carried_skills": [],
                        }
                    ],
                },
                {
                    "team_id": "B",
                    "generals": [
                        {
                            **_general(f"乙{index}", position),
                            "troops": 10000,
                            "defense": 300,
                        }
                        for index, position in enumerate(
                            ("COMMANDER", "DEPUTY_1", "DEPUTY_2")
                        )
                    ],
                },
            ],
        }
        battle = build_battle(raw, seed=3)
        battle.run()
        hits = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "DAMAGE_DEALT"
            and event.payload.get("source_skill_id") == "wu_lei_hong_ding"
        ]
        self.assertEqual(len(hits), 5)


class StateBonusParsingTests(unittest.TestCase):
    def test_bonus_is_an_object_array(self) -> None:
        spec = parse_state_spec(
            {
                "state_id": "stun",
                "chance": 0.3,
                "bonus": [
                    {"source": "ADVANCEMENT", "amount": 0.02},
                    {
                        "source": "TARGET_STATE",
                        "state_id": "sandstorm",
                        "amount": 0.2,
                        "owner_position": "COMMANDER",
                        "stack_mode": "PER_STACK",
                    },
                ],
            },
            "$.state",
        )
        self.assertEqual(
            [(item.source, item.amount) for item in spec.bonus],
            [("ADVANCEMENT", 0.02), ("TARGET_STATE", 0.2)],
        )
        self.assertEqual(spec.bonus[1].state_id, "sandstorm")
        self.assertEqual(spec.bonus[1].owner_position, "COMMANDER")
        self.assertEqual(spec.bonus[1].stack_mode, "PER_STACK")

    def test_star_is_not_an_advancement_alias(self) -> None:
        with self.assertRaises(ConfigError) as caught:
            parse_state_spec(
                {
                    "state_id": "stun",
                    "bonus": [{"source": "STAR", "amount": 0.02}],
                },
                "$.state",
            )
        self.assertIn("ADVANCEMENT", str(caught.exception))

    def test_string_shorthand_and_level_source_are_rejected(self) -> None:
        with self.assertRaises(ConfigError):
            parse_state_spec(
                {
                    "state_id": "stun",
                    "bonus": ["ADVANCEMENT:0.02"],
                },
                "$.state",
            )
        with self.assertRaises(ConfigError):
            parse_state_spec(
                {
                    "state_id": "stun",
                    "bonus": [{"source": "LEVEL", "amount": 0.02}],
                },
                "$.state",
            )

    def test_numeric_bonus_is_rejected_everywhere(self) -> None:
        # 2026-11 起所有 bonus 字段只接受对象数组，数值写法（含旧的
        # critical / strategy_critical 静默忽略）一律报错。
        with self.assertRaises(ConfigError):
            parse_state_spec(
                {"state_id": "critical", "chance": 1.0, "bonus": 1.0},
                "$.state",
            )

    def test_target_state_requires_state_id(self) -> None:
        with self.assertRaises(ConfigError):
            parse_state_spec(
                {
                    "state_id": "stun",
                    "bonus": [{"source": "TARGET_STATE", "amount": 0.2}],
                },
                "$.state",
            )

    def test_state_ids_any_of_adds_once(self) -> None:
        spec = parse_state_spec(
            {
                "state_id": "stun",
                "chance": 0.3,
                "bonus": [
                    {
                        "source": "TARGET_STATE",
                        "state_ids": ["flood", "sandstorm"],
                        "amount": 0.2,
                    }
                ],
            },
            "$.state",
        )
        self.assertEqual(spec.bonus[0].state_ids, ("flood", "sandstorm"))
        battle = _battle()
        _apply_state(battle, "B1", "flood")
        _apply_state(battle, "B1", "sandstorm")
        actor = battle.context.get_unit("A1")
        target = battle.context.get_unit("B1")
        self.assertAlmostEqual(
            battle.systems.action_executor._state_apply_chance(
                spec, actor, target
            ),
            0.5,
            msg="同时持有水攻与沙暴也只加一次 20%（任一口径）",
        )

    def test_state_ids_single_state_matches(self) -> None:
        spec = parse_state_spec(
            {
                "state_id": "stun",
                "chance": 0.3,
                "bonus": [
                    {
                        "source": "TARGET_STATE",
                        "state_ids": ["flood", "sandstorm"],
                        "amount": 0.2,
                    }
                ],
            },
            "$.state",
        )
        battle = _battle()
        _apply_state(battle, "B1", "flood")
        actor = battle.context.get_unit("A1")
        target = battle.context.get_unit("B1")
        self.assertAlmostEqual(
            battle.systems.action_executor._state_apply_chance(
                spec, actor, target
            ),
            0.5,
        )

    def test_state_ids_per_stack_sums_across_states(self) -> None:
        spec = parse_state_spec(
            {
                "state_id": "stun",
                "chance": 0.3,
                "bonus": [
                    {
                        "source": "TARGET_STATE",
                        "state_ids": ["flood", "sandstorm"],
                        "amount": 0.2,
                        "stack_mode": "PER_STACK",
                    }
                ],
            },
            "$.state",
        )
        battle = _battle()
        _add_state_layers(battle, "B1", "flood", 2)
        _apply_state(battle, "B1", "sandstorm")
        actor = battle.context.get_unit("A1")
        target = battle.context.get_unit("B1")
        self.assertAlmostEqual(
            battle.systems.action_executor._state_apply_chance(
                spec, actor, target
            ),
            0.9,
            msg="PER_STACK 按列表内各状态层数合计",
        )

    def test_state_ids_mutually_exclusive_with_state_id(self) -> None:
        with self.assertRaises(ConfigError):
            parse_state_spec(
                {
                    "state_id": "stun",
                    "bonus": [
                        {
                            "source": "TARGET_STATE",
                            "state_id": "flood",
                            "state_ids": ["sandstorm"],
                            "amount": 0.2,
                        }
                    ],
                },
                "$.state",
            )

    def test_state_ids_requires_non_empty_list(self) -> None:
        with self.assertRaises(ConfigError):
            parse_state_spec(
                {
                    "state_id": "stun",
                    "bonus": [
                        {
                            "source": "TARGET_STATE",
                            "state_ids": [],
                            "amount": 0.2,
                        }
                    ],
                },
                "$.state",
            )

    def test_state_ids_only_for_target_state(self) -> None:
        with self.assertRaises(ConfigError):
            parse_state_spec(
                {
                    "state_id": "stun",
                    "bonus": [
                        {
                            "source": "ADVANCEMENT",
                            "state_ids": ["flood"],
                            "amount": 0.2,
                        }
                    ],
                },
                "$.state",
            )


class StateBonusChanceTests(unittest.TestCase):
    def test_advancement_and_dual_target_states_add(self) -> None:
        battle = _battle(advancement=4)
        _apply_state(battle, "B1", "sandstorm")
        _apply_state(battle, "B1", "flood")
        actor = battle.context.get_unit("A1")
        target = battle.context.get_unit("B1")
        spec = _bonus_spec(
            BonusSpec("ADVANCEMENT", 0.02),
            BonusSpec(
                "TARGET_STATE",
                0.2,
                state_id="sandstorm",
                owner_position="COMMANDER",
            ),
            BonusSpec(
                "TARGET_STATE",
                0.2,
                state_id="flood",
                owner_position="COMMANDER",
            ),
        )
        self.assertAlmostEqual(
            battle.systems.action_executor._state_apply_chance(
                spec, actor, target
            ),
            0.78,
        )

    def test_target_state_bonus_is_commander_only(self) -> None:
        battle = _battle(ally_count=2)
        _apply_state(battle, "B1", "sandstorm")
        commander = battle.context.get_unit("A1")
        deputy = battle.context.get_unit("A2")
        target = battle.context.get_unit("B1")
        spec = _bonus_spec(
            BonusSpec(
                "TARGET_STATE",
                0.2,
                state_id="sandstorm",
                owner_position="COMMANDER",
            )
        )
        executor = battle.systems.action_executor
        self.assertAlmostEqual(
            executor._state_apply_chance(spec, commander, target), 0.5
        )
        self.assertAlmostEqual(
            executor._state_apply_chance(spec, deputy, target), 0.3
        )

    def test_multilayer_mode_once_and_per_stack(self) -> None:
        battle = _battle()
        _add_state_layers(battle, "B1", "sandstorm", 2)
        actor = battle.context.get_unit("A1")
        target = battle.context.get_unit("B1")
        executor = battle.systems.action_executor
        once = _bonus_spec(
            BonusSpec(
                "TARGET_STATE",
                0.2,
                state_id="sandstorm",
                stack_mode="ONCE",
            )
        )
        per_stack = _bonus_spec(
            BonusSpec(
                "TARGET_STATE",
                0.2,
                state_id="sandstorm",
                stack_mode="PER_STACK",
            )
        )
        self.assertAlmostEqual(
            executor._state_apply_chance(once, actor, target), 0.5
        )
        self.assertAlmostEqual(
            executor._state_apply_chance(per_stack, actor, target), 0.7
        )

    def test_chance_cap_applies_after_bonus(self) -> None:
        battle = _battle()
        _apply_state(battle, "B1", "flood")
        actor = battle.context.get_unit("A1")
        target = battle.context.get_unit("B1")
        spec = StateSpec(
            "stun",
            chance=0.3,
            chance_cap=0.4,
            expires_round=1,
            bonus=(
                BonusSpec("TARGET_STATE", 0.2, state_id="flood"),
            ),
        )
        self.assertAlmostEqual(
            battle.systems.action_executor._state_apply_chance(
                spec, actor, target
            ),
            0.4,
        )

    def test_chance_is_computed_per_target(self) -> None:
        battle = _battle(enemy_count=2)
        _apply_state(battle, "B1", "sandstorm")
        actor = battle.context.get_unit("A1")
        seen: list[float] = []
        battle.context.random.chance = (
            lambda probability: seen.append(probability) or False
        )
        spec = StateSpec(
            "stun",
            chance=0.3,
            expires_round=1,
            target_mode="FIXED_ALL_ENEMIES",
            bonus=(
                BonusSpec(
                    "TARGET_STATE",
                    0.2,
                    state_id="sandstorm",
                    owner_position="COMMANDER",
                ),
            ),
        )
        battle.systems.action_executor.execute(
            [spec], actor=actor, source_skill_id="chance_probe"
        )
        self.assertEqual(sorted(seen), [0.3, 0.5])

    def test_apply_states_rejects_bonus_with_clear_error(self) -> None:
        raw = {
            "id": "invalid_bonus_skill",
            "type": "ACTIVE",
            "target": "SINGLE_RANDOM_ENEMY",
            "apply_states": [
                {
                    "state_id": "stun",
                    "chance": 0.3,
                    "bonus": [{"source": "ADVANCEMENT", "amount": 0.02}],
                }
            ],
        }
        # v4.81：统一执行路径——apply_states 里的 bonus 与 state 动作同一段
        # 代码逐目标结算，不再报错。解析通过即可；逐目标加成的行为由
        # test_state_chance_bonus 的动作路径用例覆盖（同一执行器）。
        spec = parse_skill_spec(raw, "$.skill")
        self.assertEqual(spec.states[0].bonus[0].amount, 0.02)


if __name__ == "__main__":
    unittest.main()
