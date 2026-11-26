# -*- coding:utf-8 -*-
"""多候选状态选择（apply_type/apply_amounts/select_weights）回归。

- 坐断东南"随机获得 1 种状态、优先不同状态"：random + select_weights
  {owned:0, lacked:1}（全部已拥有回退均匀）；
- 鹰视狼顾"攻心或奇谋二选一"：候选对象逐状态参数覆盖；
- 溯江摇橹"计穷或震慑随机 1 种"。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config, parse_state_spec
from battle_arena.data_store import load_data_libraries
from battle_arena.runner import simulate


def _general(name: str, **extra) -> dict:
    general = {
        "name": name,
        "position": "COMMANDER",
        "troops": 100000,
        "attack": 200,
        "defense": 100,
        "speed": 200,
        "intelligence": 200,
    }
    general.update(extra)
    return general


def _battle(*, max_rounds: int, team_a: list[dict], skill_library: dict, seed: int = 1):
    config = parse_config(
        {
            "max_rounds": max_rounds,
            "skill_library": skill_library,
            "teams": [{"generals": team_a}, {"generals": [_general("乙")]}],
        }
    )
    battle = build_battle(config, seed=seed)
    battle.run()
    return battle


def _applied_state_ids(battle) -> list[str]:
    return [
        event.payload.get("state_id")
        for event in battle.context.event_bus.history
        if event.event_type.name == "STATE_APPLIED"
    ]


# 探针：每回合行动开始对自身随机施加 1 种状态。
def _pick_skill(skill_id: str, *, candidates: list, **extra) -> dict:
    action = {
        "type": "state",
        "target": "SELF",
        "apply_type": "random",
        "apply_amounts": 1,
        "state_ids": candidates,
        "duration": 9,
        "removable": True,
    }
    action.update(extra)
    return {
        "id": skill_id,
        "name": "随机施加探针",
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {
                "event": "PRE_BATTLE_SKILL",
                "chance": 1.0,
                "actions": [action],
            }
        ],
    }


class RandomPickTests(unittest.TestCase):
    def _run(self, skill: dict, skill_id: str, *, rounds: int = 3):
        return _battle(
            max_rounds=rounds,
            team_a=[_general("甲", carried_skills=[skill_id])],
            skill_library={skill_id: skill},
        )

    def test_random_single_applies_exactly_one(self) -> None:
        skill = _pick_skill(
            "probe_pick", candidates=["combo", "insight", "first_strike"]
        )
        battle = self._run(skill, "probe_pick")
        picked = [
            s
            for s in _applied_state_ids(battle)
            if s in ("combo", "insight", "first_strike")
        ]
        self.assertEqual(len(picked), 1)
        self.assertIn(picked[0], ("combo", "insight", "first_strike"))

    def test_prefer_lacked_skips_owned(self) -> None:
        skill = _pick_skill(
            "probe_pick_lacked",
            candidates=["combo", "insight", "first_strike"],
            select_weights={"owned": 0, "lacked": 1},
        )
        battle = self._run(skill, "probe_pick_lacked")
        picked = [
            s
            for s in _applied_state_ids(battle)
            if s in ("combo", "insight", "first_strike")
        ]
        self.assertEqual(len(picked), 1)

        # 手动注入持有状态后掷骰 30 次：owned 永不被选中，其余均匀出现。
        from battle_arena.action_executor import ActionExecutor

        context = battle.context
        spec = parse_state_spec(skill["triggers"][0]["actions"][0], "$.probe")
        self.assertEqual(len(spec.state_candidates), 3)
        executor = ActionExecutor(context, battle.systems)
        owner = context.units["A1"]
        target_id = picked[0]
        inject_counter = [0]

        def _inject(state_id: str) -> None:
            from sgs_v2.battle_core.state_instance import StateInstance
            from sgs_v2.battle_core.state_runtime_params import (
                EmptyStateRuntimeParams,
            )

            inject_counter[0] += 1
            context.states.add(
                StateInstance(
                    instance_id=f"probe_owned_{state_id}_{inject_counter[0]}",
                    state_id=state_id,
                    owner_id=owner.unit_id,
                    source_id=owner.unit_id,
                    source_skill_id="probe_owned",
                    applied_round=9,
                    applied_phase="ROUND_START",
                    runtime_params=EmptyStateRuntimeParams(),
                )
            )

        _inject(target_id)
        chosen = []
        for _ in range(30):
            selected = executor._select_state_candidates(spec, owner)
            self.assertEqual(len(selected), 1)
            chosen.append(selected[0].state_id)
        self.assertNotIn(target_id, set(chosen))
        self.assertEqual(len(set(chosen)), 2)
        # 三个状态全部已拥有（owned 权重全 0）→ 回退均匀，三个都可能出现。
        for state_id in ("combo", "insight", "first_strike"):
            _inject(state_id)
        chosen_all = [
            executor._select_state_candidates(spec, owner)[0].state_id
            for _ in range(60)
        ]
        self.assertEqual(set(chosen_all), {"combo", "insight", "first_strike"})

    def test_object_candidates_keep_per_state_params(self) -> None:
        candidates = [
            {
                "state_id": "strategy_lifesteal",
                "rate": 0.07,
                "max_stacks": 2,
                "stack_mode": "accumulate",
                "removable": False,
            },
            {
                "state_id": "strategy_critical",
                "effect_chance": 0.07,
                "max_stacks": 2,
                "stack_mode": "accumulate",
                "removable": False,
            },
        ]
        skill = _pick_skill("probe_pick_params", candidates=candidates)
        battle = self._run(skill, "probe_pick_params")
        payloads = {
            event.payload.get("state_id"): event.payload.get("runtime_params")
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("state_id")
            in ("strategy_lifesteal", "strategy_critical")
        }
        self.assertEqual(len(payloads), 1)
        (state_id, params) = next(iter(payloads.items()))
        if state_id == "strategy_lifesteal":
            ratio = params.get("ratio") or {}
            self.assertEqual(
                (ratio.get("numerator"), ratio.get("denominator")), (7, 100)
            )
        else:
            # strategy_critical：effect_chance 落在 chance 字段（累积模式合并）。
            self.assertAlmostEqual(params.get("chance"), 0.07, places=6)

    def test_sequential_default_applies_first_n(self) -> None:
        skill = _pick_skill(
            "probe_seq",
            candidates=["combo", "insight"],
            apply_type="sequential",
            apply_amounts=2,
        )
        battle = self._run(skill, "probe_seq")
        picked = [
            s
            for s in _applied_state_ids(battle)
            if s in ("combo", "insight")
        ]
        self.assertEqual(picked, ["combo", "insight"])


class DataMigrationTests(unittest.TestCase):
    """坐断东南 / 鹰视狼顾 / 溯江摇橹 数据口径回归。"""

    def test_zuo_duan_picks_one_and_prefers_lacked(self) -> None:
        skill = load_data_libraries().skills["zuo_duan_dong_nan"]
        battle = _battle(
            max_rounds=4,
            team_a=[
                _general(
                    "甲", carried_skills=["zuo_duan_dong_nan"], speed=200
                )
            ],
            skill_library={"zuo_duan_dong_nan": skill},
        )
        candidates = {"combo", "insight", "first_strike", "sure_hit", "defense_pierce"}
        picked = [s for s in _applied_state_ids(battle) if s in candidates]
        # 4 回合普攻触发 → 每次恰好 1 个；状态 duration 2 覆盖相邻回合，
        # prefer-lacked 保证相邻两次不同（隔回合上一状态到期后可复得）。
        self.assertEqual(len(picked), 4)
        for state_id in picked:
            self.assertIn(state_id, candidates)
        for prev, curr in zip(picked, picked[1:]):
            self.assertNotEqual(prev, curr)

    def test_ying_shi_picks_one_of_two(self) -> None:
        skill = load_data_libraries().skills["ying_shi_lang_gu"]
        battle = _battle(
            max_rounds=3,
            team_a=[
                _general(
                    "甲", carried_skills=["ying_shi_lang_gu"], speed=200
                )
            ],
            skill_library={"ying_shi_lang_gu": skill},
        )
        candidates = {"strategy_lifesteal", "strategy_critical"}
        picked = [
            (event.round_no, event.payload.get("state_id"))
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("state_id") in candidates
            and event.round_no >= 1
        ]
        # 战前主将分支固定施加奇谋；回合内触发（80%）每回合恰好 1 个。
        self.assertLessEqual(len(picked), 3)
        for _, state_id in picked:
            self.assertIn(state_id, candidates)

    def test_su_jiang_picks_silence_or_stun(self) -> None:
        skill = load_data_libraries().skills["su_jiang_yao_lu"]
        battle = _battle(
            max_rounds=5,
            team_a=[
                _general("甲", carried_skills=["su_jiang_yao_lu"], speed=200)
            ],
            skill_library={"su_jiang_yao_lu": skill},
        )
        picked = [
            s
            for s in _applied_state_ids(battle)
            if s in ("silence", "stun")
        ]
        self.assertLessEqual(len(picked), 5)
        self.assertTrue(all(s in ("silence", "stun") for s in picked))


class ConfigValidationTests(unittest.TestCase):
    def _assert_config_error(self, action: dict, team=None) -> None:
        skill = {
            "id": "probe_invalid",
            "name": "非法探针",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [action]}
            ],
        }
        with self.assertRaises(Exception) as ctx:
            _battle(
                max_rounds=1,
                team_a=[_general("甲", carried_skills=["probe_invalid"])],
                skill_library={"probe_invalid": skill},
            )
        from battle_arena.config import ConfigError

        self.assertIsInstance(ctx.exception, ConfigError)

    def test_state_ids_rejects_state_id(self) -> None:
        self._assert_config_error(
            {
                "type": "state",
                "state_id": "combo",
                "state_ids": ["combo", "insight"],
                "target": "SELF",
            }
        )

    def test_apply_amounts_rejects_overflow(self) -> None:
        self._assert_config_error(
            {
                "type": "state",
                "target": "SELF",
                "apply_type": "random",
                "apply_amounts": 3,
                "state_ids": ["combo", "insight"],
            }
        )

    def test_select_weights_rejects_negative(self) -> None:
        self._assert_config_error(
            {
                "type": "state",
                "target": "SELF",
                "apply_type": "random",
                "select_weights": {"owned": -1, "lacked": 1},
                "state_ids": ["combo", "insight"],
            }
        )


if __name__ == "__main__":
    unittest.main()
