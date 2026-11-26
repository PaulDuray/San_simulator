# -*- coding:utf-8 -*-
"""并州突骑：骑兵兵种、属性优势叠层、部分破阵与规避兜底。"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from types import SimpleNamespace

from battle_arena import build_battle
from battle_arena.state_mutation import (
    MutationKind,
    MutationRequest,
    intrinsic_removable,
    permission_granted,
)
from sgs_v2.battle_core.damage_system import DamageRequest
from sgs_v2.battle_core.enums import DamageSourceType, DamageType


def _general(
    name,
    position,
    *,
    attack=100,
    defense=100,
    speed=100,
    intelligence=100,
    troops=10000,
    troop_type="CAVALRY",
    skill=None,
):
    data = {
        "name": name,
        "position": position,
        "troops": troops,
        "attack": attack,
        "defense": defense,
        "speed": speed,
        "intelligence": intelligence,
        "troop_type": troop_type,
    }
    if skill is not None:
        data["inherent_skill"] = skill
    return data


def _skill():
    path = Path(__file__).resolve().parents[1] / "data" / "skills.json"
    raw = json.loads(path.read_text(encoding="utf-8"))["skill_library"][
        "bing_zhou_tu_qi"
    ]
    return {**raw, "id": "bing_zhou_tu_qi"}


def _battle(
    *,
    actor_attack=200,
    actor_intelligence=100,
    actor_speed=50,
    enemy_attack=100,
    enemy_intelligence=50,
    enemy_speed=100,
    seed=1,
):
    return build_battle(
        {
            "max_rounds": 1,
            "teams": [
                {
                    "team_id": "A",
                    "generals": [
                        _general(
                            "甲",
                            "COMMANDER",
                            attack=actor_attack,
                            intelligence=actor_intelligence,
                            speed=actor_speed,
                            troops=100000,
                            skill=_skill(),
                        )
                    ],
                },
                {
                    "team_id": "B",
                    "generals": [
                        _general(
                            f"乙{index}",
                            position,
                            attack=enemy_attack,
                            intelligence=enemy_intelligence,
                            speed=enemy_speed,
                            troops=1000,
                        )
                        for index, position in enumerate(
                            ("COMMANDER", "DEPUTY_1", "DEPUTY_2")
                        )
                    ],
                },
            ],
        },
        seed=seed,
    )


def _prebattle(battle):
    runtime = next(iter(battle.context.skill_runtimes.values()))
    battle.scheduler.execute_pre_battle(runtime)
    return battle.context.get_unit("A1")


def _trigger(battle, times=1):
    actor = battle.context.get_unit("A1")
    trigger_system = battle.systems.skill_trigger_system
    for _ in range(times):
        trigger_system.on_action_start_states(battle.context, actor)
    return actor


def _states(battle, unit_id, state_id):
    return battle.context.states.find(owner_id=unit_id, state_id=state_id)


def _ratio(params):
    ratio = params.ratio
    return ratio.numerator / ratio.denominator


class BingZhouTuQiTests(unittest.TestCase):
    def test_skill_is_cavalry_troop(self) -> None:
        skill = _skill()
        self.assertEqual(skill["type"], "TROOP")
        self.assertEqual(skill["required_troop_type"], "CAVALRY")
        self.assertEqual(skill["special_troop_id"], "BINGZHOU_TUQI")

    def test_full_battle_applies_prebattle_and_action_trigger(self) -> None:
        battle = _battle()
        battle.run()
        applied = {
            event.payload.get("state_id")
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
        }
        self.assertIn("runtime_attribute_bonus", applied)
        self.assertIn("weapon_lifesteal", applied)

    def test_prebattle_adds_attack_and_speed(self) -> None:
        battle = _battle()
        unit = _prebattle(battle)
        attributes = battle.systems.attribute_system
        self.assertAlmostEqual(attributes.get_attack(battle.context, unit), 225)
        self.assertAlmostEqual(attributes.get_speed(battle.context, unit), 75)

    def test_attack_higher_than_intelligence_stacks_weapon_lifesteal(self) -> None:
        battle = _battle()
        _prebattle(battle)
        _trigger(battle)
        self.assertEqual(len(_states(battle, "A1", "weapon_lifesteal")), 3)
        self.assertEqual(len(_states(battle, "A1", "strategy_lifesteal")), 0)

    def test_intelligence_not_lower_than_attack_stacks_strategy_lifesteal(
        self,
    ) -> None:
        battle = _battle(
            actor_attack=100,
            actor_intelligence=200,
            actor_speed=50,
            enemy_attack=200,
            enemy_intelligence=50,
            enemy_speed=200,
        )
        _prebattle(battle)
        _trigger(battle)
        self.assertEqual(len(_states(battle, "A1", "weapon_lifesteal")), 0)
        self.assertEqual(len(_states(battle, "A1", "strategy_lifesteal")), 3)

    def test_speed_advantage_stacks_partial_defense_pierce(self) -> None:
        battle = _battle(
            actor_attack=100,
            actor_intelligence=200,
            actor_speed=300,
            enemy_attack=200,
            enemy_intelligence=200,
            enemy_speed=100,
        )
        _prebattle(battle)
        _trigger(battle)
        self.assertEqual(len(_states(battle, "A1", "defense_pierce_rate")), 3)
        self.assertGreater(
            battle.systems.stage11_state_runtime.defense_pierce_rate(
                battle.context, "A1"
            ),
            0.0,
        )

    def test_fallback_targets_lowest_troops_ally(self) -> None:
        battle = build_battle(
            {
                "max_rounds": 1,
                "teams": [
                    {
                        "team_id": "A",
                        "generals": [
                            _general(
                                "甲",
                                "COMMANDER",
                                attack=10,
                                intelligence=10,
                                speed=10,
                                troops=30000,
                                skill=_skill(),
                            ),
                            _general(
                                "乙",
                                "DEPUTY_1",
                                attack=10,
                                intelligence=10,
                                speed=10,
                                troops=10000,
                            ),
                            _general(
                                "丙",
                                "DEPUTY_2",
                                attack=10,
                                intelligence=10,
                                speed=10,
                                troops=20000,
                            ),
                        ],
                    },
                    {
                        "team_id": "B",
                        "generals": [
                            _general(
                                f"丁{index}",
                                position,
                                attack=200,
                                intelligence=200,
                                speed=200,
                                troops=1000,
                            )
                            for index, position in enumerate(
                                ("COMMANDER", "DEPUTY_1", "DEPUTY_2")
                            )
                        ],
                    },
                ],
            },
            seed=1,
        )
        _prebattle(battle)
        _trigger(battle)
        self.assertEqual(len(_states(battle, "A2", "evasion")), 1)
        self.assertEqual(len(_states(battle, "A1", "evasion")), 0)
        self.assertAlmostEqual(
            battle.systems.attribute_system.get_attack(
                battle.context, battle.context.get_unit("A2")
            ),
            35,
        )

    def test_no_layers_falls_back_to_evasion_on_lowest_troops(self) -> None:
        battle = _battle(
            actor_attack=10,
            actor_intelligence=10,
            actor_speed=10,
            enemy_attack=200,
            enemy_intelligence=200,
            enemy_speed=200,
        )
        _prebattle(battle)
        _trigger(battle)
        self.assertEqual(len(_states(battle, "A1", "evasion")), 1)
        self.assertEqual(len(_states(battle, "A1", "weapon_lifesteal")), 0)
        self.assertEqual(len(_states(battle, "A1", "strategy_lifesteal")), 0)
        self.assertEqual(len(_states(battle, "A1", "defense_pierce_rate")), 0)

    def test_attack_equal_intelligence_uses_intelligence_branch(self) -> None:
        battle = _battle(
            actor_attack=75,
            actor_intelligence=100,
            actor_speed=50,
            enemy_attack=200,
            enemy_intelligence=50,
            enemy_speed=100,
        )
        _prebattle(battle)
        _trigger(battle)
        self.assertEqual(len(_states(battle, "A1", "weapon_lifesteal")), 0)
        self.assertEqual(len(_states(battle, "A1", "strategy_lifesteal")), 3)

    def test_partial_defense_pierce_increases_damage(self) -> None:
        battle = _battle(actor_speed=300, enemy_speed=100)
        _prebattle(battle)
        _trigger(battle)
        request = DamageRequest(
            source_id="A1",
            target_id="B1",
            damage_type=DamageType.WEAPON,
            source_type=DamageSourceType.SKILL,
        )
        with_pierce = battle.systems.damage_system.calculate(
            battle.context, request, snapshot_only=True
        ).base_damage

        baseline = _battle(actor_speed=300, enemy_speed=100)
        _prebattle(baseline)
        baseline_request = DamageRequest(
            source_id="A1",
            target_id="B1",
            damage_type=DamageType.WEAPON,
            source_type=DamageSourceType.SKILL,
        )
        without_pierce = baseline.systems.damage_system.calculate(
            baseline.context, baseline_request, snapshot_only=True
        ).base_damage
        self.assertGreater(with_pierce, without_pierce)

    def test_layer_value_is_scaled_and_capped(self) -> None:
        battle = _battle(
            actor_attack=1000,
            actor_intelligence=100,
            actor_speed=10,
            enemy_attack=100,
            enemy_intelligence=100,
            enemy_speed=100,
        )
        _prebattle(battle)
        _trigger(battle)
        layers = _states(battle, "A1", "weapon_lifesteal")
        self.assertEqual(len(layers), 3)
        for layer in layers:
            self.assertAlmostEqual(_ratio(layer.runtime_params), 0.075)

    def test_stacks_are_capped_at_seven(self) -> None:
        battle = _battle()
        _prebattle(battle)
        _trigger(battle, times=9)
        self.assertEqual(len(_states(battle, "A1", "weapon_lifesteal")), 7)

    def test_carrier_death_stops_new_layers_but_keeps_existing(self) -> None:
        battle = _battle()
        _prebattle(battle)
        _trigger(battle)
        before = len(_states(battle, "A1", "weapon_lifesteal"))
        carrier = battle.context.get_unit("A1")
        carrier.troops = 0
        battle.systems.skill_trigger_system.on_action_start_states(
            battle.context, carrier
        )
        self.assertEqual(
            len(_states(battle, "A1", "weapon_lifesteal")), before
        )

    def test_troop_state_is_not_dispellable_by_active_source(self) -> None:
        battle = _battle()
        _prebattle(battle)
        state = _states(battle, "A1", "runtime_attribute_bonus")[0]
        self.assertFalse(intrinsic_removable(state))

        class Instance:
            instance_id = "i1"
            owner_id = "A1"
            source_skill_id = "bing_zhou_tu_qi"
            source_skill_type = "TROOP"
            state_id = "weapon_lifesteal"
            runtime_params = None
            removable = True

        context = SimpleNamespace(metadata={})
        request = MutationRequest(MutationKind.DISPEL, requester_skill_type="ACTIVE")
        troop_state = Instance()
        self.assertFalse(permission_granted(context, troop_state, request))

        active = Instance()
        active.source_skill_type = "ACTIVE"
        self.assertTrue(permission_granted(context, active, request))


if __name__ == "__main__":
    unittest.main()

