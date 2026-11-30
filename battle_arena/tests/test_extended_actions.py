# -*- coding:utf-8 -*-
"""扩展动作与触发器的框架测试。"""

from __future__ import annotations

import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena.action_specs import AttributeActionSpec
from sgs_v2.battle_core.effects import ApplyStateEffect
from sgs_v2.battle_core.rule_hooks import RoundEndHook, RoundStartHook, UnitActionEndHook
from sgs_v2.battle_core.stage7_state_params import PeriodicRecoveryStateParams
from sgs_v2.battle_core.state_definition import StateDefinition
from sgs_v2.battle_core.trigger_system import (
    ROUND_END_TRIGGER_TAG,
    ROUND_START_TRIGGER_TAG,
    UNIT_ACTION_END_TRIGGER_TAG,
    UNIT_ACTION_START_TRIGGER_TAG,
)

SAMPLES = Path(__file__).resolve().parents[1] / "samples"


def _config(skill=None) -> dict:
    general = {
        "name": "测试甲",
        "position": "COMMANDER",
        "troops": 1000,
        "attack": 100,
        "defense": 100,
        "speed": 100,
        "intelligence": 200,
    }
    if skill is not None:
        general["skills"] = [skill]
    return {
        "battle_id": "extended-actions",
        "max_rounds": 2,
        "teams": [
            {"team_id": "A", "generals": [general]},
            {
                "team_id": "B",
                "generals": [{
                    "name": "测试乙",
                    "position": "COMMANDER",
                    "troops": 1000,
                    "attack": 100,
                    "defense": 100,
                    "speed": 100,
                    "intelligence": 100,
                }],
            },
        ],
    }


def _trigger_skill(event: str, skill_id: str, *, trigger_round: int | None = None) -> dict:
    trigger = {
        "event": event,
        "actions": [
            {
                "type": "state",
                "state_id": "insight",
                "target": "SELF",
                "duration": 1,
            }
        ],
    }
    if trigger_round is not None:
        trigger["trigger_round"] = trigger_round
    return {
        "id": skill_id,
        "type": "COMMAND",
        "target": "SELF",
        "triggers": [trigger],
    }


