# -*- coding:utf-8 -*-
"""状态变更动作（驱散 / 净化 / 转换 / 转移）的语义与边界测试。"""

from __future__ import annotations

import unittest
from dataclasses import replace
from types import SimpleNamespace

from battle_arena import build_battle
from battle_arena.active_skills import (
    apply_cleanse_effects,
    apply_dispel_effects,
    apply_state_transitions,
)
from battle_arena.config import (
    CleanseSpec,
    DispelSpec,
    StateSpec,
    parse_config,
)
from battle_arena.custom_skills import build_apply_state_effect
from battle_arena.state_mutation import (
    MutationKind,
    MutationRequest,
    intrinsic_removable,
    permission_granted,
)
from sgs_v2.battle_core.capture_integration import capture_removal_adapter
from sgs_v2.battle_core.false_report_integration import false_report_removal_adapter
from sgs_v2.battle_core.intimidation_integration import intimidation_removal_adapter
from sgs_v2.battle_core.sabotage_integration import sabotage_removal_adapter
from sgs_v2.battle_core.state_removal import (
    CLEANSE_OPERATIONS,
    RemovalDecisionStatus,
    RemovalOperation,
)


def _battle():
    config = parse_config(
        {
            "max_rounds": 2,
            "teams": [
                {
                    "generals": [
                        {
                            "name": "甲",
                            "position": "COMMANDER",
                            "troops": 5000,
                            "attack": 100,
                            "defense": 100,
                            "speed": 100,
                            "intelligence": 100,
                            # 威慑需要目标至少有一门非阵法战法可绑定。
                            "skills": [
                                {
                                    "id": "probe_passive",
                                    "name": "探针被动",
                                    "type": "PASSIVE",
                                    "target": "SELF",
                                    "actions": [
                                        {"type": "cleanse"}
                                    ],
                                }
                            ],
                        },
                        {
                            "name": "甲二",
                            "position": "DEPUTY_1",
                            "troops": 5000,
                            "attack": 100,
                            "defense": 100,
                            "speed": 90,
                            "intelligence": 100,
                        },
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
                            "speed": 200,
                            "intelligence": 100,
                        }
                    ]
                },
            ],
        }
    )
    battle = build_battle(config, seed=1)
    battle.context.current_phase = "PRE_BATTLE"
    return battle


def _apply(
    battle,
    state_id,
    *,
    owner="A1",
    source="B1",
    skill_id="enemy_skill",
    skill_type="ACTIVE",
    removable=None,
):
    systems = battle.systems
    context = battle.context
    systems.effect_executor.execute(
        context,
        build_apply_state_effect(
            StateSpec(state_id, expires_round=3, removable=removable),
            owner_id=owner,
            source_id=source,
            source_skill_id=skill_id,
        ),
    )
    for instance in list(context.states.find(owner_id=owner)):
        if instance.state_id == state_id and instance.source_skill_id == skill_id:
            context.states.replace(
                replace(instance, source_skill_type=skill_type)
            )


def _reasons(battle):
    return [
        event.payload.get("removal_reason")
        for event in battle.context.event_bus.history
        if event.event_type.name
        in ("STATE_REMOVED", "STATE_TRANSITIONED", "STATE_TRANSFERRED")
    ]


def _fake_ctx(table=None):
    return SimpleNamespace(metadata={})


def _instance(
    state_id,
    *,
    owner="A1",
    source="B1",
    skill_id="s1",
    skill_type="ACTIVE",
    removable=None,
):
    return SimpleNamespace(
        instance_id=f"{owner}:{state_id}",
        owner_id=owner,
        state_id=state_id,
        source_id=source,
        source_skill_id=skill_id,
        source_skill_type=skill_type,
        runtime_params=None,
        removable=removable,
    )



