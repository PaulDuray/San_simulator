# -*- coding:utf-8 -*-
"""状态存储器：来源/优先级/刷新顺序/失去条件/固定持续伤害。"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config

from sgs_v2.battle_core.rule_hooks import UnitActionStartHook
from sgs_v2.battle_core.stage7_state_params import PeriodicRecoveryStateParams
from sgs_v2.battle_core.state_definition import StateDefinition
from sgs_v2.battle_core.state_instance import StateInstance
from sgs_v2.battle_core.state_ordering import state_order_key
from sgs_v2.battle_core.state_runtime_params import EmptyStateRuntimeParams
from sgs_v2.battle_core.trigger_system import UNIT_ACTION_START_TRIGGER_TAG


def _config(*, atk_skills=None, atk_troops=5000, target_troops=5000) -> dict:
    atk = {
        "name": "甲",
        "position": "COMMANDER",
        "troops": atk_troops,
        "attack": 100,
        "defense": 100,
        "speed": 100,
        "intelligence": 100,
    }
    if atk_skills:
        atk["skills"] = atk_skills
    return {
        "max_rounds": 2,
        "teams": [
            {"generals": [atk]},
            {
                "generals": [
                    {
                        "name": "乙",
                        "position": "COMMANDER",
                        "troops": target_troops,
                        "attack": 100,
                        "defense": 100,
                        "speed": 100,
                        "intelligence": 100,
                    }
                ]
            },
        ],
    }


class StatePriorityAndLossTests(unittest.TestCase):
    def _battle(self, skills=None):
        return build_battle(parse_config(_config(atk_skills=skills)), seed=1)

    def test_apply_states_priority_and_loss_conditions_are_parsed(self) -> None:
        raw = _config(
            atk_skills=[
                {
                    "id": "memory_state",
                    "type": "PASSIVE",
                    "target": "SELF",
                    "apply_states": [
                        {
                            "state_id": "insight",
                            "priority": "HIGH",
                            "loss_conditions": [
                                {
                                    "kind": "HOLDER_TROOPS_BELOW",
                                    "ratio": 0.5,
                                }
                            ],
                        }
                    ],
                }
            ]
        )
        config = parse_config(raw)
        state = config.teams[0].generals[0].skills[0].states[0]
        self.assertEqual(state.priority, "HIGH")
        self.assertEqual(state.loss_conditions[0].ratio, 0.5)

    def test_source_priority_and_latest_application_order(self) -> None:
        battle = self._battle()
        context = battle.context
        definition = StateDefinition(
            "memory_order_state",
            "排序测试",
            runtime_params_type=EmptyStateRuntimeParams,
        )
        context.states.register_definition(definition)

        def add(instance_id, *, source_type, priority, sequence):
            context.states.add(
                StateInstance(
                    instance_id=instance_id,
                    state_id=definition.state_id,
                    owner_id="A1",
                    source_id="A1",
                    source_skill_id="test",
                    applied_round=1,
                    applied_phase="PRE_BATTLE",
                    source_skill_type=source_type,
                    priority=priority,
                    application_sequence=sequence,
                    runtime_params=EmptyStateRuntimeParams(),
                )
            )

        add("state-000010", source_type="ACTIVE", priority="HIGH", sequence=10)
        add("state-000001", source_type="BOND", priority="LOW", sequence=1)
        add("state-000002", source_type="PASSIVE", priority="NORMAL", sequence=2)
        add("state-000003", source_type="PASSIVE", priority="HIGH", sequence=3)

        ids = [item.instance_id for item in context.states.states_of("A1")]
        self.assertEqual(
            ids,
            ["state-000001", "state-000003", "state-000002", "state-000010"],
        )
        self.assertEqual(
            [
                item.instance_id
                for item in sorted(
                    context.states.find(owner_id="A1"), key=state_order_key
                )
            ][:2],
            ["state-000001", "state-000003"],
        )
    def test_refresh_resets_priority_and_updates_application_order(self) -> None:
        battle = self._battle()
        context = battle.context
        context.states.add(
            StateInstance(
                instance_id="state-000100",
                state_id="insight",
                owner_id="A1",
                source_id="A1",
                source_skill_id="test",
                applied_round=1,
                applied_phase="PRE_BATTLE",
                source_skill_type="PASSIVE",
                priority="HIGH",
                application_sequence=100,
                runtime_params=EmptyStateRuntimeParams(),
            )
        )
        refreshed = battle.systems.state_lifecycle_system.refresh(
            context,
            instance_id="state-000100",
            source_id="A1",
            source_skill_id="test",
        )
        self.assertEqual(refreshed.priority, "NORMAL")
        self.assertGreater(refreshed.application_sequence, 100)

    def test_trigger_collect_uses_source_priority_order(self) -> None:
        battle = self._battle()
        context = battle.context
        ids = {}
        for state_id in ("memory_bond", "memory_passive", "memory_active"):
            context.states.register_definition(
                StateDefinition(
                    state_id,
                    state_id,
                    tags=frozenset({UNIT_ACTION_START_TRIGGER_TAG}),
                    runtime_params_type=PeriodicRecoveryStateParams,
                )
            )

        def add(state_id, source_type, priority, sequence, instance_id):
            ids[state_id] = instance_id
            context.states.add(
                StateInstance(
                    instance_id=instance_id,
                    state_id=state_id,
                    owner_id="A1",
                    source_id="A1",
                    source_skill_id="test",
                    applied_round=1,
                    applied_phase="PRE_BATTLE",
                    source_skill_type=source_type,
                    priority=priority,
                    application_sequence=sequence,
                    runtime_params=PeriodicRecoveryStateParams(amount=10),
                )
            )

        add("memory_active", "ACTIVE", "HIGH", 3, "state-000003")
        add("memory_passive", "PASSIVE", "NORMAL", 2, "state-000002")
        add("memory_bond", "BOND", "LOW", 1, "state-000001")
        context.current_round = 1
        context.current_phase = "UNIT_ACTION_START"
        intents = battle.systems.trigger_system.collect(
            context, UnitActionStartHook(round_no=1, actor_id="A1")
        )
        ordered_state_ids = [
            intent.source_state_id
            for intent in intents
            if getattr(intent, "source_state_id", None) in ids
        ]
        self.assertEqual(
            ordered_state_ids,
            ["memory_bond", "memory_passive", "memory_active"],
        )

    def test_loss_condition_removes_state_at_round_start(self) -> None:
        battle = self._battle(
            [
                {
                    "id": "memory_loss",
                    "type": "PASSIVE",
                    "target": "SELF",
                    "apply_states": [
                        {
                            "state_id": "insight",
                            "loss_conditions": [
                                {
                                    "kind": "HOLDER_TROOPS_BELOW",
                                    "ratio": 0.5,
                                }
                            ],
                        }
                    ],
                }
            ]
        )
        battle.context.get_unit("A1").troops = 100
        battle.run()
        expired = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_EXPIRED"
            and event.payload.get("state_id") == "insight"
        ]
        self.assertTrue(expired)
        self.assertEqual(expired[0].payload.get("reason"), "LOSS_CONDITION")

    def test_continuous_damage_effect_chance_is_rolled_per_trigger(self) -> None:
        battle = self._battle(
            [
                {
                    "id": "memory_burn_zero",
                    "type": "PASSIVE",
                    "target": "SELF",
                    "apply_states": [
                        {
                            "state_id": "burn",
                            "continuous_damage_coefficient": 0.5,
                            "effect_chance": 0.0,
                            "expires_round": 2,
                        }
                    ],
                }
            ]
        )
        battle.run()
        burn_damage = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "DAMAGE_DEALT"
            and event.payload.get("source_state_id") == "burn"
        ]
        self.assertEqual(burn_damage, [])

    def test_continuous_damage_has_application_fixed_value(self) -> None:
        battle = self._battle(
            [
                {
                    "id": "memory_burn",
                    "type": "PASSIVE",
                    "target": "SINGLE_RANDOM_ENEMY",
                    "apply_states": [
                        {
                            "state_id": "burn",
                            "continuous_damage_coefficient": 0.5,
                            "expires_round": 2,
                        }
                    ],
                }
            ]
        )
        battle.run()
        applied = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("state_id") == "burn"
        ]
        self.assertTrue(applied)
        basis = applied[0].payload["runtime_params"]["frozen_damage_basis"]
        self.assertIsNotNone(basis.get("base_damage_at_application"))


if __name__ == "__main__":
    unittest.main()