class ExtendedActionTests(unittest.TestCase):
    def test_percent_attribute_action_changes_live_attribute(self) -> None:
        battle = build_battle(_config())
        actor = battle.context.get_unit("A1")
        target = battle.context.get_unit("B1")
        battle.systems.action_executor.execute(
            [
                AttributeActionSpec(
                    target_mode="SINGLE_DETERMINISTIC_ENEMY",
                    attribute="intelligence",
                    amount=-0.2,
                    mode="percent",
                    duration_rounds=2,
                )
            ],
            actor=actor,
            source_skill_id="test_attribute",
        )
        self.assertAlmostEqual(
            battle.systems.attribute_system.get_intelligence(
                battle.context, target
            ),
            80.0,
        )

    def test_battle_start_and_round_start_vigilance_stack_uses(self) -> None:
        battle = build_battle(_config({
            "id": "vigilance_trigger",
            "type": "COMMAND",
            "target": "SELF",
            "triggers": [
                {
                    "event": "BATTLE_START",
                    "actions": [{
                        "type": "group",
                        "target": "SELF",
                        "actions": [{
                            "type": "state",
                            "state_id": "vigilance",
                            "uses": 2,
                            "rate": 0.4,
                            "duration": 3,
                        }],
                    }],
                },
                {
                    "event": "ROUND_START",
                    "chance": 1.0,
                    "max_fires": 1,
                    "actions": [{
                        "type": "group",
                        "target": "SELF",
                        "actions": [{
                            "type": "state",
                            "state_id": "vigilance",
                            "uses": 1,
                            "rate": 0.4,
                            "duration": 3,
                        }],
                    }],
                },
            ],
        }))
        triggers = battle.systems.skill_trigger_system
        triggers.on_battle_start()
        states = battle.context.states.find(
            owner_id="A1", state_id="vigilance"
        )
        self.assertEqual(states[-1].runtime_params.remaining_uses, 2)
        battle.context.current_round = 1
        triggers.on_round_start(1)
        states = battle.context.states.find(
            owner_id="A1", state_id="vigilance"
        )
        self.assertEqual(states[-1].runtime_params.remaining_uses, 3)


    def test_before_enemy_commander_action_attacks_all_slower_enemies(self) -> None:
        skill = {
            "id": "test_before_action_attack",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "ENEMY_COMMANDER_BEFORE_ACTION",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "normal_attack",
                            "target": "ALL_ENEMIES_SPEED_BELOW_SELF",
                        }
                    ],
                }
            ],
        }
        battle = build_battle(
            {
                "battle_id": "all-slower-enemies",
                "max_rounds": 1,
                "teams": [
                    {
                        "team_id": "A",
                        "generals": [
                            {
                                "name": "甲",
                                "position": "COMMANDER",
                                "troops": 1000,
                                "attack": 100,
                                "defense": 100,
                                "speed": 200,
                                "intelligence": 100,
                                "skills": [skill],
                            }
                        ],
                    },
                    {
                        "team_id": "B",
                        "generals": [
                            {
                                "name": "乙",
                                "position": "COMMANDER",
                                "troops": 1000,
                                "attack": 100,
                                "defense": 100,
                                "speed": 100,
                                "intelligence": 100,
                            },
                            {
                                "name": "丙",
                                "position": "DEPUTY_1",
                                "troops": 1000,
                                "attack": 100,
                                "defense": 100,
                                "speed": 90,
                                "intelligence": 100,
                            },
                            {
                                "name": "丁",
                                "position": "DEPUTY_2",
                                "troops": 1000,
                                "attack": 100,
                                "defense": 100,
                                "speed": 80,
                                "intelligence": 100,
                            },
                        ],
                    },
                ],
            },
            seed=1,
        )
        battle.context.current_round = 1
        battle.systems.skill_trigger_system.on_before_action_start(
            battle.context, battle.context.get_unit("B1")
        )

        attacked = [
            event.target_id
            for event in battle.context.event_bus.history
            if event.event_type.name == "NORMAL_ATTACK"
            and event.actor_id == "A1"
        ]
        self.assertEqual(attacked, ["B1", "B2", "B3"])

    def test_unit_action_end_json_trigger_fires(self) -> None:
        battle = build_battle(
            _config(_trigger_skill("UNIT_ACTION_END", "test_unit_action_end"))
        )
        battle.run()
        applied = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("state_id") == "insight"
            and event.payload.get("source_skill_id") == "test_unit_action_end"
        ]
        self.assertTrue(applied)
        self.assertEqual(applied[0].target_id, "A1")

    def test_round_end_json_trigger_fires(self) -> None:
        battle = build_battle(
            _config(_trigger_skill("ROUND_END", "test_round_end"))
        )
        battle.run()
        applied = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("state_id") == "insight"
            and event.payload.get("source_skill_id") == "test_round_end"
        ]
        self.assertTrue(applied)
        self.assertEqual(applied[0].target_id, "A1")

    def test_unit_action_end_state_tag_triggers(self) -> None:
        battle = build_battle(_config())
        context = battle.context
        context.current_round = 1
        context.current_phase = "UNIT_ACTION_END"
        context.get_unit("A1").troops = 900
        state_id = "test_unit_action_end_tag_state"
        context.states.register_definition(
            StateDefinition(
                state_id=state_id,
                name="行动结束测试状态",
                tags=frozenset({UNIT_ACTION_END_TRIGGER_TAG}),
                runtime_params_type=PeriodicRecoveryStateParams,
            )
        )
        battle.systems.effect_executor.execute(
            context,
            ApplyStateEffect(
                state_id=state_id,
                owner_id="A1",
                source_id="A1",
                source_skill_id="test_tag_skill",
                runtime_params=PeriodicRecoveryStateParams(amount=10),
            ),
        )
        result = battle.systems.rule_hook_system.process(
            context, UnitActionEndHook(round_no=1, actor_id="A1")
        )
        self.assertTrue(result.effect_results)

    def test_round_end_state_tag_triggers(self) -> None:
        battle = build_battle(_config())
        context = battle.context
        context.current_round = 1
        context.current_phase = "ROUND_END"
        context.get_unit("A1").troops = 900
        state_id = "test_round_end_tag_state"
        context.states.register_definition(
            StateDefinition(
                state_id=state_id,
                name="回合结束测试状态",
                tags=frozenset({ROUND_END_TRIGGER_TAG}),
                runtime_params_type=PeriodicRecoveryStateParams,
            )
        )
        battle.systems.effect_executor.execute(
            context,
            ApplyStateEffect(
                state_id=state_id,
                owner_id="A1",
                source_id="A1",
                source_skill_id="test_tag_skill",
                runtime_params=PeriodicRecoveryStateParams(amount=10),
            ),
        )
        result = battle.systems.rule_hook_system.process(
            context, RoundEndHook(round_no=1)
        )
        self.assertTrue(result.effect_results)

    def test_action_start_skill_trigger_precedes_state_trigger(self) -> None:
        battle = build_battle(
            _config(_trigger_skill("ALLY_ACTION_START", "test_action_start_skill"))
        )
        context = battle.context
        context.current_phase = "PRE_BATTLE"
        context.get_unit("A1").troops = 900
        state_id = "test_action_start_tag_state"
        context.states.register_definition(
            StateDefinition(
                state_id=state_id,
                name="行动开始测试状态",
                tags=frozenset({UNIT_ACTION_START_TRIGGER_TAG}),
                runtime_params_type=PeriodicRecoveryStateParams,
            )
        )
        battle.systems.effect_executor.execute(
            context,
            ApplyStateEffect(
                state_id=state_id,
                owner_id="A1",
                source_id="A1",
                source_skill_id="test_tag_skill",
                runtime_params=PeriodicRecoveryStateParams(amount=10),
            ),
        )
        battle.run()

        history = battle.context.event_bus.history
        skill_event = next(
            event
            for event in history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("state_id") == "insight"
            and event.payload.get("source_skill_id") == "test_action_start_skill"
        )
        state_event = next(
            event
            for event in history
            if event.event_type.name == "TROOPS_RECOVERED"
            and event.target_id == "A1"
        )
        self.assertLess(skill_event.sequence, state_event.sequence)

    def test_unit_action_end_trigger_is_skipped_after_finalization(self) -> None:
        raw = _config(_trigger_skill("UNIT_ACTION_END", "test_latched_end"))
        raw["teams"][0]["generals"][0]["attack"] = 10000
        raw["teams"][1]["generals"][0]["troops"] = 1
        battle = build_battle(raw)
        battle.run()
        applied = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("state_id") == "insight"
            and event.payload.get("source_skill_id") == "test_latched_end"
        ]
        self.assertFalse(applied)

    def test_trigger_round_limits_skill_trigger(self) -> None:
        raw = _config(
            _trigger_skill(
                "ROUND_START", "test_trigger_round", trigger_round=2
            )
        )
        raw["max_rounds"] = 2
        battle = build_battle(raw)
        battle.run()
        applied = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("state_id") == "insight"
            and event.payload.get("source_skill_id") == "test_trigger_round"
        ]
        self.assertTrue(applied)
        self.assertTrue(all(event.round_no == 2 for event in applied))

    def test_unit_action_start_json_trigger_fires_for_all_units(self) -> None:
        raw = _config(
            _trigger_skill("UNIT_ACTION_START", "test_generic_action_start")
        )
        raw["max_rounds"] = 1
        raw["teams"][0]["generals"][0]["attack"] = 1
        raw["teams"][1]["generals"][0]["troops"] = 10000
        raw["teams"][1]["generals"][0]["defense"] = 10000
        battle = build_battle(raw)
        context = battle.context
        context.current_round = 1
        context.current_phase = "UNIT_ACTION_START"
        battle.systems.skill_trigger_system.on_action_start_states(
            context, context.get_unit("A1")
        )
        battle.systems.skill_trigger_system.on_action_start_states(
            context, context.get_unit("B1")
        )
        applied = [
            event
            for event in context.event_bus.history
            if event.event_type.name in ("STATE_APPLIED", "STATE_REFRESHED")
            and event.payload.get("state_id") == "insight"
        ]
        # v4.62 重施规则：洞察不可叠加、不可刷新——两次调用都命中同一
        # 持有者 A1 的触发器，第二次施加判定无效。
        self.assertEqual(len(applied), 1)
        rejected = [
            event
            for event in context.event_bus.history
            if event.event_type.name == "STATE_APPLICATION_REJECTED"
            and event.payload.get("state_id") == "insight"
            and event.payload.get("reason") == "REAPPLY_ALREADY_HELD"
        ]
        self.assertEqual(len(rejected), 1)

    def test_self_action_start_json_trigger_fires_only_for_owner(self) -> None:
        raw = _config(
            _trigger_skill("SELF_ACTION_START", "test_self_action_start")
        )
        raw["max_rounds"] = 1
        battle = build_battle(raw)
        battle.run()
        applied = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("state_id") == "insight"
            and event.payload.get("source_skill_id") == "test_self_action_start"
        ]
        self.assertEqual(len(applied), 1)

    def test_round_start_state_trigger_round_filters_round(self) -> None:
        battle = build_battle(_config())
        context = battle.context
        context.current_round = 1
        context.current_phase = "PRE_BATTLE"
        context.get_unit("A1").troops = 900
        state_id = "test_round_start_trigger_round_state"
        context.states.register_definition(
            StateDefinition(
                state_id=state_id,
                name="回合触发测试状态",
                tags=frozenset({ROUND_START_TRIGGER_TAG}),
                runtime_params_type=PeriodicRecoveryStateParams,
            )
        )
        battle.systems.effect_executor.execute(
            context,
            ApplyStateEffect(
                state_id=state_id,
                owner_id="A1",
                source_id="A1",
                source_skill_id="test_tag_skill",
                trigger_round=2,
                expires_round=2,
                expires_phase="ROUND_END",
                runtime_params=PeriodicRecoveryStateParams(amount=10),
            ),
        )
        first = battle.systems.rule_hook_system.process(
            context, RoundStartHook(round_no=1)
        )
        self.assertFalse(first.effect_results)
        context.current_round = 2
        second = battle.systems.rule_hook_system.process(
            context, RoundStartHook(round_no=2)
        )
        self.assertTrue(second.effect_results)

    def test_fugui_qi_sample_runs_active_skills_and_triggers(self) -> None:
        battle = build_battle(SAMPLES / "fugui_qi.json", seed=1)
        battle.run()
        skill_ids = {record.skill_id for record in battle.scheduler.records}
        expected = {
            "jie_li_zuo_mou",
            "gua_gu_liao_du",
            "duo_hun_xie_po",
            "shang_bing_fa_mou",
            "shen_ji_mo_ce",
            "ling_ji_yi_dong",
            "lu_li_tong_xin",
        }
        self.assertTrue(expected <= skill_ids, expected - skill_ids)
        applied = {
            (event.payload.get("state_id"), event.payload.get("source_skill_id"))
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
        }
        for pair in (
            ("vigilance", "ji_jian_xian_shi"),
            ("disarm", "ji_jian_xian_shi"),
            ("strategy_lifesteal", "jing_tian_wei_di"),
            ("runtime_attribute_bonus", "duo_hun_xie_po"),
            ("confusion", "shen_ji_mo_ce"),
        ):
            self.assertIn(pair, applied)


if __name__ == "__main__":
    unittest.main()