class DispelCleanseScopeTests(unittest.TestCase):
    def test_dispel_removes_only_buffs(self) -> None:
        battle = _battle()
        _apply(battle, "barrier", skill_type="ACTIVE")
        _apply(battle, "disarm", skill_type="ACTIVE")

        removed = apply_dispel_effects(
            battle.context,
            battle.systems,
            ["A1"],
            dispel=DispelSpec(),
            dispeller_skill_type="ACTIVE",
        )

        self.assertEqual(len(removed), 1)
        remaining = {
            item.state_id for item in battle.context.states.find(owner_id="A1")
        }
        self.assertEqual(remaining, {"disarm"})

    def test_cleanse_removes_only_debuffs(self) -> None:
        battle = _battle()
        _apply(battle, "barrier", skill_type="ACTIVE")
        _apply(battle, "disarm", skill_type="ACTIVE")

        removed = apply_cleanse_effects(
            battle.context,
            battle.systems,
            ["A1"],
            cleanse=CleanseSpec(),
            dispeller_skill_type="ACTIVE",
        )

        self.assertEqual(len(removed), 1)
        remaining = {
            item.state_id for item in battle.context.states.find(owner_id="A1")
        }
        self.assertEqual(remaining, {"barrier"})

    def test_unclassified_state_is_neither_dispelled_nor_cleansed(self) -> None:
        context = _fake_ctx()
        instance = _instance("runtime_attribute_bonus")
        for kind in (MutationKind.DISPEL, MutationKind.CLEANSE):
            self.assertFalse(
                permission_granted(
                    context,
                    instance,
                    MutationRequest(kind, requester_skill_type="PASSIVE"),
                )
            )

    def test_bond_state_cannot_be_moved(self) -> None:
        context = _fake_ctx()
        instance = _instance("barrier", skill_id="bond:taoyuan")
        self.assertFalse(
            permission_granted(
                context,
                instance,
                MutationRequest(MutationKind.MOVE, requester_skill_type="PASSIVE"),
            )
        )



