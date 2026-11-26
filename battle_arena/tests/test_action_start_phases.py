# -*- coding:utf-8 -*-
"""行动开始阶段路由与状态 priority（2026-11-19）。

覆盖口径：
- 行动开始四阶段顺序：on_action_start_states（锦囊/虎嗔等特殊状态）→
  on_action_start_dot（DOT）→ on_action_start_special（藤甲点燃等
  依赖「是否持有某状态」检测的特殊状态）→ on_action_start_skills
  （行动开始战法）；
- 状态定义 ``trigger_phase`` 数据驱动：改 JSON 即改结算时机；
- state 动作施加级 ``priority``：1 = 高优先 / 0 = 默认 / -1 = 低优先，
  同阶段内按 priority → 来源战法类型 → 施加顺序排序。

战斗结束会清理状态，断言一律基于 ``DAMAGE_DEALT`` 事件顺序。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena.config import ConfigError, parse_config
from battle_arena.data_store import load_data_libraries
from battle_arena.report import render_report
from battle_arena.special_states import (
    SpecialStateDef,
    SpecialStateEffect,
    get_special_state_def,
    register_special_state_def,
)

_DATA_SKILLS = json.loads(
    (Path(__file__).resolve().parents[1] / "data" / "skills.json").read_text(
        encoding="utf-8"
    )
)
SPECIAL_STATES = _DATA_SKILLS.get("special_states", {})


def _general(
    name,
    *,
    position="COMMANDER",
    speed=100,
    troops=10000,
    attack=100,
    defense=100,
    intelligence=100,
    troop_type=None,
    skills=None,
):
    general = {
        "name": name,
        "position": position,
        "troops": troops,
        "attack": attack,
        "defense": defense,
        "speed": speed,
        "intelligence": intelligence,
    }
    if troop_type is not None:
        general["troop_type"] = troop_type
    if skills:
        general["skills"] = skills
    return general


def _burn_skill(skill_id="smoke_burn", *, coefficient=0.5, priority=None):
    return _dot_skill(skill_id, "burn", coefficient=coefficient, priority=priority)


def _dot_skill(skill_id, state_id, *, coefficient=0.5, priority=None):
    """PASSIVE 战前施加 DOT（灼烧/水攻等），可带施加级 priority。"""

    state_entry = {
        "state_id": state_id,
        "continuous_damage_coefficient": coefficient,
        "expires_round": 3,
    }
    if priority is not None:
        state_entry["priority"] = priority
    return {
        "id": skill_id,
        "type": "PASSIVE",
        "target": "SINGLE_RANDOM_ENEMY",
        "apply_states": [state_entry],
    }


def _action_start_probe(skill_id="phase_probe", *, coefficient=0.1):
    """行动开始战法阶段（on_action_start_skills）的伤害探针。"""

    return {
        "id": skill_id,
        "type": "PASSIVE",
        "triggers": [
            {
                "event": "ACTION_START_SKILLS",
                "chance": 1.0,
                "actions": [
                    {
                        "type": "damage",
                        "damage_type": "WEAPON",
                        "coefficient": coefficient,
                        "target": "FIXED_ALL_ENEMIES",
                    }
                ],
            }
        ],
    }


def _events(battle, name):
    return [
        event
        for event in battle.context.event_bus.history
        if event.event_type.name == name
    ]


def _damage_events(battle):
    return _events(battle, "DAMAGE_DEALT")


class PhaseOrderTests(unittest.TestCase):
    """藤甲点燃（special 阶段）的相对顺序：DOT 之前结算先、战法之后不抢跑。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.libraries = load_data_libraries()

    def _battle(self):
        config = {
            "max_rounds": 1,
            "skill_library": self.libraries.skills,
            "general_library": self.libraries.generals,
            "special_states": dict(SPECIAL_STATES),
            "teams": [
                {
                    "team_id": "A",
                    "generals": [
                        _general("甲", speed=200, skills=[_burn_skill()])
                    ],
                },
                {
                    "team_id": "B",
                    "generals": [
                        _general(
                            "乙",
                            speed=100,
                            troop_type="SHIELD",
                            skills=["teng_jia_bing", _action_start_probe()],
                        )
                    ],
                },
            ],
        }
        battle = build_battle(parse_config(config), seed=0)
        battle.run()
        return battle

    def test_dot_then_teng_jia_then_skills(self) -> None:
        battle = self._battle()
        damages = _damage_events(battle)
        dot_index = next(
            (
                i
                for i, e in enumerate(damages)
                if e.payload.get("source_state_id") == "burn"
            ),
            None,
        )
        teng_index = next(
            (
                i
                for i, e in enumerate(damages)
                if e.payload.get("source_state_id") == "teng_jia"
            ),
            None,
        )
        probe_index = next(
            (
                i
                for i, e in enumerate(damages)
                if e.payload.get("source_skill_id") == "phase_probe"
            ),
            None,
        )
        self.assertIsNotNone(dot_index, "DOT 未结算")
        self.assertIsNotNone(teng_index, "藤甲点燃未结算")
        self.assertIsNotNone(probe_index, "行动开始战法未发动")
        self.assertLess(
            dot_index,
            teng_index,
            "藤甲点燃应排在 DOT（on_action_start_dot）之后",
        )
        self.assertLess(
            teng_index,
            probe_index,
            "on_action_start_special 应排在行动开始战法之前",
        )


