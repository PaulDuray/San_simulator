# -*- coding:utf-8 -*-
"""v4.83 框架：steal 逐目标分支（on_target_success/fail_actions + fail_chance）
与 percent 偷取、state 动作 rate_per_stack 层数加成。"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import build_battle  # noqa: E402
from battle_arena.config import (  # noqa: E402
    ConfigError,
    parse_config,
    parse_state_spec,
)

_SPECIAL = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))["special_states"]


def _g(name, speed=100, attack=200, defense=200, intelligence=200, **extra):
    base = {"name": name, "attack": attack, "defense": defense,
            "speed": speed, "intelligence": intelligence}
    base.update(extra)
    return base


_MARK = {"state_id": "cao_quan_mark", "target": "SELF", "duration": 99,
         "stack_mode": "instance", "max_stacks": 99, "removable": False}

_FAIL_HIT = [{
    "type": "group",
    "target": "SINGLE_HIGHEST_COMBAT_TOTAL_TEAM",
    "target_as_actor": True,
    "actions": [{
        "type": "damage", "target": "TRIGGER_TARGET",
        "damage_type": "HIGHER_OF_ATTACK_AND_INTELLIGENCE",
        "coefficient": 0.8,
        "scaling": {"attribute": "HIGHER_OF_ATTACK_AND_INTELLIGENCE",
                    "a": 0, "b": 500, "c": 1},
    }],
}]


def _battle(actions, *, rounds=2, seed=9, enemy_count=2):
    enemies = [
        _g(f"敌{i}", speed=300 + i)
        for i in range(1, enemy_count + 1)
    ]
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": {"probe": {
            "id": "probe", "type": "COMMAND", "target": "SELF",
            "triggers": [{"event": "ACTION_START_SKILLS", "chance": 1.0,
                          "actions": actions}],
        }},
        "special_states": _SPECIAL,
        "teams": [
            {"generals": [_g("甲", speed=50, inherent_skill="probe")]},
            {"generals": [
                {"name": e["name"], "position":
                 "COMMANDER" if i == 0 else "DEPUTY_1", **e}
                for i, e in enumerate(enemies)
            ]},
        ],
    })
    return build_battle(config, seed=seed)


class StealBranchTests(unittest.TestCase):
    """steal 三键：成功接续 / 失败接续 / fail_chance。"""

    def test_success_actions_treat_stolen_target(self) -> None:
        # chance 1.0：每个目标都成功 → 都被治疗（TROOPS_RECOVERED）。
        actions = [{
            "type": "steal", "target": "FIXED_ALL_ENEMIES",
            "attributes": "combat", "amount": 0.03, "mode": "percent",
            "duration": 99, "chance": 1.0,
            "on_target_success_actions": [
                {"type": "recovery", "target": "TRIGGER_TARGET",
                 "heal_coefficient": 0.5, "attribute": "INTELLIGENCE"},
            ],
        }]
        battle = _battle(actions, rounds=2)
        # 甲高攻 → 普攻削敌 → 第 2 回合治疗量 >0 才发 TROOPS_RECOVERED。
        battle = _battle(actions, rounds=2)
        battle.run()
        healed = [
            e for e in battle.context.event_bus.history
            if e.event_type.name == "TROOPS_RECOVERED"
        ]
        self.assertGreaterEqual(len(healed), 1, "成功目标被治疗（掉血后量 >0）")

    def test_fail_actions_hit_with_highest_ally(self) -> None:
        # chance 0：全部失败 → 每个失败敌军被"我方四维和最高者"打一次。
        actions = [{
            "type": "steal", "target": "FIXED_ALL_ENEMIES",
            "attributes": "combat", "amount": 0.03, "mode": "percent",
            "duration": 99, "chance": 0.0,
            "on_target_fail_actions": _FAIL_HIT,
            "fail_chance": 1.0,
        }]
        battle = _battle(actions, enemy_count=2, rounds=1)
        battle.run()
        hits = [
            e for e in battle.context.event_bus.history
            if e.event_type.name == "DAMAGE_DEALT"
            and (e.payload or {}).get("source_skill_id") == "probe"
        ]
        self.assertEqual(len(hits), 2, "两个失败敌军各一次惩罚攻击")
        self.assertTrue(all(e.actor_id == "A1" for e in hits),
                        "执行者 = 我方四维和最高者（含施法者本人）")

    def test_fail_chance_gates_branch(self) -> None:
        # fail_chance 0：失败分支不执行。
        actions = [{
            "type": "steal", "target": "FIXED_ALL_ENEMIES",
            "attributes": "combat", "amount": 0.03, "mode": "percent",
            "duration": 99, "chance": 0.0,
            "on_target_fail_actions": _FAIL_HIT,
            "fail_chance": 0.0,
        }]
        battle = _battle(actions)
        battle.run()
        hits = [
            e for e in battle.context.event_bus.history
            if e.event_type.name == "DAMAGE_DEALT"
            and (e.payload or {}).get("source_skill_id") == "probe"
        ]
        self.assertEqual(hits, [], "fail_chance 0 不执行失败分支")

    def test_percent_mode_steals_ratio(self) -> None:
        # percent：amount 0.03 按目标原始值冻结基数（战报行"原始值…的3.0%"）。
        actions = [{
            "type": "steal", "target": "FIXED_ALL_ENEMIES",
            "attributes": "combat", "amount": 0.03, "mode": "percent",
            "duration": 99, "chance": 1.0,
        }]
        battle = _battle(actions, rounds=1)
        battle.run()
        # percent 偷取的属性状态带冻结基数——从施加事件 payload 的参数核对
        #（战报由 report 层生成；这里直接验数据形状）。
        from sgs_v2.battle_core.state_runtime_params import (
            state_runtime_params_event_payload,
        )
        applied = [
            e for e in battle.context.event_bus.history
            if e.event_type.name == "STATE_APPLIED"
            and (e.payload or {}).get("state_id") == "runtime_attribute_bonus"
        ]
        self.assertTrue(applied, "percent 偷取产生了属性修饰状态")
        rp = applied[0].payload.get("runtime_params")
        base = rp.get("base_value") if isinstance(rp, dict) else getattr(rp, "base_value", None)
        mode = rp.get("mode") if isinstance(rp, dict) else getattr(rp, "mode", None)
        self.assertEqual(mode, "percent")
        self.assertTrue(base, "percent 实例带冻结基数（base_value）")

    def test_mode_rejects_unknown(self) -> None:
        raw = {"type": "steal", "target": "FIXED_ALL_ENEMIES",
               "attributes": "combat", "amount": 0.03, "mode": "ratio"}
        config = {
            "max_rounds": 1,
            "skill_library": {"probe": {
                "id": "probe", "type": "COMMAND", "target": "SELF",
                "triggers": [{"event": "ACTION_START_SKILLS", "chance": 1.0,
                              "actions": [raw]}],
            }},
            "teams": [
                {"generals": [_g("甲", speed=100, inherent_skill="probe")]},
                {"generals": [_g("敌", speed=50)]},
            ],
        }
        with self.assertRaisesRegex(ConfigError, "flat 或 percent"):
            parse_config(config)


class RatePerStackTests(unittest.TestCase):
    """state 动作 rate_per_stack：幅度 = rate + per_stack × 自身层数。"""

    def test_rate_scales_with_mark_stacks(self) -> None:
        # 战前叠 3 层标记 → final_up 实际幅度 = 0.1 + 0.02×3 = 0.16。
        actions = [
            {"type": "state", "state_id": "cao_quan_mark", "target": "SELF",
             "duration": 99, "stack_mode": "instance", "max_stacks": 99,
             "removable": False},
            {"type": "state", "state_id": "cao_quan_mark", "target": "SELF",
             "duration": 99, "stack_mode": "instance", "max_stacks": 99,
             "removable": False},
            {"type": "state", "state_id": "cao_quan_mark", "target": "SELF",
             "duration": 99, "stack_mode": "instance", "max_stacks": 99,
             "removable": False},
            {"type": "state", "state_id": "arena_final_up",
             "target": "SELF", "rate": 0.1, "duration": 99,
             "rate_per_stack": {"state_id": "cao_quan_mark",
                                 "per_stack": 0.02}},
        ]
        battle = _battle(actions)
        battle.run()
        applied = [
            e for e in battle.context.event_bus.history
            if e.event_type.name == "STATE_APPLIED"
            and (e.payload or {}).get("state_id") == "arena_final_up"
        ]
        self.assertTrue(applied)
        rp = applied[0].payload.get("runtime_params")
        rate = rp.get("rate") if isinstance(rp, dict) else getattr(rp, "rate")
        self.assertAlmostEqual(float(rate), 0.16)

    def test_zero_stacks_keeps_base(self) -> None:
        actions = [{
            "type": "state", "state_id": "arena_final_up",
            "target": "SELF", "rate": 0.1, "duration": 99,
            "rate_per_stack": {"state_id": "cao_quan_mark",
                                "per_stack": 0.02},
        }]
        battle = _battle(actions)
        battle.run()
        applied = [
            e for e in battle.context.event_bus.history
            if e.event_type.name == "STATE_APPLIED"
            and (e.payload or {}).get("state_id") == "arena_final_up"
        ]
        rp = applied[0].payload.get("runtime_params")
        rate = rp.get("rate") if isinstance(rp, dict) else getattr(rp, "rate")
        self.assertAlmostEqual(float(rate), 0.1)

    def test_parse_roundtrip(self) -> None:
        spec = parse_state_spec({
            "state_id": "arena_final_up", "rate": 0.1, "duration": 99,
            "rate_per_stack": {"state_id": "cao_quan_mark",
                                "per_stack": 0.02},
        }, "$.s")
        self.assertEqual(spec.rate_per_stack, ("cao_quan_mark", 0.02))


class BranchRoundConditionTests(unittest.TestCase):
    """v4.84：conditional 分支条件 min_round / max_round（与触发器级同口径）。"""

    _STACK = {"duration": 99, "stack_mode": "instance", "max_stacks": 99}

    def _battle(self, actions, *, rounds, special):
        config = parse_config({
            "max_rounds": rounds, "seed": 1,
            "skill_library": {"probe": {
                "id": "probe", "type": "COMMAND", "target": "SELF",
                "triggers": [{"event": "ACTION_START_SKILLS", "chance": 1.0,
                              "actions": actions}],
            }},
            "special_states": special,
            "teams": [
                {"generals": [_g("甲", speed=50,
                                 inherent_skill="probe")]},
                {"generals": [_g("敌", speed=60)]},
            ],
        })
        return build_battle(config, seed=1)

    @staticmethod
    def _marks(battle, state_id):
        return [
            e for e in battle.context.event_bus.history
            if e.event_type.name == "STATE_APPLIED"
            and (e.payload or {}).get("state_id") == state_id
        ]

    def test_branch_fallback_then_override(self) -> None:
        # rounds 1-3 命中 max_round 回退分支（执行模板 mark_a）；
        # round 4 命中 min_round 覆盖分支（overrides 改 state_id → mark_b）。
        special = {
            "mark_a": {"name": "标A", "side": "buff", "effects": []},
            "mark_b": {"name": "标B", "side": "buff", "effects": []},
        }
        cond = {
            "type": "conditional", "iterate": "SELF",
            "actions": [{"type": "state", "state_id": "mark_a",
                         "target": "SELF", **self._STACK}],
            "branches": [
                {"conditions": {"max_round": 3}, "retarget": True},
                {"conditions": {"min_round": 4}, "retarget": True,
                 "overrides": {"1": {"state_id": "mark_b"}}},
            ],
        }
        battle = self._battle([cond], rounds=4, special=special)
        battle.run()
        self.assertEqual(len(self._marks(battle, "mark_a")), 3,
                         "rounds 1-3 回退分支每回合 1 层")
        self.assertEqual(len(self._marks(battle, "mark_b")), 1,
                         "round 4 覆盖分支 1 层")

    def test_simple_form_conditions_all_group(self) -> None:
        # conditions 简单形式 + all 组内回合条件同样可用。
        special = {"mark_a": {"name": "标A", "side": "buff", "effects": []}}
        simple = {
            "type": "conditional", "iterate": "SELF",
            "conditions": {"all": [{"max_round": 2}]},
            "actions": [{"type": "state", "state_id": "mark_a",
                         "target": "SELF", **self._STACK}],
        }
        battle = self._battle([simple], rounds=3, special=special)
        battle.run()
        self.assertEqual(len(self._marks(battle, "mark_a")), 2,
                         "仅前 2 回合各 1 次")

    def test_invalid_round_values_rejected(self) -> None:
        special = {"mark_a": {"name": "标A", "side": "buff", "effects": []}}
        for key in ("min_round", "max_round"):
            for bad in (0, -1, "x"):
                actions = [{
                    "type": "conditional", "iterate": "SELF",
                    "conditions": {key: bad},
                    "actions": [{"type": "state", "state_id": "mark_a",
                                 "target": "SELF", **self._STACK}],
                }]
                with self.assertRaises(ConfigError, msg=f"{key}={bad!r}"):
                    self._battle(actions, rounds=1, special=special)


class StealArrayTargetTests(unittest.TestCase):
    """v4.84：steal 支持数组目标（与 group 同原语，条目按声明顺序拼接）。"""

    def _battle(self, target_raw, *, rounds=1, enemy_count=2):
        enemies = [
            _g(f"敌{i}", speed=300 + i)
            for i in range(1, enemy_count + 1)
        ]
        config = parse_config({
            "max_rounds": rounds, "seed": 5,
            "skill_library": {"probe": {
                "id": "probe", "type": "COMMAND", "target": "SELF",
                "triggers": [{"event": "ACTION_START_SKILLS", "chance": 1.0,
                              "actions": [{
                                  "type": "steal", "target": target_raw,
                                  "attributes": "combat", "amount": 3,
                                  "duration": 99, "chance": 1.0,
                              }]},
                             ],
            }},
            "special_states": {},
            "teams": [
                {"generals": [
                    {"name": "甲", "position": "COMMANDER", "speed": 50,
                     "attack": 200, "defense": 200, "intelligence": 200,
                     "inherent_skill": "probe"},
                    {"name": "乙", "position": "DEPUTY_1", "speed": 40,
                     "attack": 200, "defense": 200, "intelligence": 200},
                ]},
                {"generals": [
                    {"name": e["name"], "position":
                     "COMMANDER" if i == 0 else "DEPUTY_1", **e}
                    for i, e in enumerate(enemies)
                ]},
            ],
        })
        return build_battle(config, seed=5)

    @staticmethod
    def _down_states(battle):
        """被偷方属性状态（amount < 0）数量。"""
        count = 0
        for e in battle.context.event_bus.history:
            if (e.event_type.name == "STATE_APPLIED"
                    and (e.payload or {}).get("state_id")
                    == "runtime_attribute_bonus"):
                rp = (e.payload or {}).get("runtime_params")
                amount = (rp.get("amount") if isinstance(rp, dict)
                          else getattr(rp, "amount", 0))
                if (amount or 0) < 0:
                    count += 1
        return count

    def test_array_targets_all_stolen(self) -> None:
        # [敌军全体, 友军全体]：4 目标 × 4 属性 = 16 个被偷状态。
        battle = self._battle([
            {"target": "FIXED_ALL_ENEMIES"},
            {"target": "FIXED_ALL_TEAM"},
        ])
        battle.run()
        self.assertEqual(self._down_states(battle), 16)

    def test_array_entry_count_and_priority(self) -> None:
        # count 2 随机敌 + priority_names 必选友军乙 = 3 目标 × 4 属性 = 12。
        battle = self._battle([
            {"target": "CHOOSE_N_RANDOM_ENEMIES", "count": 2},
            {"target": "FIXED_ALL_TEAM", "priority_names": ["乙"]},
        ])
        battle.run()
        self.assertEqual(self._down_states(battle), 12)

    def test_array_target_errors(self) -> None:
        cases = [
            ([], "至少需要一个条目"),
            ([{"count": 1}], "target"),
            ([{"target": "NOT_A_MODE"}], "目标模式非法"),
        ]
        for raw, frag in cases:
            with self.assertRaisesRegex(ConfigError, frag,
                                        msg=f"target={raw!r}"):
                self._battle(raw)


class GateRejectsAllyFailTests(unittest.TestCase):
    """v4.84 判定门：友军目标判定失败不产生惩罚攻击（语义回归点）。"""

    def test_ally_fail_no_punish(self) -> None:
        # chance 0：友军（乙）判定失败，经 side: ENEMY 判定门不执行惩罚。
        gate = [{
            "type": "conditional", "iterate": "TRIGGER_TARGET",
            "branches": [{
                "conditions": {"side": "ENEMY"}, "retarget": True,
                "actions": _FAIL_HIT,
            }],
        }]
        actions = [{
            "type": "steal", "target": "FIXED_ALL_TEAM",
            "attributes": "combat", "amount": 0.03, "mode": "percent",
            "duration": 99, "chance": 0.0,
            "on_target_fail_actions": gate,
            "fail_chance": 1.0,
        }]
        enemies = [_g("敌1", speed=300), _g("敌2", speed=290)]
        config = parse_config({
            "max_rounds": 1, "seed": 9,
            "skill_library": {"probe": {
                "id": "probe", "type": "COMMAND", "target": "SELF",
                "triggers": [{"event": "ACTION_START_SKILLS", "chance": 1.0,
                              "actions": actions}],
            }},
            "special_states": _SPECIAL,
            "teams": [
                {"generals": [
                    {"name": "甲", "position": "COMMANDER", "speed": 50,
                     "attack": 200, "defense": 200, "intelligence": 200,
                     "inherent_skill": "probe"},
                    {"name": "乙", "position": "DEPUTY_1", "speed": 40,
                     "attack": 200, "defense": 200, "intelligence": 200},
                ]},
                {"generals": [
                    {"name": e["name"], "position":
                     "COMMANDER" if i == 0 else "DEPUTY_1", **e}
                    for i, e in enumerate(enemies)
                ]},
            ],
        })
        battle = build_battle(config, seed=9)
        battle.run()
        hits = [
            e for e in battle.context.event_bus.history
            if e.event_type.name == "DAMAGE_DEALT"
            and (e.payload or {}).get("source_skill_id") == "probe"
        ]
        self.assertEqual(hits, [], "友军失败不触发惩罚攻击")


if __name__ == "__main__":
    unittest.main()