class PermissionMatrixTests(unittest.TestCase):
    def test_explicit_false_blocks_dispel_cleanse_and_move(self) -> None:
        context = _fake_ctx()
        instance = _instance("barrier", removable=False)
        for kind in (
            MutationKind.DISPEL,
            MutationKind.CLEANSE,
            MutationKind.MOVE,
        ):
            self.assertFalse(
                permission_granted(
                    context,
                    instance,
                    MutationRequest(kind, requester_skill_type="PASSIVE"),
                ),
                kind,
            )

    def test_explicit_false_does_not_block_transition(self) -> None:
        context = _fake_ctx()
        instance = _instance(
            "flood_prepared", skill_id="s1", source="A1", removable=False
        )
        self.assertTrue(
            permission_granted(
                context,
                instance,
                MutationRequest(
                    MutationKind.TRANSITION,
                    requester_unit_id="A1",
                    requester_skill_id="s1",
                ),
            )
        )

    def test_transition_requires_same_skill_and_caster(self) -> None:
        context = _fake_ctx()
        request = MutationRequest(
            MutationKind.TRANSITION,
            requester_unit_id="A1",
            requester_skill_id="s1",
        )
        self.assertTrue(
            permission_granted(
                context, _instance("flood", skill_id="s1", source="A1"), request
            )
        )
        self.assertFalse(
            permission_granted(
                context, _instance("flood", skill_id="other", source="A1"), request
            )
        )
        self.assertFalse(
            permission_granted(
                context, _instance("flood", skill_id="s1", source="A2"), request
            )
        )

    def test_tier_rule_applies_to_dispel_and_cleanse(self) -> None:
        for kind, state_id in (
            (MutationKind.DISPEL, "barrier"),
            (MutationKind.CLEANSE, "disarm"),
        ):
            context = _fake_ctx()
            command_state = _instance(
                state_id, skill_type="COMMAND", removable=True
            )
            passive_state = _instance(
                state_id, skill_type="PASSIVE", removable=True
            )
            self.assertFalse(
                permission_granted(
                    context,
                    command_state,
                    MutationRequest(kind, requester_skill_type="ACTIVE"),
                ),
                (kind, "ACTIVE < COMMAND"),
            )
            self.assertTrue(
                permission_granted(
                    context,
                    command_state,
                    MutationRequest(kind, requester_skill_type="COMMAND"),
                ),
                (kind, "COMMAND >= COMMAND"),
            )
            self.assertTrue(
                permission_granted(
                    context,
                    passive_state,
                    MutationRequest(kind, requester_skill_type="PASSIVE"),
                ),
                (kind, "PASSIVE >= PASSIVE"),
            )
            self.assertFalse(
                permission_granted(
                    context,
                    passive_state,
                    MutationRequest(kind, requester_skill_type="COMMAND"),
                ),
                (kind, "COMMAND < PASSIVE"),
            )

    def test_move_ignores_tier(self) -> None:
        context = _fake_ctx()
        instance = _instance("barrier", skill_type="PASSIVE")
        self.assertTrue(
            permission_granted(
                context,
                instance,
                MutationRequest(MutationKind.MOVE, requester_skill_type="ACTIVE"),
            )
        )

    def test_intrinsic_removable_defaults_by_source_type(self) -> None:
        self.assertTrue(intrinsic_removable(_instance("x", skill_type="ACTIVE")))
        self.assertTrue(intrinsic_removable(_instance("x", skill_type="COMMAND")))
        self.assertFalse(intrinsic_removable(_instance("x", skill_type="PASSIVE")))
        self.assertFalse(intrinsic_removable(_instance("x", skill_type="TROOP")))
        self.assertFalse(intrinsic_removable(_instance("x", skill_type=None)))
        self.assertFalse(intrinsic_removable(_instance("x", skill_id="bond:b")))

    def test_transition_request_requires_skill_id(self) -> None:
        with self.assertRaises(ValueError):
            MutationRequest(MutationKind.TRANSITION)


    def test_cleanse_action_removes_debuff_from_other_active_skill(self) -> None:
        config = parse_config(
            {
                "max_rounds": 1,
                "teams": [
                    {
                        "generals": [
                            {
                                "name": "甲",
                                "position": "COMMANDER",
                                "troops": 5000,
                                "attack": 100,
                                "defense": 100,
                                "speed": 100,
                                "intelligence": 100,
                                "skills": [
                                    {
                                        "id": "self_cleanse",
                                        "type": "ACTIVE",
                                        "activation_chance": 1.0,
                                        "target": "SELF",
                                        "actions": [{"type": "cleanse", "max": 1}],
                                    }
                                ],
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
                                "speed": 200,
                                "intelligence": 100,
                                "skills": [
                                    {
                                        "id": "hex",
                                        "type": "ACTIVE",
                                        "activation_chance": 1.0,
                                        "target": "FIXED_ALL_ENEMIES",
                                        "apply_states": [
                                            {"state_id": "disarm", "expires_round": 3}
                                        ],
                                    }
                                ],
                            }
                        ]
                    },
                ],
            }
        )
        battle = build_battle(config, seed=1)
        battle.run()

        removed = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_REMOVED"
            and event.payload.get("state_id") == "disarm"
        ]
        self.assertTrue(removed, "净化动作应移除敌方施加的减益")
        self.assertEqual(removed[0].payload.get("removal_reason"), "CLEANSE")


    def test_capture_protection_precedes_arena_adapter(self) -> None:
        battle = _battle()
        _apply(battle, "capture", skill_type="ACTIVE", removable=True)

        removed = apply_cleanse_effects(
            battle.context,
            battle.systems,
            ["A1"],
            cleanse=CleanseSpec(),
            dispeller_skill_type="PASSIVE",
        )

        self.assertEqual(removed, [], "俘虏保护规则必须先于通用移除规则生效")


class RemovalReasonTests(unittest.TestCase):
    def test_cleanse_records_reason_and_removes_instance(self) -> None:
        battle = _battle()
        _apply(battle, "disarm", skill_type="ACTIVE")

        apply_cleanse_effects(
            battle.context,
            battle.systems,
            ["A1"],
            cleanse=CleanseSpec(),
            dispeller_skill_type="ACTIVE",
        )

        self.assertEqual(_reasons(battle), ["CLEANSE"])
        self.assertFalse(battle.context.states.find(owner_id="A1", state_id="disarm"))

    def test_transition_records_reason(self) -> None:
        battle = _battle()
        _apply(
            battle,
            "disarm",
            owner="A2",
            source="A1",
            skill_id="own_skill",
            skill_type="PASSIVE",
        )

        removed = apply_state_transitions(
            battle.context,
            battle.systems,
            ["A2"],
            state_ids=["disarm"],
            source_skill_id="own_skill",
            source_unit_id="A1",
        )

        self.assertEqual(len(removed), 1)
        self.assertEqual(_reasons(battle), ["TRANSITION"])