class TriggerPhaseRoutingTests(unittest.TestCase):
    """``trigger_phase`` 数据驱动：改 JSON 即改结算时机。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.libraries = load_data_libraries()
        # 程序化注册一条「虎嗔同类（action_start_damage）但声明 special
        # 阶段」的特殊状态，验证阶段声明把结算从 states 挪到 special。
        register_special_state_def(
            SpecialStateDef(
                state_id="probe_deferred",
                name="延迟惩罚（测试）",
                effects=(
                    SpecialStateEffect(
                        kind="action_start_damage",
                        coefficient=0.2,
                        damage_type="WEAPON",
                    ),
                ),
                side="debuff",
                trigger_phase="on_action_start_special",
            )
        )

    def _battle(self):
        deferred_skill = {
            "id": "apply_deferred",
            "type": "PASSIVE",
            "target": "SINGLE_RANDOM_ENEMY",
            "apply_states": [
                {
                    "state_id": "probe_deferred",
                    "rate": 0.2,
                    "expires_round": 3,
                }
            ],
        }
        config = {
            "max_rounds": 1,
            "skill_library": self.libraries.skills,
            "general_library": self.libraries.generals,
            "special_states": dict(SPECIAL_STATES),
            "teams": [
                {
                    "team_id": "A",
                    "generals": [
                        _general(
                            "甲",
                            speed=200,
                            skills=[_burn_skill(), deferred_skill],
                        )
                    ],
                },
                {
                    "team_id": "B",
                    "generals": [
                        _general(
                            "乙", speed=100, skills=[_action_start_probe()]
                        )
                    ],
                },
            ],
        }
        battle = build_battle(parse_config(config), seed=0)
        battle.run()
        return battle

    def test_deferred_state_settles_after_dot(self) -> None:
        battle = self._battle()
        damages = _damage_events(battle)
        dot_index = next(
            (
                i
                for i, e in enumerate(damages)
                if e.payload.get("source_state_id") == "burn"
            ),
            None,
        )
        deferred_index = next(
            (
                i
                for i, e in enumerate(damages)
                if e.payload.get("source_state_id") == "probe_deferred"
            ),
            None,
        )
        probe_index = next(
            (
                i
                for i, e in enumerate(damages)
                if e.payload.get("source_skill_id") == "phase_probe"
            ),
            None,
        )
        self.assertIsNotNone(deferred_index, "probe_deferred 未结算")
        self.assertIsNotNone(dot_index)
        self.assertIsNotNone(probe_index)
        # special 阶段在 DOT 之后、行动开始战法之前。
        self.assertLess(dot_index, deferred_index)
        self.assertLess(deferred_index, probe_index)


class StatePriorityTests(unittest.TestCase):
    """施加级 ``priority``：DOT 阶段内 1 先于 -1（灼烧 vs 水攻）。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.libraries = load_data_libraries()

    def _battle(self):
        config = {
            "max_rounds": 1,
            "skill_library": self.libraries.skills,
            "general_library": self.libraries.generals,
            "special_states": dict(SPECIAL_STATES),
            "teams": [
                {
                    "team_id": "A",
                    "generals": [
                        _general(
                            "甲",
                            speed=200,
                            skills=[
                                _dot_skill(
                                    "flood_low", "flood",
                                    coefficient=0.1, priority=-1,
                                ),
                                _dot_skill(
                                    "burn_high", "burn",
                                    coefficient=0.2, priority=1,
                                ),
                            ],
                        )
                    ],
                },
                {
                    "team_id": "B",
                    "generals": [_general("乙", speed=100)],
                },
            ],
        }
        battle = build_battle(parse_config(config), seed=0)
        battle.run()
        return battle

    def test_high_priority_dot_settles_first(self) -> None:
        battle = self._battle()
        dot_hits = [
            e
            for e in _damage_events(battle)
            if e.payload.get("source_state_id") in ("burn", "flood")
        ]
        self.assertEqual(len(dot_hits), 2, "灼烧与水攻应各结算一次")
        order = [e.payload.get("source_state_id") for e in dot_hits]
        self.assertEqual(
            order.index("burn"),
            0,
            f"priority=1 的灼烧应先结算，实际顺序：{order}",
        )
        self.assertEqual(order.index("flood"), 1)


