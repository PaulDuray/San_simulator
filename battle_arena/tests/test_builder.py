# -*- coding:utf-8 -*-
"""装配（builder）与引擎集成的单元测试。"""

from __future__ import annotations

import unittest
from pathlib import Path

from battle_arena import build_battle, simulate
from battle_arena.active_skills import (
    EFFECT_PLANS_KEY,
    PREPARE_KEY_SUFFIX,
    apply_cleanse_effects,
    apply_dispel_effects,
)
from battle_arena.config import CleanseSpec, DispelSpec, StateSpec, parse_config
from battle_arena.custom_skills import (
    CustomSkillError,
    build_apply_state_effect,
    build_skill_definition,
)
from battle_arena.state_mutation import intrinsic_removable

SAMPLES = Path(__file__).resolve().parents[1] / "samples"


def duel(
    *,
    atk_troop="CAVALRY",
    def_troop="CAVALRY",
    atk_skills=None,
    def_skills=None,
    atk_stats=None,
    seed=7,
):
    atk = {
        "name": "攻击方",
        "position": "COMMANDER",
        "troops": 10000,
        "attack": 300,
        "defense": 150,
        "speed": 150,
        "intelligence": 100,
        "troop_type": atk_troop,
        "skills": atk_skills or [],
    }
    atk.update(atk_stats or {})
    config = parse_config(
        {
            "max_rounds": 1,
            "teams": [
                {"generals": [atk]},
                {
                    "generals": [
                        {
                            "name": "防守方",
                            "position": "COMMANDER",
                            "troops": 10000,
                            "attack": 150,
                            "defense": 100,
                            "speed": 100,
                            "intelligence": 100,
                            "troop_type": def_troop,
                            "skills": def_skills or [],
                        }
                    ]
                },
            ],
        }
    )
    battle = build_battle(config, seed=seed)
    battle.run()
    return battle


def damage_of(battle, actor="A1", skill_id=None):
    total = 0
    for event in battle.context.event_bus.history:
        if event.event_type.name != "DAMAGE_DEALT" or event.actor_id != actor:
            continue
        if skill_id is not None and event.payload.get("source_skill_id") != skill_id:
            continue
        total += int(event.payload.get("damage", 0) or 0)
    return total


def passive_state(state_id: str, rate: float, **fields) -> dict:
    """生成一个只给自己挂某个增减伤状态的 PASSIVE 战法。"""

    state = {"state_id": state_id, "rate": rate}
    state.update(fields)
    return {
        "id": f"{state_id}_buff",
        "type": "PASSIVE",
        "target": "SELF",
        "apply_states": [state],
    }


def passive_activation_state(state_id: str, rate: float, **fields) -> dict:
    """生成一个只给自己挂发动率状态的 PASSIVE 战法。"""

    state = {"state_id": state_id, "rate": rate, "expires_round": 3}
    state.update(fields)
    return {
        "id": f"{state_id}_aura",
        "type": "PASSIVE",
        "target": "SELF",
        "apply_states": [state],
    }


def active_damage_skill(
    activation_chance: float = 0.0,
    skill_id: str = "nuke",
    damage_type: str = "WEAPON",
    coefficient: float = 1.0,
) -> dict:
    return {
        "id": skill_id,
        "type": "ACTIVE",
        "activation_chance": activation_chance,
        "target": "SINGLE_RANDOM_ENEMY",
        "damage": {"type": damage_type, "coefficient": coefficient},
    }


def statuses_of(battle, skill_id: str) -> list[str]:
    return [
        record.status
        for record in battle.scheduler.records
        if record.skill_id == skill_id
    ]


def one_on_one_config(team_a_skills=None, team_a_troop_type=None) -> dict:
    general_a = {
        "name": "甲",
        "position": "COMMANDER",
        "troops": 1000,
        "attack": 200,
        "defense": 100,
        "speed": 100,
    }
    if team_a_skills:
        general_a["skills"] = team_a_skills
    if team_a_troop_type:
        general_a["troop_type"] = team_a_troop_type
    return {
        "teams": [
            {"generals": [general_a]},
            {
                "generals": [
                    {
                        "name": "乙",
                        "position": "COMMANDER",
                        "troops": 1000,
                        "attack": 200,
                        "defense": 100,
                        "speed": 100,
                    }
                ]
            },
        ]
    }