class EngineRemovalContractTests(unittest.TestCase):
    """四类特殊状态的引擎移除契约（七种操作）。"""

    _BOUNDARY = (
        RemovalOperation.SPECIALIZED_CLEANSE,
        RemovalOperation.SCRIPTED_GAMEPLAY_REMOVE,
    )
    _NON_CLEANSE = (
        RemovalOperation.SELF_TRANSITION,
        RemovalOperation.STATE_MOVE,
    )

    def _decision(self, adapter, state_id, operation):
        return adapter(_fake_ctx(), operation, _instance(state_id))

    def test_capture_rejects_all_gameplay_cleanses(self) -> None:
        for operation in CLEANSE_OPERATIONS:
            decision = self._decision(capture_removal_adapter, "capture", operation)
            self.assertIs(
                decision.status,
                RemovalDecisionStatus.REJECT_CONTRACT_PROTECTED,
                operation,
            )
        for operation in self._BOUNDARY:
            decision = self._decision(capture_removal_adapter, "capture", operation)
            self.assertIs(decision.status, RemovalDecisionStatus.UNSUPPORTED_BOUNDARY)
        for operation in self._NON_CLEANSE:
            self.assertIsNone(
                self._decision(capture_removal_adapter, "capture", operation)
            )

    def test_sabotage_allows_all_gameplay_cleanses(self) -> None:
        for operation in CLEANSE_OPERATIONS:
            decision = self._decision(
                sabotage_removal_adapter, "equipment_disable", operation
            )
            self.assertIs(decision.status, RemovalDecisionStatus.ALLOW, operation)
        for operation in self._BOUNDARY:
            decision = self._decision(
                sabotage_removal_adapter, "equipment_disable", operation
            )
            self.assertIs(decision.status, RemovalDecisionStatus.UNSUPPORTED_BOUNDARY)
        for operation in self._NON_CLEANSE:
            self.assertIsNone(
                self._decision(sabotage_removal_adapter, "equipment_disable", operation)
            )

    def test_false_report_has_no_special_cleanse_rule(self) -> None:
        for operation in CLEANSE_OPERATIONS:
            self.assertIsNone(
                self._decision(false_report_removal_adapter, "false_report", operation),
                operation,
            )
        for operation in self._BOUNDARY:
            decision = self._decision(
                false_report_removal_adapter, "false_report", operation
            )
            self.assertIs(decision.status, RemovalDecisionStatus.UNSUPPORTED_BOUNDARY)
        for operation in self._NON_CLEANSE:
            self.assertIsNone(
                self._decision(false_report_removal_adapter, "false_report", operation)
            )

    def test_intimidation_has_no_special_cleanse_rule(self) -> None:
        for operation in CLEANSE_OPERATIONS:
            self.assertIsNone(
                self._decision(
                    intimidation_removal_adapter, "intimidation", operation
                ),
                operation,
            )
        for operation in self._BOUNDARY:
            decision = self._decision(
                intimidation_removal_adapter, "intimidation", operation
            )
            self.assertIs(decision.status, RemovalDecisionStatus.UNSUPPORTED_BOUNDARY)
        for operation in self._NON_CLEANSE:
            self.assertIsNone(
                self._decision(intimidation_removal_adapter, "intimidation", operation)
            )

    def test_adapters_ignore_unrelated_states(self) -> None:
        for adapter in (
            capture_removal_adapter,
            sabotage_removal_adapter,
            false_report_removal_adapter,
            intimidation_removal_adapter,
        ):
            for operation in RemovalOperation:
                self.assertIsNone(self._decision(adapter, "disarm", operation))


