# -*- coding:utf-8 -*-
"""状态名（中文 ↔ state_id）对照与可施加性测试。

保证教程里的对照表与引擎官方目录、框架 JSON 入口三者一致：
- 官方目录中的每个状态，要么能通过 JSON 施加成功，要么给出明确的"暂不支持"报错；
- 每个状态都有明确的 buff / debuff 归属（供驱散使用）。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config
from battle_arena.custom_skills import CustomSkillError, build_apply_state_effect
from battle_arena.damage_rules import ArenaModifierParams
from battle_arena.removability import BUFF_STATE_IDS, DEBUFF_STATE_IDS, state_side

from sgs_v2.battle_core.official_state_catalog import OFFICIAL_STATE_CATALOG

CONTINUOUS_STATE_IDS = (
    "burn",
    "flood",
    "poison",
    "rout",
    "sandstorm",
    "rebellion",
)
ARENA_STATE_IDS = (
    "arena_outgoing_up",
    "arena_outgoing_down",
    "arena_incoming_up",
    "arena_incoming_down",
    "arena_final_up",
    "arena_final_down",
    "arena_final_incoming_up",
    "arena_final_incoming_down",
)
ACTIVATION_STATE_IDS = (
    "arena_activation_up",
    "arena_activation_down",
)
# 暂未开放 JSON 入口的状态。cleave（群攻）与 damage_share（伤害分担）已于
# 2026-11-24 开放，并入 APPLICABLE_STATE_IDS。
UNSUPPORTED_STATE_IDS = (
    "damage_split",
)
# 分担者 = 施加该状态的单位：需要施加者 ≠ 持有者，探针改为甲给队友乙施加。
ALLY_TARGET_STATE_IDS = ("guard", "damage_share")
APPLICABLE_STATE_IDS = tuple(
    entry.state_id.value
    for entry in OFFICIAL_STATE_CATALOG
    if entry.state_id.value not in UNSUPPORTED_STATE_IDS
)


def state_probe_config(state_id: str) -> dict:
    """1v1：甲用主动战法给自己施加指定状态（1 回合内必定结算）。

    guard 例外：援护需要施加者 ≠ 持有者，改为甲给队友乙施加。
    """

    applied: dict = {"state_id": state_id, "expires_round": 2}
    base_state = (
        state_id[: -len("_prepared")] if state_id.endswith("_prepared") else state_id
    )
    if base_state in CONTINUOUS_STATE_IDS:
        applied["continuous_damage_coefficient"] = 0.3
    if state_id.endswith("_prepared"):
        # “预备”形态：需要转换回合；持续伤害另需系数。
        applied["convert_round"] = 1
    if base_state in ("first_aid", "recuperation"):
        applied["heal_coefficient"] = 0.1
    elif base_state in ARENA_STATE_IDS or base_state in ACTIVATION_STATE_IDS:
        applied["rate"] = 0.1
    if state_id == "guard":
        applied["dispel_chance"] = 0.0
    if state_id == "damage_share":
        applied["rate"] = 0.15
    target_mode = (
        "SINGLE_RANDOM_ALLY" if state_id in ALLY_TARGET_STATE_IDS else "SELF"
    )
    team_a = [
        {
            "name": "甲",
            "position": "COMMANDER",
            "troops": 5000,
            "attack": 200,
            "defense": 100,
            "speed": 100,
            "inherent_skill": {
                "id": f"probe_{state_id}",
                "type": "ACTIVE",
                "activation_chance": 1.0,
                "target": target_mode,
                "apply_states": [applied],
            },
        }
    ]
    if state_id in ALLY_TARGET_STATE_IDS:
        team_a.append({
            "name": "队友",
            "position": "DEPUTY_1",
            "troops": 5000,
            "attack": 100,
            "defense": 100,
            "speed": 100,
        })
    return {
        "max_rounds": 1,
        "teams": [
            {"generals": team_a},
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


class StateCatalogTests(unittest.TestCase):
    def test_documented_state_ids_partition_the_official_catalog(self) -> None:
        official = {entry.state_id.value for entry in OFFICIAL_STATE_CATALOG}
        documented = set(APPLICABLE_STATE_IDS) | set(UNSUPPORTED_STATE_IDS)

        self.assertEqual(official, documented)
        self.assertEqual(len(APPLICABLE_STATE_IDS), len(set(APPLICABLE_STATE_IDS)))

    def test_every_applicable_state_id_can_be_applied(self) -> None:
        for state_id in APPLICABLE_STATE_IDS:
            with self.subTest(state_id=state_id):
                battle = build_battle(
                    parse_config(state_probe_config(state_id)), seed=1
                )
                battle.run()
                applied = any(
                    event.event_type.name == "STATE_APPLIED"
                    and event.payload.get("state_id") == state_id
                    and (
                        event.payload.get("owner_id") == "A1"
                        # guard / damage_share 的施加者 ≠ 持有者：探针由甲施加给队友。
                        or state_id in ALLY_TARGET_STATE_IDS
                    )
                    for event in battle.context.event_bus.history
                )
                self.assertTrue(applied, f"状态 {state_id} 没有被施加")

    def test_unsupported_state_ids_raise_clear_errors(self) -> None:
        for state_id in UNSUPPORTED_STATE_IDS:
            with self.subTest(state_id=state_id):
                # v4.81：不支持的状态在施加时构建引擎参数报错
                #（build_apply_state_effect → _state_params）。
                config = parse_config(state_probe_config(state_id))
                spec = config.teams[0].generals[0].inherent_skill
                with self.assertRaisesRegex(CustomSkillError, "暂不支持"):
                    build_apply_state_effect(
                        spec.states[0],
                        owner_id="A1",
                        source_id="A1",
                        source_skill_id=spec.skill_id,
                    )

    def test_every_official_state_has_a_dispel_side(self) -> None:
        missing = [
            entry.state_id.value
            for entry in OFFICIAL_STATE_CATALOG
            if state_side(entry.state_id.value) is None
        ]
        self.assertEqual(missing, [])

    def test_debuff_states_use_official_text_classification(self) -> None:
        # 官方文本标注为"减益"的状态
        for state_id in ("ambush", "chain_link"):
            self.assertEqual(state_side(state_id), "debuff")
        for state_id in ("insight", "barrier", "sure_hit", "combo"):
            self.assertEqual(state_side(state_id), "buff")
        for state_id in ("burn", "disarm", "silence", "false_report"):
            self.assertEqual(state_side(state_id), "debuff")

    def test_arena_modifier_side_is_fixed_by_state_id(self) -> None:
        expected = {
            "arena_outgoing_up": "buff",
            "arena_outgoing_down": "debuff",
            "arena_incoming_up": "debuff",
            "arena_incoming_down": "buff",
            "arena_final_up": "buff",
            "arena_final_down": "debuff",
            "arena_final_incoming_up": "debuff",
            "arena_final_incoming_down": "buff",
            "arena_activation_up": "buff",
            "arena_activation_down": "debuff",
        }
        for state_id, side in expected.items():
            with self.subTest(state_id=state_id):
                self.assertEqual(state_side(state_id), side)
                # 方向由 state_id 决定，与参数正负无关
                self.assertEqual(state_side(state_id, ArenaModifierParams(0.2)), side)

        # 旧式有符号状态仍按 rate 判定（受到侧符号相反）
        self.assertEqual(
            state_side("arena_outgoing_mod", ArenaModifierParams(0.2)), "buff"
        )
        self.assertEqual(
            state_side("arena_outgoing_mod", ArenaModifierParams(-0.2)), "debuff"
        )
        self.assertEqual(
            state_side("arena_incoming_mod", ArenaModifierParams(0.2)), "debuff"
        )
        self.assertEqual(
            state_side("arena_incoming_mod", ArenaModifierParams(-0.2)), "buff"
        )

    def test_directional_arena_states_can_be_applied(self) -> None:
        for state_id in ARENA_STATE_IDS + ACTIVATION_STATE_IDS:
            with self.subTest(state_id=state_id):
                battle = build_battle(
                    parse_config(state_probe_config(state_id)), seed=1
                )
                battle.run()
                applied = any(
                    event.event_type.name == "STATE_APPLIED"
                    and event.payload.get("state_id") == state_id
                    and event.payload.get("owner_id") == "A1"
                    for event in battle.context.event_bus.history
                )
                self.assertTrue(applied, f"状态 {state_id} 没有被施加")

    def test_buff_and_debuff_sets_are_disjoint(self) -> None:
        self.assertFalse(BUFF_STATE_IDS & DEBUFF_STATE_IDS)


if __name__ == "__main__":
    unittest.main()