def two_phase_config(prepare_block, *, main_coefficient: float = 2.0):
    """1v1：甲的自带战法为\"第一段 + 准备一回合 + 第二段\"。"""

    raw = {
        "max_rounds": 2,
        "teams": [
            {
                "generals": [
                    {
                        "name": "甲",
                        "position": "COMMANDER",
                        "troops": 10000,
                        "attack": 300,
                        "defense": 150,
                        "speed": 200,
                        "inherent_skill": {
                            "id": "two_phase",
                            "name": "两段斩",
                            "type": "ACTIVE",
                            "activation_chance": 1.0,
                            "target": "SINGLE_RANDOM_ENEMY",
                            "preparation": "REQUIRED",
                            "prepare_effects": prepare_block,
                            "damage": {
                                "type": "WEAPON",
                                "coefficient": main_coefficient,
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
                        "troops": 10000,
                        "attack": 100,
                        "defense": 100,
                        "speed": 50,
                    }
                ]
            },
        ],
    }
    return parse_config(raw)


def mixed_target_config():
    """一个战法给不同效果指定不同目标（随机队友/自己/随机敌军/全体敌军）。"""

    raw = {
        "max_rounds": 2,
        "teams": [
            {
                "generals": [
                    {
                        "name": "甲",
                        "position": "COMMANDER",
                        "troops": 9000,
                        "attack": 260,
                        "defense": 160,
                        "speed": 200,
                        "intelligence": 100,
                        "inherent_skill": {
                            "id": "mixed",
                            "name": "同心协力",
                            "type": "ACTIVE",
                            "activation_chance": 1.0,
                            "effects": [
                                {
                                    "type": "state",
                                    "state_id": "first_aid",
                                    "heal_coefficient": 0.5,
                                    "expires_round": 2,
                                    "target": "SINGLE_RANDOM_ALLY",
                                },
                                {
                                    "type": "state",
                                    "state_id": "sure_hit",
                                    "expires_round": 2,
                                    "target": "SELF",
                                },
                                {
                                    "type": "state",
                                    "state_id": "arena_incoming_up",
                                    "rate": 0.2,
                                    "expires_round": 2,
                                    "target": "SINGLE_RANDOM_ENEMY",
                                },
                                {
                                    "type": "damage",
                                    "damage_type": "WEAPON",
                                    "coefficient": 1.5,
                                    "target": "FIXED_ALL_ENEMIES",
                                },
                            ],
                        },
                    },
                    {
                        "name": "乙",
                        "position": "DEPUTY_1",
                        "troops": 8000,
                        "attack": 200,
                        "defense": 150,
                        "speed": 150,
                        "intelligence": 100,
                    },
                ]
            },
            {
                "generals": [
                    {
                        "name": "丙",
                        "position": "COMMANDER",
                        "troops": 9000,
                        "attack": 120,
                        "defense": 180,
                        "speed": 120,
                        "intelligence": 100,
                    },
                    {
                        "name": "丁",
                        "position": "DEPUTY_1",
                        "troops": 8000,
                        "attack": 120,
                        "defense": 150,
                        "speed": 100,
                        "intelligence": 100,
                    },
                ]
            },
        ],
    }
    return parse_config(raw)


class SpecialSkillTests(unittest.TestCase):
    def _special_skills(self) -> list[dict]:
        return [
            {
                "id": "test_troop",
                "name": "测试兵种",
                "type": "TROOP",
                "required_troop_type": "CAVALRY",
                "special_troop_id": "TEST_CAVALRY",
                "apply_states": [
                    {
                        "state_id": "arena_incoming_down",
                        "rate": 0.2,
                        "damage_type": "WEAPON",
                    }
                ],
            },
            {
                "id": "test_formation",
                "name": "测试阵法",
                "type": "FORMATION",
                "applicable_troop_types": ["CAVALRY"],
                "apply_states": [
                    {"state_id": "arena_outgoing_up", "rate": 0.2}
                ],
            },
        ]

    def test_troop_and_formation_admit_and_apply_effects(self) -> None:
        battle = duel(atk_skills=self._special_skills())
        self.assertEqual(battle.context.units["A1"].special_troop_id, "TEST_CAVALRY")
        statuses = statuses_of(battle, "test_troop") + statuses_of(
            battle, "test_formation"
        )
        self.assertEqual(statuses.count("ACTIVATED"), 2)

    def test_special_skill_per_effect_targets(self) -> None:
        troop, formation = self._special_skills()
        troop["apply_states"][0]["target"] = "FIXED_ALL_ENEMIES"
        formation["apply_states"][0]["target"] = "SELF"
        battle = duel(atk_skills=[troop, formation])
        applied = {
            (event.payload.get("state_id"), event.payload.get("owner_id"))
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
        }
        self.assertIn(("arena_incoming_down", "B1"), applied)
        self.assertIn(("arena_outgoing_up", "A1"), applied)

    def test_special_skill_full_actions_execute(self) -> None:
        troop, formation = self._special_skills()
        troop["actions"] = [
            {
                "type": "state",
                "state_id": "barrier",
                "target": "FIXED_ALL_TEAM",
            }
        ]
        formation["actions"] = [
            {
                "type": "attribute",
                "target": "FIXED_ALL_TEAM",
                "attribute": "defense",
                "mode": "flat",
                "amount": 10,
                "duration": 2,
            }
        ]
        battle = duel(atk_skills=[troop, formation])
        applied = [
            (
                event.payload.get("state_id"),
                event.payload.get("owner_id"),
                event.payload.get("source_skill_id"),
            )
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
        ]
        self.assertTrue(
            any(
                state_id == "barrier"
                and owner_id == "A1"
                and source_skill_id == "test_troop"
                for state_id, owner_id, source_skill_id in applied
            )
        )
        changed = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("source_skill_id") == "test_formation"
            and event.payload.get("state_id") == "runtime_attribute_bonus"
        ]
        self.assertTrue(changed)

    def test_same_special_skill_can_be_used_by_both_teams(self) -> None:
        skills = self._special_skills()
        battle = duel(atk_skills=skills, def_skills=skills)
        self.assertEqual(battle.context.units["A1"].special_troop_id, "TEST_CAVALRY")
        self.assertEqual(battle.context.units["B1"].special_troop_id, "TEST_CAVALRY")
        activated = [
            record
            for record in battle.scheduler.records
            if record.skill_id in {"test_troop", "test_formation"}
            and record.status == "ACTIVATED"
        ]
        self.assertGreaterEqual(len(activated), 4)

    def test_team_can_have_only_one_troop_and_one_formation(self) -> None:
        troop, formation = self._special_skills()
        second_troop = dict(troop, id="second_troop", special_troop_id="SECOND")
        second_formation = dict(formation, id="second_formation")
        with self.assertRaisesRegex(Exception, "最多只能携带一个兵种战法"):
            build_battle(
                parse_config(
                    {
                        "max_rounds": 1,
                        "teams": [
                            {
                                "generals": [
                                    {
                                        "name": "甲",
                                        "position": "COMMANDER",
                                        "troops": 1000,
                                        "attack": 200,
                                        "defense": 100,
                                        "speed": 100,
                                        "troop_type": "CAVALRY",
                                        "skills": [troop, second_troop],
                                    }
                                ]
                            },
                            {
                                "generals": [
                                    {
                                        "name": "乙",
                                        "position": "COMMANDER",
                                        "troops": 1000,
                                        "attack": 200,
                                        "defense": 100,
                                        "speed": 100,
                                        "troop_type": "CAVALRY",
                                    }
                                ]
                            },
                        ],
                    }
                ),
                seed=1,
            )

    def test_formation_rejects_incompatible_troop(self) -> None:
        _, formation = self._special_skills()
        with self.assertRaisesRegex(Exception, "不适用于队伍"):
            build_battle(
                parse_config(
                    {
                        "max_rounds": 1,
                        "teams": [
                            {
                                "generals": [
                                    {
                                        "name": "甲",
                                        "position": "COMMANDER",
                                        "troops": 1000,
                                        "attack": 200,
                                        "defense": 100,
                                        "speed": 100,
                                        "troop_type": "SHIELD",
                                        "skills": [formation],
                                    }
                                ]
                            },
                            {
                                "generals": [
                                    {
                                        "name": "乙",
                                        "position": "COMMANDER",
                                        "troops": 1000,
                                        "attack": 200,
                                        "defense": 100,
                                        "speed": 100,
                                        "troop_type": "SHIELD",
                                    }
                                ]
                            },
                        ],
                    }
                ),
                seed=1,
            )


class BuilderTests(unittest.TestCase):
    def test_sample_battle_builds_units_and_runtimes(self) -> None:
        battle = build_battle(SAMPLES / "xiliang_vs_baima.json", seed=1)

        self.assertEqual(len(battle.context.units), 6)
        self.assertEqual(
            battle.context.units["A1"].lineup_position.name, "COMMANDER"
        )
        self.assertGreaterEqual(len(battle.context.skill_runtimes), 6)

    def test_starter_sample_builds_and_runs(self) -> None:
        battle = build_battle(SAMPLES / "my_first_team.json", seed=42)
        battle.run()

        self.assertEqual(len(battle.context.units), 4)
        self.assertTrue(
            any(
                record.skill_id == "my_mixed_strike"
                for record in battle.scheduler.records
            )
        )

        applied = {
            (event.payload.get("state_id"), event.payload.get("owner_id"))
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("source_skill_id") == "my_mixed_strike"
        }
        self.assertIn(("sure_hit", "A1"), applied)
        self.assertTrue(
            any(
                state_id == "arena_incoming_up" and owner_id in {"B1", "B2"}
                for state_id, owner_id in applied
            )
        )

    def test_custom_skill_definition_is_built(self) -> None:
        config = parse_config(
            one_on_one_config(
                [
                    {
                        "id": "custom",
                        "type": "ACTIVE",
                        "activation_chance": 0.35,
                        "damage": {"type": "WEAPON", "coefficient": 1.5},
                    }
                ]
            )
        )
        # v4.81：注册进引擎的是载体定义（0 治疗占位），实际效果在计划里。
        definition = build_skill_definition(config.teams[0].generals[0].skills[0])
        self.assertEqual(definition.skill_id, "custom")
        self.assertEqual(definition.activation_chance, 0.35)
        self.assertEqual(len(definition.effect_specs), 1)  # 载体占位

    def test_inherent_and_carried_skills_occupy_engine_slots(self) -> None:
        raw = one_on_one_config()
        general = raw["teams"][0]["generals"][0]
        general["inherent_skill"] = {
            "id": "own_skill",
            "type": "ACTIVE",
            "activation_chance": 1.0,
            "target": "SINGLE_RANDOM_ENEMY",
            "damage": {"type": "WEAPON", "coefficient": 1.0},
        }
        general["carried_skills"] = [
            {
                "id": "carried_one",
                "type": "ACTIVE",
                "activation_chance": 1.0,
                "target": "SINGLE_RANDOM_ENEMY",
                "damage": {"type": "WEAPON", "coefficient": 1.0},
            }
        ]
        battle = build_battle(parse_config(raw), seed=3)

        slots = {
            int(runtime.skill_slot): runtime.definition.skill_id
            for runtime in battle.context.skill_runtimes.values()
            if runtime.owner_id == "A1"
        }
        self.assertEqual(slots, {0: "own_skill", 1: "carried_one"})

    def test_carried_skill_without_inherent_skips_first_slot(self) -> None:
        raw = one_on_one_config()
        raw["teams"][0]["generals"][0]["carried_skills"] = [
            {
                "id": "only_carried",
                "type": "ACTIVE",
                "activation_chance": 1.0,
                "target": "SINGLE_RANDOM_ENEMY",
                "damage": {"type": "WEAPON", "coefficient": 1.0},
            }
        ]
        battle = build_battle(parse_config(raw), seed=3)

        slots = {
            int(runtime.skill_slot): runtime.definition.skill_id
            for runtime in battle.context.skill_runtimes.values()
            if runtime.owner_id == "A1"
        }
        self.assertEqual(slots, {1: "only_carried"})

    def test_prepare_phase_definition_is_registered(self) -> None:
        config = two_phase_config(
            {
                "target": "SELF",
                "apply_states": [{"state_id": "barrier", "expires_round": 3}],
            }
        )
        battle = build_battle(config, seed=5)

        plans = battle.context.metadata[EFFECT_PLANS_KEY]
        prepare_key = f"A1:0:two_phase{PREPARE_KEY_SUFFIX}"
        self.assertIn(prepare_key, plans)
        prepare = plans[prepare_key]
        self.assertEqual(prepare.carrier_target.engine_mode.name, "SELF")
        self.assertTrue(prepare.lowered_actions)  # 施加 barrier 的组

    def test_two_phase_skill_resolves_first_phase_then_prepares(self) -> None:
        config = two_phase_config(
            {
                "target": "SINGLE_RANDOM_ENEMY",
                "damage": {"type": "WEAPON", "coefficient": 1.0},
            }
        )
        battle = build_battle(config, seed=5)
        battle.run()

        casts = [
            record
            for record in battle.scheduler.records
            if record.skill_id == "two_phase"
        ]
        self.assertEqual(
            [record.status for record in casts],
            ["PREPARING", "PREPARED_ACTIVATED"],
        )
        self.assertEqual([record.round_no for record in casts], [1, 2])
        self.assertGreater(casts[0].damage_total, 0)
        self.assertGreater(casts[1].damage_total, casts[0].damage_total)

    def test_two_phase_skill_can_apply_self_buff_before_preparing(self) -> None:
        config = two_phase_config(
            {
                "target": "SELF",
                "apply_states": [{"state_id": "barrier", "expires_round": 3}],
            }
        )
        battle = build_battle(config, seed=5)
        battle.run()

        casts = [
            record
            for record in battle.scheduler.records
            if record.skill_id == "two_phase"
        ]
        self.assertEqual(casts[0].status, "PREPARING")
        self.assertEqual(casts[0].target_ids, ("A1",))
        self.assertEqual(casts[0].applied_states, ("barrier",))
        self.assertEqual(casts[1].status, "PREPARED_ACTIVATED")
        self.assertEqual(casts[1].target_ids, ("B1",))
        self.assertGreater(casts[1].damage_total, 0)

    def test_prepare_effects_list_shorthand_resolves_first_phase(self) -> None:
        config = two_phase_config(
            [
                {
                    "type": "state",
                    "state_id": "sure_hit",
                    "expires_round": 3,
                    "target": "SELF",
                },
                {
                    "type": "state",
                    "state_id": "arena_outgoing_up",
                    "rate": 0.5,
                    "expires_round": 3,
                    "target": "SELF",
                },
            ]
        )
        battle = build_battle(config, seed=5)
        battle.run()

        casts = [
            record
            for record in battle.scheduler.records
            if record.skill_id == "two_phase"
        ]
        self.assertEqual(casts[0].status, "PREPARING")
        self.assertEqual(casts[0].target_ids, ("A1",))
        self.assertEqual(
            casts[0].applied_states, ("sure_hit", "arena_outgoing_up")
        )
        self.assertEqual(casts[1].status, "PREPARED_ACTIVATED")

    def test_activation_sample_applies_directional_states(self) -> None:
        battle = build_battle(SAMPLES / "activation_states.json", seed=1)
        battle.run()

        applied = {
            event.payload.get("state_id")
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
        }
        self.assertIn("arena_activation_up", applied)
        self.assertIn("arena_activation_down", applied)
        self.assertTrue(
            any(
                record.skill_id == "steady_strike"
                for record in battle.scheduler.records
            )
        )

    def test_nested_probability_sample_builds(self) -> None:
        battle = build_battle(SAMPLES / "nested_probability.json", seed=1)
        battle.run()
        self.assertTrue(
            any(
                record.skill_id == "heavy_strike"
                for record in battle.scheduler.records
            )
        )

    def test_wushuangqi_sample_builds_and_prepares(self) -> None:
        battle = build_battle(SAMPLES / "wushuangqi.json", seed=1)
        battle.run()

        casts = [
            record
            for record in battle.scheduler.records
            if record.skill_id == "yuanmensheji"
        ]
        self.assertTrue(casts)
        self.assertEqual(casts[0].status, "PREPARING")
        self.assertEqual(casts[0].target_ids, ("A1",))
        self.assertTrue(
            any(record.status == "PREPARED_ACTIVATED" for record in casts)
        )

    def test_effect_plan_splits_groups_by_target(self) -> None:
        battle = build_battle(mixed_target_config(), seed=3)
        plan = battle.context.metadata[EFFECT_PLANS_KEY]["A1:0:mixed"]

        # v4.81：简写条目翻译成 group 动作（lowered_actions）。
        self.assertEqual(
            [group.target_mode for group in plan.lowered_actions],
            [
                "SINGLE_RANDOM_ALLY",
                "SELF",
                "SINGLE_RANDOM_ENEMY",
                "FIXED_ALL_ENEMIES",
            ],
        )
        self.assertEqual(
            [len(group.actions) for group in plan.lowered_actions],
            [1, 1, 1, 1],
        )

    def test_mixed_target_skill_applies_each_effect_to_its_own_target(self) -> None:
        battle = build_battle(mixed_target_config(), seed=3)
        battle.run()

        applied: dict[str, list[str]] = {}
        for event in battle.context.event_bus.history:
            if event.event_type.name != "STATE_APPLIED":
                continue
            if event.payload.get("source_skill_id") != "mixed":
                continue
            applied.setdefault(event.payload.get("state_id"), []).append(
                event.payload.get("owner_id")
            )

        self.assertEqual(set(applied["first_aid"]), {"A2"})
        self.assertEqual(set(applied["sure_hit"]), {"A1"})
        self.assertTrue(set(applied["arena_incoming_up"]) <= {"B1", "B2"})

        damage_targets = {
            event.target_id
            for event in battle.context.event_bus.history
            if event.event_type.name == "DAMAGE_DEALT"
            and event.payload.get("source_skill_id") == "mixed"
        }
        self.assertEqual(damage_targets, {"B1", "B2"})

        cast = [
            record
            for record in battle.scheduler.records
            if record.skill_id == "mixed"
        ][0]
        self.assertEqual(cast.status, "ACTIVATED")
        self.assertGreater(cast.damage_total, 0)
        self.assertEqual(
            cast.applied_states,
            ("first_aid", "sure_hit", "arena_incoming_up"),
        )

    def test_effect_groups_execute_in_declared_order(self) -> None:
        battle = build_battle(mixed_target_config(), seed=3)
        battle.run()

        state_sequences = [
            event.sequence
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("source_skill_id") == "mixed"
            and event.round_no == 1
        ]
        damage_sequences = [
            event.sequence
            for event in battle.context.event_bus.history
            if event.event_type.name == "DAMAGE_DEALT"
            and event.payload.get("source_skill_id") == "mixed"
            and event.round_no == 1
        ]
        self.assertTrue(state_sequences)
        self.assertTrue(damage_sequences)
        self.assertLess(max(state_sequences), min(damage_sequences))

    def test_dot_state_requires_coefficient(self) -> None:
        config = parse_config(
            one_on_one_config(
                [
                    {
                        "id": "burn-skill",
                        "type": "ACTIVE",
                        "apply_states": [{"state_id": "burn"}],
                    }
                ]
            )
        )
        with self.assertRaisesRegex(CustomSkillError, "continuous_damage_coefficient"):
            build_apply_state_effect(
                config.teams[0].generals[0].skills[0].states[0],
                owner_id="A1",
                source_id="A1",
                source_skill_id="burn-skill",
            )

    def test_assault_skill_uses_inherited_target(self) -> None:
        config = parse_config(
            one_on_one_config(
                [
                    {
                        "id": "assault",
                        "type": "ASSAULT",
                        "activation_chance": 1.0,
                        "target": "SINGLE_RANDOM_ENEMY",
                        "damage": {"type": "WEAPON", "coefficient": 1.0},
                    }
                ]
            )
        )
        config = type(config)(
            teams=config.teams, max_rounds=3, battle_id="assault-test"
        )
        from battle_arena.runner import simulate as run

        outcome = run(config, seed=3)
        assault_records = [
            record for record in outcome.records if record.skill_id == "assault"
        ]
        self.assertTrue(assault_records)
        self.assertTrue(
            any(record.status == "ACTIVATED" for record in assault_records)
        )

    def test_dot_skill_ticks_continuous_damage(self) -> None:
        def general(name, troops, intelligence):
            return {
                "name": name,
                "position": "COMMANDER",
                "troops": troops,
                "attack": 150,
                "defense": 120,
                "speed": 110,
                "intelligence": intelligence,
                "troop_type": "BOW",
            }

        attacker = general("周瑜", 3000, 200)
        attacker["skills"] = [
            {
                "id": "burn_skill",
                "name": "火攻",
                "type": "ACTIVE",
                "activation_chance": 1.0,
                "target": "FIXED_ALL_ENEMIES",
                "apply_states": [
                    {
                        "state_id": "burn",
                        "expires_round": 3,
                        "continuous_damage_coefficient": 0.5,
                    }
                ],
            }
        ]
        config = parse_config(
            {"max_rounds": 3, "teams": [{"generals": [attacker]}, {"generals": [general("目标", 9000, 100)]}]}
        )
        battle = build_battle(config, seed=11)
        battle.run()

        continuous = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "DAMAGE_DEALT"
            and event.payload.get("source_type") == "CONTINUOUS"
        ]
        self.assertTrue(continuous)
        self.assertTrue(
            all(event.payload["source_skill_id"] == "burn_skill" for event in continuous)
        )

    def test_same_seed_produces_identical_battle(self) -> None:
        first = simulate(SAMPLES / "xiliang_vs_baima.json", seed=2026)
        second = simulate(SAMPLES / "xiliang_vs_baima.json", seed=2026)

        self.assertEqual(first.report_text, second.report_text)
        self.assertEqual(first.final_troops, second.final_troops)
        self.assertEqual(first.winner_team_id, second.winner_team_id)

    def _chance_battle(self, chance: float):
        config = parse_config(
            {
                "max_rounds": 1,
                "teams": [
                    {
                        "generals": [
                            {
                                "name": "攻击者",
                                "position": "COMMANDER",
                                "troops": 5000,
                                "attack": 200,
                                "defense": 120,
                                "speed": 120,
                                "intelligence": 100,
                                "skills": [
                                    {
                                        "id": "chance-skill",
                                        "type": "ACTIVE",
                                        "activation_chance": 1.0,
                                        "target": "FIXED_ALL_ENEMIES",
                                        "damage": {
                                            "type": "WEAPON",
                                            "coefficient": 1.0,
                                        },
                                        "apply_states": [
                                            {
                                                "state_id": "disarm",
                                                "chance": chance,
                                            }
                                        ],
                                    }
                                ],
                            }
                        ]
                    },
                    {
                        "generals": [
                            {
                                "name": "目标",
                                "position": "COMMANDER",
                                "troops": 5000,
                                "attack": 150,
                                "defense": 120,
                                "speed": 90,
                                "intelligence": 100,
                            }
                        ]
                    },
                ],
            }
        )
        battle = build_battle(config, seed=17)
        battle.run()
        return battle

    def test_state_chance_zero_never_applies_state(self) -> None:
        battle = self._chance_battle(0.0)
        applied = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("state_id") == "disarm"
        ]
        self.assertEqual(applied, [])

    def test_state_chance_one_applies_state(self) -> None:
        battle = self._chance_battle(1.0)
        applied = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("state_id") == "disarm"
        ]
        self.assertTrue(applied)

    def test_custom_team_library_sample_runs(self) -> None:
        outcome = simulate(SAMPLES / "custom_team_library.json", seed=9)

        self.assertEqual(len(outcome.config.teams), 2)
        names = [general.name for general in outcome.config.all_generals]
        self.assertIn("自建·玄甲将军", names)
        self.assertIn("自建·破阵副将·乙", names)
        self.assertTrue(
            any(record.skill_id.startswith("my_") for record in outcome.records)
        )
        self.assertIn("【战斗结果】", outcome.summary_text)

    def test_troop_aptitude_is_mapped_to_unit(self) -> None:
        config = parse_config(
            {
                "teams": [
                    {
                        "generals": [
                            {
                                "name": "甲",
                                "position": "COMMANDER",
                                "troops": 1000,
                                "attack": 200,
                                "defense": 100,
                                "speed": 100,
                                "troop_type": "CAVALRY",
                                "troop_aptitude": "S",
                            }
                        ]
                    },
                    {
                        "generals": [
                            {
                                "name": "乙",
                                "position": "COMMANDER",
                                "troops": 1000,
                                "attack": 200,
                                "defense": 100,
                                "speed": 100,
                            }
                        ]
                    },
                ]
            }
        )
        battle = build_battle(config, seed=1)
        self.assertEqual(battle.context.units["A1"].troop_aptitude, "S")

    def test_bond_bonus_is_applied_to_units(self) -> None:
        config = parse_config(
            {
                "bonds": [
                    {
                        "id": "brothers",
                        "members": ["甲", "丁"],
                        "attack": 15,
                        "defense": 5,
                    }
                ],
                "teams": [
                    {
                        "generals": [
                            {
                                "name": "甲",
                                "position": "COMMANDER",
                                "troops": 1000,
                                "attack": 200,
                                "defense": 100,
                                "speed": 100,
                            },
                            {
                                "name": "丁",
                                "position": "DEPUTY_1",
                                "troops": 900,
                                "attack": 180,
                                "defense": 90,
                                "speed": 90,
                            },
                        ]
                    },
                    {
                        "generals": [
                            {
                                "name": "乙",
                                "position": "COMMANDER",
                                "troops": 1000,
                                "attack": 200,
                                "defense": 100,
                                "speed": 100,
                            }
                        ]
                    },
                ],
            }
        )
        battle = build_battle(config, seed=1)

        self.assertEqual(battle.context.units["A1"].attack, 215)
        self.assertEqual(battle.context.units["A1"].defense, 105)
        self.assertEqual(battle.context.units["A2"].attack, 195)
        self.assertEqual(battle.context.units["B1"].attack, 200)
        self.assertEqual(len(battle.context.metadata["arena_active_bonds"]), 1)


    def test_aptitude_scales_attributes_per_entered_troop_type(self) -> None:
        config = parse_config(
            {
                "teams": [
                    {
                        "generals": [
                            {
                                "name": "骑S盾A弓B枪C",
                                "position": "COMMANDER",
                                "troops": 1000,
                                "attack": 200,
                                "defense": 200,
                                "speed": 100,
                                "intelligence": 100,
                                "troop_type": "SHIELD",
                                "aptitudes": {
                                    "CAVALRY": "S",
                                    "SHIELD": "A",
                                    "BOW": "B",
                                    "SPEAR": "C",
                                },
                            }
                        ]
                    },
                    {
                        "generals": [
                            {
                                "name": "陪练",
                                "position": "COMMANDER",
                                "troops": 1000,
                                "attack": 200,
                                "defense": 200,
                                "speed": 100,
                            }
                        ]
                    },
                ]
            }
        )
        battle = build_battle(config, seed=1)
        unit = battle.context.units["A1"]
        # 以盾兵入战 → A 适性 ×1.0
        self.assertEqual(unit.attack, 200)
        self.assertEqual(unit.speed, 100)
        self.assertEqual(unit.troop_aptitude, "A")
        self.assertEqual(unit.troops, 1000)

    def test_aptitude_multiplier_applies_to_combat_attributes_only(self) -> None:
        battle = duel(
            atk_stats={
                "aptitudes": {"CAVALRY": "S"},
                "level": 50,
                "morale": 100,
            }
        )
        unit = battle.context.units["A1"]
        self.assertAlmostEqual(unit.attack, 360.0)
        self.assertAlmostEqual(unit.defense, 180.0)
        self.assertAlmostEqual(unit.speed, 180.0)
        self.assertAlmostEqual(unit.intelligence, 120.0)
        self.assertEqual(unit.max_troops, 10000)
        self.assertEqual(unit.level, 50)
        self.assertEqual(unit.morale, 100)

    def test_legacy_troop_aptitude_still_scales(self) -> None:
        battle = duel(atk_stats={"troop_aptitude": "B", "troop_type": "CAVALRY"})
        self.assertAlmostEqual(battle.context.units["A1"].attack, 300 * 0.85)

    def test_troop_counter_adds_twelve_percent(self) -> None:
        neutral = duel(atk_troop="CAVALRY", def_troop="CAVALRY")
        countered = duel(atk_troop="CAVALRY", def_troop="SHIELD")
        self.assertAlmostEqual(
            damage_of(countered) / damage_of(neutral), 1.12, delta=0.02
        )

    def test_engine_spear_counter_is_not_double_counted(self) -> None:
        neutral = duel(atk_troop="SPEAR", def_troop="SHIELD")
        engine_counter = duel(atk_troop="SPEAR", def_troop="CAVALRY")
        ratio = damage_of(engine_counter) / damage_of(neutral)
        self.assertAlmostEqual(ratio, 1.12, delta=0.02)

    def test_directional_outgoing_modifiers_scale_damage(self) -> None:
        # 保底伤害不参与普通增减伤，低兵力可让倍率断言不被常数项稀释。
        baseline = duel(atk_stats={"troops": 200})
        up = duel(atk_stats={"troops": 200}, atk_skills=[passive_state("arena_outgoing_up", 0.2)])
        down = duel(atk_stats={"troops": 200}, atk_skills=[passive_state("arena_outgoing_down", 0.2)])
        self.assertAlmostEqual(
            damage_of(up) / damage_of(baseline), 1.2, delta=0.02
        )
        self.assertAlmostEqual(
            damage_of(down) / damage_of(baseline), 0.8, delta=0.02
        )

    def test_directional_incoming_modifiers_scale_damage_taken(self) -> None:
        baseline = duel(atk_stats={"troops": 200})
        up = duel(atk_stats={"troops": 200}, def_skills=[passive_state("arena_incoming_up", 0.25)])
        down = duel(atk_stats={"troops": 200}, def_skills=[passive_state("arena_incoming_down", 0.25)])
        self.assertAlmostEqual(
            damage_of(up) / damage_of(baseline), 1.25, delta=0.03
        )
        self.assertAlmostEqual(
            damage_of(down) / damage_of(baseline), 0.75, delta=0.03
        )

    def test_damage_type_scoped_incoming_modifiers_only_affect_matching_damage(self) -> None:
        strategy = active_damage_skill(1.0, "strategy_nuke", "STRATEGY", 10.0)
        strategy_reduced = duel(
            atk_skills=[strategy],
            def_skills=[
                passive_state(
                    "arena_incoming_down", 0.25, damage_type="STRATEGY"
                )
            ],
        )
        weapon_reduced = duel(
            atk_skills=[strategy],
            def_skills=[
                passive_state("arena_incoming_down", 0.25, damage_type="WEAPON")
            ],
        )
        self.assertAlmostEqual(
            damage_of(strategy_reduced, skill_id="strategy_nuke")
            / damage_of(weapon_reduced, skill_id="strategy_nuke"),
            0.75,
            delta=0.06,
        )

    def test_damage_type_scoped_outgoing_modifiers_only_affect_matching_damage(self) -> None:
        strategy = active_damage_skill(1.0, "strategy_nuke", "STRATEGY", 10.0)
        strategy_boosted = duel(
            atk_skills=[
                passive_state(
                    "arena_outgoing_up", 0.25, damage_type="STRATEGY"
                ),
                strategy,
            ]
        )
        weapon_boosted = duel(
            atk_skills=[
                passive_state("arena_outgoing_up", 0.25, damage_type="WEAPON"),
                strategy,
            ]
        )
        self.assertAlmostEqual(
            damage_of(strategy_boosted, skill_id="strategy_nuke")
            / damage_of(weapon_boosted, skill_id="strategy_nuke"),
            1.25,
            delta=0.06,
        )


    def test_directional_final_modifiers_scale_damage(self) -> None:
        baseline = duel()
        up = duel(atk_skills=[passive_state("arena_final_up", 0.25)])
        down = duel(atk_skills=[passive_state("arena_final_down", 0.25)])
        self.assertAlmostEqual(
            damage_of(up) / damage_of(baseline), 1.25, delta=0.03
        )
        self.assertAlmostEqual(
            damage_of(down) / damage_of(baseline), 0.75, delta=0.03
        )

    def test_directional_final_modifiers_scale_damage(self) -> None:
        baseline = duel()
        up = duel(atk_skills=[passive_state("arena_final_up", 0.25)])
        down = duel(atk_skills=[passive_state("arena_final_down", 0.25)])
        self.assertAlmostEqual(
            damage_of(up) / damage_of(baseline), 1.25, delta=0.03
        )
        self.assertAlmostEqual(
            damage_of(down) / damage_of(baseline), 0.75, delta=0.03
        )

    def test_activation_up_state_forces_activation(self) -> None:
        battle = duel(
            atk_skills=[
                passive_activation_state("arena_activation_up", 1.0),
                active_damage_skill(0.0),
            ],
            seed=1,
        )
        self.assertEqual(statuses_of(battle, "nuke"), ["ACTIVATED"])

    def test_activation_down_state_blocks_activation(self) -> None:
        battle = duel(
            atk_skills=[
                passive_activation_state("arena_activation_down", 1.0),
                active_damage_skill(1.0),
            ],
            seed=1,
        )
        self.assertEqual(statuses_of(battle, "nuke"), ["ACTIVATION_FAILED"])

    def test_activation_buff_with_zero_chance_does_not_apply(self) -> None:
        battle = duel(
            atk_skills=[
                passive_activation_state(
                    "arena_activation_up", 1.0, chance=0.0
                ),
                active_damage_skill(0.0),
            ],
            seed=1,
        )
        self.assertEqual(statuses_of(battle, "nuke"), ["ACTIVATION_FAILED"])

    def test_activation_state_respects_skill_type(self) -> None:
        assault_only = duel(
            atk_skills=[
                passive_activation_state(
                    "arena_activation_up", 1.0, skill_type="ASSAULT"
                ),
                active_damage_skill(0.0),
            ],
            seed=1,
        )
        self.assertEqual(
            statuses_of(assault_only, "nuke"), ["ACTIVATION_FAILED"]
        )

        assault_down = duel(
            atk_skills=[
                passive_activation_state(
                    "arena_activation_down", 1.0, skill_type="ASSAULT"
                ),
                active_damage_skill(1.0),
            ],
            seed=1,
        )
        self.assertEqual(statuses_of(assault_down, "nuke"), ["ACTIVATED"])

    def test_activation_state_respects_skill_slot(self) -> None:
        def run_with_slot(slot: str):
            config = {
                "max_rounds": 1,
                "teams": [
                    {
                        "generals": [
                            {
                                "name": "甲",
                                "position": "COMMANDER",
                                "troops": 1000,
                                "attack": 200,
                                "defense": 100,
                                "speed": 100,
                                "inherent_skill": passive_activation_state(
                                    "arena_activation_up", 1.0, skill_slot=slot
                                ),
                                "carried_skills": [active_damage_skill(0.0)],
                            }
                        ]
                    },
                    {
                        "generals": [
                            {
                                "name": "乙",
                                "position": "COMMANDER",
                                "troops": 1000,
                                "attack": 100,
                                "defense": 100,
                                "speed": 50,
                            }
                        ]
                    },
                ],
            }
            battle = build_battle(config, seed=1)
            battle.run()
            return statuses_of(battle, "nuke")

        self.assertEqual(run_with_slot("INHERENT"), ["ACTIVATION_FAILED"])
        self.assertEqual(run_with_slot("LEARNED_1"), ["ACTIVATED"])

    def test_passive_state_chance_is_applied(self) -> None:
        def applied_with(chance: float, skill_type: str = "PASSIVE") -> bool:
            battle = duel(
                atk_skills=[
                    {
                        "id": "chance_skill",
                        "type": skill_type,
                        "target": "SELF",
                        "apply_states": [
                            {
                                "state_id": "sure_hit",
                                "chance": chance,
                                "expires_round": 2,
                            }
                        ],
                    }
                ],
                seed=2,
            )
            return any(
                event.event_type.name == "STATE_APPLIED"
                and event.payload.get("state_id") == "sure_hit"
                and event.payload.get("source_skill_id") == "chance_skill"
                for event in battle.context.event_bus.history
            )

        self.assertFalse(applied_with(0.0))
        self.assertTrue(applied_with(1.0))
        self.assertFalse(applied_with(0.0, skill_type="COMMAND"))
        self.assertTrue(applied_with(1.0, skill_type="COMMAND"))

    def test_effect_chance_maps_to_native_state_params(self) -> None:
        expected_fields = {
            "disarm": "block_probability",
            "evasion": "probability",
            "first_aid": "probability",
            "recuperation": "probability",
            "critical": "chance",
            "strategy_critical": "chance",
        }
        for state_id, field_name in expected_fields.items():
            with self.subTest(state_id=state_id):
                config = one_on_one_config(
                    [
                        {
                            "id": f"probe_{state_id}",
                            "type": "PASSIVE",
                            "target": "SELF",
                            "apply_states": [
                                {
                                    "state_id": state_id,
                                    "effect_chance": 0.5,
                                    **(
                                        {"heal_coefficient": 0.5}
                                        if state_id in (
                                            "first_aid",
                                            "recuperation",
                                        )
                                        else {}
                                    ),
                                }
                            ],
                        }
                    ]
                )
                skill = (
                    parse_config(config)
                    .teams[0]
                    .generals[0]
                    .skills[0]
                )
                params = build_apply_state_effect(
                    skill.states[0],
                    owner_id="A1",
                    source_id="A1",
                    source_skill_id=skill.skill_id,
                ).runtime_params
                self.assertAlmostEqual(
                    getattr(params, field_name), 0.5
                )

        # 框架自定义会心/奇谋在不写 effect_chance 时默认 100% 触发。
        for state_id in ("critical", "strategy_critical"):
            config = one_on_one_config(
                [
                    {
                        "id": f"default_{state_id}",
                        "type": "PASSIVE",
                        "target": "SELF",
                        "apply_states": [{"state_id": state_id}],
                    }
                ]
            )
            skill = (
                parse_config(config).teams[0].generals[0].skills[0]
            )
            params = build_apply_state_effect(
                skill.states[0],
                owner_id="A1",
                source_id="A1",
                source_skill_id=skill.skill_id,
            ).runtime_params
            self.assertEqual(params.chance, 1.0)

    def test_generic_effect_chance_gates_silence(self) -> None:
        def silence_command(effect_chance):
            state = {
                "state_id": "silence",
                "chance": 1.0,
                "expires_round": 2,
            }
            if effect_chance is not None:
                state["effect_chance"] = effect_chance
            return {
                "id": "silence_command",
                "type": "COMMAND",
                "target": "FIXED_ALL_ENEMIES",
                "apply_states": [state],
            }

        def run(effect_chance):
            battle = duel(
                atk_skills=[silence_command(effect_chance)],
                def_skills=[active_damage_skill(1.0, skill_id="b_strike")],
                seed=1,
            )
            return statuses_of(battle, "b_strike")

        # effect_chance=0：状态挂上了，但生效检查永远失败，B 仍能发动。
        self.assertEqual(run(0.0), ["ACTIVATED"])
        # effect_chance=1：状态生效，B 的主动战法被计穷阻止。
        self.assertEqual(run(1.0), ["DENIED"])
        # 不写 effect_chance：默认 1.0，行为与之前一致。
        self.assertEqual(run(None), ["DENIED"])

    def test_counterattack_effect_chance_gates_counter(self) -> None:
        def counter_damage(effect_chance):
            state = {
                "state_id": "counterattack",
                "expires_round": 2,
            }
            if effect_chance is not None:
                state["effect_chance"] = effect_chance
            battle = duel(
                def_skills=[
                    {
                        "id": "counter_passive",
                        "type": "PASSIVE",
                        "target": "SELF",
                        "apply_states": [state],
                    }
                ],
                seed=1,
            )
            return sum(
                1
                for event in battle.context.event_bus.history
                if event.event_type.name == "DAMAGE_DEALT"
                and event.actor_id == "B1"
                and event.payload.get("source_skill_id") == "counter_passive"
            )

        self.assertEqual(counter_damage(0.0), 0)
        self.assertGreater(counter_damage(1.0), 0)
        self.assertGreater(counter_damage(None), 0)

    def test_combo_effect_chance_gates_extra_attack(self) -> None:
        def normal_attack_damage(effect_chance):
            state = {"state_id": "combo", "expires_round": 2}
            if effect_chance is not None:
                state["effect_chance"] = effect_chance
            battle = duel(
                atk_skills=[
                    {
                        "id": "combo_passive",
                        "type": "PASSIVE",
                        "target": "SELF",
                        "apply_states": [state],
                    }
                ],
                seed=1,
            )
            return sum(
                1
                for event in battle.context.event_bus.history
                if event.event_type.name == "DAMAGE_DEALT"
                and event.actor_id == "A1"
                and event.payload.get("source_skill_id") is None
            )

        self.assertEqual(normal_attack_damage(0.0), 1)
        self.assertEqual(normal_attack_damage(1.0), 2)
        self.assertEqual(normal_attack_damage(None), 2)

    def test_disarm_effect_chance_is_separate_from_application_chance(self) -> None:
        def disarm_command(effect_chance: float, chance: float = 1.0) -> dict:
            return {
                "id": "disarm_command",
                "name": "扰敌",
                "type": "COMMAND",
                "target": "FIXED_ALL_ENEMIES",
                "apply_states": [
                    {
                        "state_id": "disarm",
                        "chance": chance,
                        "effect_chance": effect_chance,
                        "expires_round": 2,
                    }
                ],
            }

        def run(effect_chance: float, chance: float = 1.0):
            battle = duel(
                atk_skills=[disarm_command(effect_chance, chance)], seed=1
            )
            applied = any(
                event.event_type.name == "STATE_APPLIED"
                and event.payload.get("state_id") == "disarm"
                and event.payload.get("owner_id") == "B1"
                for event in battle.context.event_bus.history
            )
            return battle, applied

        # 施加成功，但缴械自身 0% 生效 → B1 仍能普攻。
        battle, applied = run(0.0)
        self.assertTrue(applied)
        self.assertGreater(damage_of(battle, actor="B1"), 0)

        # 施加成功，缴械 100% 生效 → B1 的普攻被封锁。
        battle, applied = run(1.0)
        self.assertTrue(applied)
        self.assertEqual(damage_of(battle, actor="B1"), 0)

        # 施加概率 0 → 根本不施加，缴械的生效概率再高也没有状态。
        battle, applied = run(1.0, chance=0.0)
        self.assertFalse(applied)
        self.assertGreater(damage_of(battle, actor="B1"), 0)

    def test_outgoing_modifiers_merge_as_one_pool(self) -> None:
        # v4.81：同一战法施加同名状态默认同来源刷新（v4.62 口径），
        # 要叠加出“一个池子”须声明 stack_mode: accumulate（幅度相加）。
        buffer = {
            "id": "outgoing_buff",
            "type": "PASSIVE",
            "target": "SELF",
            "apply_states": [
                {"state_id": "arena_outgoing_mod", "rate": 0.2,
                 "stack_mode": "accumulate"},
                {"state_id": "arena_outgoing_mod", "rate": 0.3,
                 "stack_mode": "accumulate"},
            ],
        }
        baseline = duel(atk_stats={"troops": 200})
        buffed = duel(atk_stats={"troops": 200}, atk_skills=[buffer])
        self.assertAlmostEqual(
            damage_of(buffed) / damage_of(baseline), 1.5, delta=0.02
        )

    def test_final_modifier_is_independent_multiplier(self) -> None:
        buffer = {
            "id": "final_buff",
            "type": "PASSIVE",
            "target": "SELF",
            "apply_states": [{"state_id": "arena_final_mod", "rate": 0.25}],
        }
        baseline = duel()
        buffed = duel(atk_skills=[buffer])
        self.assertAlmostEqual(
            damage_of(buffed) / damage_of(baseline), 1.25, delta=0.02
        )

    def test_general_and_final_layers_multiply(self) -> None:
        outgoing = {
            "id": "outgoing_buff",
            "type": "PASSIVE",
            "target": "SELF",
            "apply_states": [
                {"state_id": "arena_outgoing_mod", "rate": 0.5},
            ],
        }
        final = {
            "id": "final_buff",
            "type": "PASSIVE",
            "target": "SELF",
            "apply_states": [{"state_id": "arena_final_mod", "rate": 0.25}],
        }
        baseline = duel(atk_stats={"troops": 200})
        combined = duel(atk_stats={"troops": 200}, atk_skills=[outgoing, final])
        self.assertAlmostEqual(
            damage_of(combined) / damage_of(baseline), 1.875, delta=0.03
        )

    def test_skill_final_rate_applies_to_skill_damage(self) -> None:
        def skill(final_rate):
            return {
                "id": "finisher",
                "type": "ACTIVE",
                "activation_chance": 1.0,
                "target": "FIXED_ALL_ENEMIES",
                "damage": {
                    "type": "WEAPON",
                    "coefficient": 1.0,
                    "final_rate": final_rate,
                },
            }

        plain = duel(atk_skills=[skill(None)])
        boosted = duel(atk_skills=[skill(0.5)])
        reduced = duel(atk_skills=[skill(-0.5)])
        self.assertAlmostEqual(
            damage_of(boosted, skill_id="finisher")
            / damage_of(plain, skill_id="finisher"),
            1.5,
            delta=0.03,
        )
        self.assertAlmostEqual(
            damage_of(reduced, skill_id="finisher")
            / damage_of(plain, skill_id="finisher"),
            0.5,
            delta=0.03,
        )

    def test_dispel_removes_only_removable_states(self) -> None:
        config = parse_config(
            {
                "teams": [
                    {
                        "generals": [
                            {
                                "name": "甲",
                                "position": "COMMANDER",
                                "troops": 5000,
                                "attack": 200,
                                "defense": 100,
                                "speed": 100,
                            }
                        ]
                    },
                    {
                        "generals": [
                            {
                                "name": "乙",
                                "position": "COMMANDER",
                                "troops": 5000,
                                "attack": 200,
                                "defense": 100,
                                "speed": 100,
                            }
                        ]
                    },
                ]
            }
        )
        battle = build_battle(config, seed=1)
        context, systems = battle.context, battle.systems
        context.current_phase = "PRE_BATTLE"
        for state in (
            StateSpec("disarm", expires_round=3, removable=True),
            StateSpec("silence", expires_round=3, removable=False),
        ):
            systems.effect_executor.execute(
                context,
                build_apply_state_effect(
                    state,
                    owner_id="A1",
                    source_id="B1",
                    source_skill_id="enemy_skill",
                ),
            )

        from dataclasses import replace

        for instance in list(context.states.find(owner_id="A1")):
            context.states.replace(replace(instance, source_skill_type="ACTIVE"))

        removed = apply_cleanse_effects(
            context,
            systems,
            ["A1"],
            cleanse=CleanseSpec(),
            dispeller_skill_type="ACTIVE",
        )
        self.assertEqual(len(removed), 1)
        remaining = {item.state_id for item in context.states.find(owner_id="A1")}
        self.assertEqual(remaining, {"silence"})

    def test_bond_states_are_applied_during_pre_battle(self) -> None:
        config = parse_config(
            {
                "max_rounds": 1,
                "bonds": [
                    {
                        "id": "b",
                        "members": ["甲", "丁"],
                        "apply_states": [{"state_id": "first_strike"}],
                    }
                ],
                "teams": [
                    {
                        "generals": [
                            {
                                "name": "甲",
                                "position": "COMMANDER",
                                "troops": 5000,
                                "attack": 200,
                                "defense": 100,
                                "speed": 100,
                            },
                            {
                                "name": "丁",
                                "position": "DEPUTY_1",
                                "troops": 5000,
                                "attack": 200,
                                "defense": 100,
                                "speed": 100,
                            },
                        ]
                    },
                    {
                        "generals": [
                            {
                                "name": "乙",
                                "position": "COMMANDER",
                                "troops": 5000,
                                "attack": 200,
                                "defense": 100,
                                "speed": 100,
                            }
                        ]
                    },
                ],
            }
        )
        battle = build_battle(config, seed=1)
        battle.run()

        applied = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("source_skill_id") == "bond:b"
        ]
        self.assertTrue(applied)
        self.assertTrue(all(event.phase == "PRE_BATTLE" for event in applied))

    def test_bond_granted_state_cannot_be_removed(self) -> None:
        config = parse_config(
            {
                "teams": [
                    {
                        "generals": [
                            {
                                "name": "甲",
                                "position": "COMMANDER",
                                "troops": 5000,
                                "attack": 200,
                                "defense": 100,
                                "speed": 100,
                            }
                        ]
                    },
                    {
                        "generals": [
                            {
                                "name": "乙",
                                "position": "COMMANDER",
                                "troops": 5000,
                                "attack": 200,
                                "defense": 100,
                                "speed": 100,
                            }
                        ]
                    },
                ]
            }
        )
        battle = build_battle(config, seed=1)
        context, systems = battle.context, battle.systems
        context.current_phase = "PRE_BATTLE"
        systems.effect_executor.execute(
            context,
            build_apply_state_effect(
                StateSpec("first_strike"),
                owner_id="A1",
                source_id="A1",
                source_skill_id="bond:b",
            ),
        )
        instance = [
            item
            for item in context.states.find(owner_id="A1")
            if item.source_skill_id == "bond:b"
        ][0]
        self.assertFalse(intrinsic_removable(instance))
        removed = apply_dispel_effects(
            context,
            systems,
            ["A1"],
            dispel=DispelSpec(),
            dispeller_skill_type="PASSIVE",
        )
        self.assertEqual(removed, [])


if __name__ == "__main__":
    unittest.main()