class SpecialStateCleanseTests(unittest.TestCase):
    """威慑/伪报按普通减益规则净化（Q1=C / Q2=A）。"""

    _CASES = (
        ("ACTIVE", "ACTIVE", 1),
        ("COMMAND", "ACTIVE", 0),
        ("COMMAND", "PASSIVE", 1),
    )

    def _cleanse(self, state_id, source_type, cleanser_type, *, removable=None):
        battle = _battle()
        _apply(
            battle,
            state_id,
            skill_type=source_type,
            removable=removable,
        )
        removed = apply_cleanse_effects(
            battle.context,
            battle.systems,
            ["A1"],
            cleanse=CleanseSpec(),
            dispeller_skill_type=cleanser_type,
        )
        remaining = battle.context.states.find(owner_id="A1", state_id=state_id)
        return removed, remaining

    def test_intimidation_follows_debuff_rules(self) -> None:
        for source_type, cleanser_type, expected in self._CASES:
            with self.subTest(source=source_type, cleanser=cleanser_type):
                removed, remaining = self._cleanse(
                    "intimidation", source_type, cleanser_type
                )
                self.assertEqual(len(removed), expected)
                self.assertEqual(bool(remaining), expected == 0)

    def test_false_report_follows_debuff_rules(self) -> None:
        for source_type, cleanser_type, expected in self._CASES:
            with self.subTest(source=source_type, cleanser=cleanser_type):
                removed, remaining = self._cleanse(
                    "false_report", source_type, cleanser_type
                )
                self.assertEqual(len(removed), expected)
                self.assertEqual(bool(remaining), expected == 0)

    def test_explicit_false_still_vetoes_special_states(self) -> None:
        for state_id in ("intimidation", "false_report"):
            with self.subTest(state_id=state_id):
                removed, remaining = self._cleanse(
                    state_id, "ACTIVE", "PASSIVE", removable=False
                )
                self.assertEqual(removed, [])
                self.assertTrue(remaining)

    def test_legacy_ordinary_cleanse_is_engine_unsupported(self) -> None:
        for state_id in ("false_report", "intimidation"):
            with self.subTest(state_id=state_id):
                battle = _battle()
                _apply(battle, state_id, skill_type="ACTIVE")
                instance = battle.context.states.find(
                    owner_id="A1", state_id=state_id
                )[0]
                decision = battle.systems.state_removal_policy.evaluate_removal(
                    battle.context,
                    RemovalOperation.ORDINARY_CLEANSE,
                    instance,
                )
                self.assertIs(
                    decision.status, RemovalDecisionStatus.UNSUPPORTED_BOUNDARY
                )

    def test_capture_and_sabotage_keep_legacy_contracts(self) -> None:
        expected = {
            "capture": RemovalDecisionStatus.REJECT_CONTRACT_PROTECTED,
            "equipment_disable": RemovalDecisionStatus.ALLOW,
        }
        for state_id, status in expected.items():
            with self.subTest(state_id=state_id):
                battle = _battle()
                _apply(battle, state_id, skill_type="ACTIVE")
                instance = battle.context.states.find(
                    owner_id="A1", state_id=state_id
                )[0]
                decision = battle.systems.state_removal_policy.evaluate_removal(
                    battle.context,
                    RemovalOperation.ORDINARY_CLEANSE,
                    instance,
                )
                self.assertIs(decision.status, status)


class CleanseQuotaTests(unittest.TestCase):
    """max 只统计真正被移除的状态，受保护状态不占名额。"""

    def test_protected_state_does_not_consume_quota(self) -> None:
        battle = _battle()
        _apply(battle, "capture", skill_type="ACTIVE")
        _apply(battle, "disarm", skill_type="ACTIVE")

        removed = apply_cleanse_effects(
            battle.context,
            battle.systems,
            ["A1"],
            cleanse=CleanseSpec(max=1),
            dispeller_skill_type="ACTIVE",
        )

        self.assertEqual(len(removed), 1)
        self.assertTrue(
            battle.context.states.find(owner_id="A1", state_id="capture")
        )
        self.assertFalse(
            battle.context.states.find(owner_id="A1", state_id="disarm")
        )

    def test_quota_is_filled_from_eligible_states(self) -> None:
        battle = _battle()
        for state_id in ("capture", "disarm", "silence", "weakness"):
            _apply(battle, state_id, skill_type="ACTIVE")

        removed = apply_cleanse_effects(
            battle.context,
            battle.systems,
            ["A1"],
            cleanse=CleanseSpec(max=2),
            dispeller_skill_type="ACTIVE",
        )

        self.assertEqual(len(removed), 2)
        self.assertTrue(
            battle.context.states.find(owner_id="A1", state_id="capture")
        )
        remaining_debuffs = [
            item.state_id
            for item in battle.context.states.find(owner_id="A1")
            if item.state_id in ("disarm", "silence", "weakness")
        ]
        self.assertEqual(len(remaining_debuffs), 1)


if __name__ == "__main__":
    unittest.main()