class PriorityParseTests(unittest.TestCase):
    """``priority`` 数字简写解析：-1/0/1 合法，其余拒绝。"""

    def _raw(self, priority):
        return {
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
                            "speed": 100,
                            "skills": [
                                {
                                    "id": "prio_skill",
                                    "type": "PASSIVE",
                                    "target": "SINGLE_RANDOM_ENEMY",
                                    "apply_states": [
                                        {
                                            "state_id": "burn",
                                            "continuous_damage_coefficient": 0.5,
                                            "priority": priority,
                                        }
                                    ],
                                }
                            ],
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
                        }
                    ],
                },
            ],
        }

    def test_numeric_priority_accepted(self) -> None:
        for value, expected in ((1, "HIGH"), (0, "NORMAL"), (-1, "LOW")):
            config = parse_config(self._raw(value))
            state = config.teams[0].generals[0].skills[0].states[0]
            self.assertEqual(state.priority, expected)

    def test_out_of_range_numeric_priority_rejected(self) -> None:
        with self.assertRaisesRegex(ConfigError, "priority"):
            parse_config(self._raw(2))
        with self.assertRaisesRegex(ConfigError, "priority"):
            parse_config(self._raw(-2))


class DotPenaltyTests(unittest.TestCase):
    """``dot_penalty`` 泛化（原藤甲点燃 burn_penalty）：

    - 任意 ``state_id`` 指定的 DOT（如水攻）都可触发惩罚；
    - ``damage_type`` 可配 WEAPON（默认 STRATEGY）；
    - 同一持有者身上不同 state_id 的 dot_penalty 独立结算；
    - 战报措辞由 ``report_note`` 数据驱动。
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.libraries = load_data_libraries()
        register_special_state_def(
            SpecialStateDef(
                state_id="flood_curse",
                name="水患诅咒（测试）",
                effects=(
                    SpecialStateEffect(
                        kind="dot_penalty",
                        penalty_state_id="flood",
                        coefficient=2.0,
                        damage_type="WEAPON",
                        report_note="因为水患被引燃了",
                    ),
                ),
                side="debuff",
                trigger_phase="on_action_start_special",
            )
        )
        register_special_state_def(
            SpecialStateDef(
                state_id="poison_curse",
                name="毒爆印记（测试）",
                effects=(
                    SpecialStateEffect(
                        kind="dot_penalty",
                        penalty_state_id="poison",
                        coefficient=1.5,
                        report_note="因为毒素爆发了",
                    ),
                ),
                side="debuff",
                trigger_phase="on_action_start_special",
            )
        )

    def _battle(self, curse_state_ids):
        # 每名武将最多 3 个战法：DOT 与对应惩罚状态合并进同一条 PASSIVE。
        dot_curse_pairs = [
            (_dot_skill(f"{state_id}_applier", dot), state_id)
            for dot, state_id in (
                ("flood", "flood_curse"),
                ("poison", "poison_curse"),
            )
            if state_id in curse_state_ids
        ]
        curse_skills = []
        for skill, state_id in dot_curse_pairs:
            skill["apply_states"].append(
                {"state_id": state_id, "expires_round": 3}
            )
            curse_skills.append(skill)
        config = {
            "max_rounds": 1,
            "skill_library": self.libraries.skills,
            "general_library": self.libraries.generals,
            "special_states": dict(SPECIAL_STATES),
            "teams": [
                {
                    "team_id": "A",
                    "generals": [
                        _general(
                            "甲",
                            speed=200,
                            skills=curse_skills,
                        )
                    ],
                },
                {
                    "team_id": "B",
                    "generals": [_general("乙", speed=100)],
                },
            ],
        }
        battle = build_battle(parse_config(config), seed=0)
        battle.run()
        return battle

    def test_flood_dot_penalty_with_weapon_type(self) -> None:
        battle = self._battle(["flood_curse"])
        penalty_events = [
            e
            for e in _damage_events(battle)
            if e.payload.get("source_state_id") == "flood_curse"
        ]
        self.assertEqual(
            len(penalty_events), 1, "水攻 dot_penalty 应结算一次"
        )
        payload = penalty_events[0].payload
        self.assertEqual(payload.get("damage_type"), "WEAPON")
        flood_index = next(
            i
            for i, e in enumerate(_damage_events(battle))
            if e.payload.get("source_state_id") == "flood"
        )
        penalty_index = _damage_events(battle).index(penalty_events[0])
        self.assertLess(
            flood_index,
            penalty_index,
            "dot_penalty 应排在对应 DOT（on_action_start_dot）之后",
        )

    def test_report_uses_data_driven_note(self) -> None:
        battle = self._battle(["flood_curse"])
        report = render_report(battle.context, [])
        self.assertIn("因为水患被引燃了", report)
        self.assertIn("水攻状态的持有者", report)
        self.assertNotIn("藤甲被点燃", report)

    def test_two_dot_penalty_states_settle_independently(self) -> None:
        battle = self._battle(["flood_curse", "poison_curse"])
        penalty_states = [
            e.payload.get("source_state_id")
            for e in _damage_events(battle)
            if e.payload.get("source_state_id")
            in ("flood_curse", "poison_curse")
        ]
        self.assertEqual(
            sorted(penalty_states),
            ["flood_curse", "poison_curse"],
            "不同 state_id 的 dot_penalty 应各自独立结算",
        )


class DotPenaltyParseTests(unittest.TestCase):
    """``dot_penalty`` 解析：state_id 必填、damage_type 限 WEAPON/STRATEGY、
    report_note 可选、damage_type 缺省 STRATEGY。"""

    def _raw(self, effect):
        return {
            "max_rounds": 1,
            "special_states": {
                "parse_probe": {
                    "name": "解析探针（测试）",
                    "side": "debuff",
                    "effects": [effect],
                }
            },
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
                            "speed": 100,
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
                        }
                    ],
                },
            ],
        }

    def _effect(self):
        return get_special_state_def("parse_probe").effects[0]

    def test_valid_parse_and_default_damage_type(self) -> None:
        parse_config(
            self._raw({"kind": "dot_penalty", "coefficient": 2.0, "state_id": "burn"})
        )
        effect = self._effect()
        self.assertEqual(effect.penalty_state_id, "burn")
        self.assertEqual(effect.damage_type, "STRATEGY")
        self.assertIsNone(effect.report_note)
        parse_config(
            self._raw(
                {
                    "kind": "dot_penalty",
                    "coefficient": 1.5,
                    "state_id": "flood",
                    "damage_type": "WEAPON",
                    "report_note": "因为决堤了",
                }
            )
        )
        effect = self._effect()
        self.assertEqual(effect.damage_type, "WEAPON")
        self.assertEqual(effect.report_note, "因为决堤了")

    def test_state_id_required(self) -> None:
        with self.assertRaisesRegex(ConfigError, "state_id"):
            parse_config(self._raw({"kind": "dot_penalty", "coefficient": 2.0}))

    def test_damage_type_rejects_normal_attack(self) -> None:
        with self.assertRaisesRegex(ConfigError, "damage_type"):
            parse_config(
                self._raw(
                    {
                        "kind": "dot_penalty",
                        "coefficient": 2.0,
                        "state_id": "burn",
                        "damage_type": "NORMAL_ATTACK",
                    }
                )
            )


if __name__ == "__main__":
    unittest.main()
