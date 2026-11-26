# -*- coding:utf-8 -*-
"""分支条件收编 + 主将筛选改名回归（2026-11-22，v4.32）。

- 分支条件统一写在 ``conditions`` 对象内，扁平键拒绝；
- 分支条件 ``owner_position``（原 actor_position）与触发器动作覆盖
  ``actor_override``（原触发器顶层 actor_position）分离；
- bonus 项筛选统一 ``owner_position``（原 required_owner_position）；
- 触发器条件未知键严格拒绝；
- 鱼鳞阵（DAMAGE_RECEIVED + subject_position）、飞熊军（UNIT_ACTION_START
  + subject_position + actor_override）、威震华夏独立判定、溯江摇橹
  分支 chance 行为验证。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import ConfigError, parse_config, parse_skill_spec
from battle_arena.data_store import load_data_libraries


def _general(name: str, **extra) -> dict:
    general = {
        "name": name,
        "position": "COMMANDER",
        "troops": 100000,
        "attack": 100,
        "defense": 100,
        "speed": 300,
        "intelligence": 100,
    }
    general.update(extra)
    return general


def _enemy_team() -> list[dict]:
    return [
        _general("乙", speed=50, troop_type="SHIELD"),
        _general("丙", position="DEPUTY_1", speed=40),
        _general("丁", position="DEPUTY_2", speed=30),
    ]


def _probe_skill(branches: list[dict], *, state_id: str = "probe_a") -> dict:
    return {
        "id": "probe_skill",
        "type": "COMMAND",
        "target": "SELF",
        "triggers": [
            {
                "event": "PRE_BATTLE_SKILL",
                "chance": 1.0,
                "actions": [
                    {
                        "type": "conditional",
                        "iterate": "SELF",
                        "actions": [
                            {
                                "type": "state",
                                "state_id": state_id,
                                "target": "SELF",
                                "duration": 99,
                                "removable": False,
                                "rate": 0.16,
                            }
                        ],
                        "branches": branches,
                    }
                ],
            }
        ],
    }


_SPECIAL_STATES = {
    "probe_a": {
        "name": "探针甲（测试）",
        "side": "buff",
        "effects": [{"kind": "damage_taken_up", "rate": 0.0}],
    },
    "probe_b": {
        "name": "探针乙（测试）",
        "side": "buff",
        "effects": [{"kind": "damage_taken_up", "rate": 0.0}],
    },
}


class BranchConditionParseTests(unittest.TestCase):
    def test_conditions_object_parse(self) -> None:
        parsed = parse_skill_spec(
            _probe_skill(
                [
                    {
                        "conditions": {"owner_position": "COMMANDER"},
                        "retarget": True,
                        "overrides": {"1": {"state_id": "probe_b"}},
                    },
                    {"retarget": True},
                ]
            ),
            "$.probe",
        )
        branch = parsed.triggers[0].actions[0].branches[0]
        self.assertEqual(branch.owner_position, "COMMANDER")
        self.assertIsNone(parsed.triggers[0].actions[0].branches[1].owner_position)

    def test_flat_condition_rejected(self) -> None:
        with self.assertRaises(ConfigError):
            parse_skill_spec(
                _probe_skill(
                    [{"owner_names": ["甲"], "retarget": True}]
                ),
                "$.probe",
            )

    def test_unknown_branch_condition_rejected(self) -> None:
        with self.assertRaises(ConfigError):
            parse_skill_spec(
                _probe_skill(
                    [{"conditions": {"foo": 1}, "retarget": True}]
                ),
                "$.probe",
            )

    def test_unknown_trigger_condition_rejected(self) -> None:
        skill = _probe_skill([{"retarget": True}])
        skill["triggers"][0]["conditions"] = {"actor_position": "COMMANDER"}
        with self.assertRaises(ConfigError):
            parse_skill_spec(skill, "$.probe")

    def test_bonus_owner_position_parse(self) -> None:
        skill = {
            "id": "bonus_probe",
            "type": "COMMAND",
            "target": "SELF",
            "triggers": [
                {
                    "event": "PRE_BATTLE_SKILL",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "state",
                            "state_id": "probe_a",
                            "target": "SELF",
                            "duration": 99,
                            "removable": False,
                            "rate": 0.16,
                            "bonus": [
                                {
                                    "source": "ADVANCEMENT",
                                    "amount": 0.01,
                                    "owner_position": "COMMANDER",
                                }
                            ],
                        }
                    ],
                }
            ],
        }
        parsed = parse_skill_spec(skill, "$.probe")
        bonus = parsed.triggers[0].actions[0].bonus[0]
        self.assertEqual(bonus.owner_position, "COMMANDER")
        skill["triggers"][0]["actions"][0]["bonus"] = [
            {"source": "ADVANCEMENT", "amount": 0.01, "owner_position": "DEPUTY_9"}
        ]
        with self.assertRaises(ConfigError):
            parse_skill_spec(skill, "$.probe")

    def test_conditions_owner_position_battle(self) -> None:
        """主将分支执行覆盖动作、兜底分支执行模板。"""

        config = parse_config(
            {
                "special_states": _SPECIAL_STATES,
                "teams": [
                    {
                        "generals": [
                            _general(
                                "甲", speed=101,
                                skills=[_probe_skill(
                                    [
                                        {
                                            "conditions": {
                                                "owner_position": "COMMANDER"
                                            },
                                            "retarget": True,
                                            "overrides": {
                                                "1": {"state_id": "probe_b"}
                                            },
                                        },
                                        {"retarget": True},
                                    ]
                                )],
                            )
                        ]
                    },
                    {"generals": [_general("乙", speed=90)]},
                ],
            }
        )
        battle = build_battle(config, seed=1)
        battle.run()
        applied = [
            (e.target_id, e.payload.get("state_id"))
            for e in battle.context.event_bus.history
            if e.event_type.name == "STATE_APPLIED"
        ]
        self.assertIn(("A1", "probe_b"), applied)


def _run_seeds(config: dict, seeds: int = 20) -> list:
    battles = []
    for seed in range(seeds):
        battle = build_battle(parse_config(config), seed=seed)
        battle.run()
        battles.append(battle)
    return battles


def _state_events(battle, state_id: str) -> list:
    return [
        (event.round_no, event.target_id)
        for event in battle.context.event_bus.history
        if event.event_type.name == "STATE_APPLIED"
        and event.payload.get("state_id") == state_id
    ]


class YuLinZhenTests(unittest.TestCase):
    """鱼鳞阵：受伤害者的主将/副将筛选（subject_position）。"""

    def test_barrier_deputy_and_first_aid_commander(self) -> None:
        skills = load_data_libraries()
        bomber = {
            "id": "bomber_probe",
            "type": "PASSIVE",
            "target": "FIXED_ALL_ENEMIES",
            "triggers": [
                {
                    "event": "ROUND_START",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "damage",
                            "damage_type": "WEAPON",
                            "coefficient": 0.3,
                            "target": "FIXED_ALL_ENEMIES",
                        }
                    ],
                }
            ],
        }
        config = {
            "max_rounds": 6,
            "skill_library": skills.skills,
            "special_states": skills.special_states,
            "teams": [
                {
                    "generals": [
                        _general("甲", troop_type="SHIELD", skills=["yu_lin_zhen"]),
                        _general(
                            "乙", position="DEPUTY_1", speed=100,
                            troop_type="SHIELD",
                        ),
                    ]
                },
                {"generals": [_general("丙", speed=200, skills=[bomber])]},
            ],
        }
        battles = _run_seeds(config, seeds=20)
        barrier_deputy = 0
        first_aid_commander = 0
        barrier_wrong = []
        first_aid_wrong = []
        for battle in battles:
            barrier = _state_events(battle, "barrier")
            first_aid = _state_events(battle, "first_aid")
            if any(target == "A2" for _, target in barrier):
                barrier_deputy += 1
            if any(target == "A1" for _, target in first_aid):
                first_aid_commander += 1
            barrier_wrong.extend(
                target for _, target in barrier if target != "A2"
            )
            first_aid_wrong.extend(
                target for _, target in first_aid if target != "A1"
            )
        self.assertGreater(
            barrier_deputy, 0, "20 个种子内副应获得抵御"
        )
        self.assertGreater(
            first_aid_commander, 0, "20 个种子内主将应获得治疗状态"
        )
        self.assertEqual(barrier_wrong, [], "抵御只应施加给副将")
        self.assertEqual(first_aid_wrong, [], "治疗状态只应施加给主将")


class FeiXiongOverrideTests(unittest.TestCase):
    """飞熊军：主将行动时触发，伤害由主将执行（携带者可为副将）。"""

    def test_damage_actor_is_commander_when_carried_by_deputy(self) -> None:
        libraries = load_data_libraries()
        config = {
            "skill_library": libraries.skills,
            "special_states": libraries.special_states,
            "teams": [
                {
                    "generals": [
                        _general("甲", speed=300, troop_type="CAVALRY"),
                        _general(
                            "乙", position="DEPUTY_1", speed=90,
                            troop_type="CAVALRY", skills=["fei_xiong_jun"],
                        ),
                    ]
                },
                {"generals": _enemy_team()},
            ],
        }
        battles = _run_seeds(config, seeds=10)
        hits = [
            (event.actor_id, event.round_no)
            for battle in battles
            for event in battle.context.event_bus.history
            if event.event_type.name == "DAMAGE_DEALT"
            and event.payload.get("source_skill_id") == "fei_xiong_jun"
        ]
        self.assertTrue(hits, "副将携带时飞熊军伤害应在主将行动时发动")
        self.assertEqual(
            {actor for actor, _ in hits}, {"A1"},
            "飞熊军伤害应始终由主将造成",
        )


class WeiZhenIndependentTests(unittest.TestCase):
    """威震华夏：缴械与计穷独立判定（repeat 壳各掷一次）。"""

    def test_both_effects_roll_independently(self) -> None:
        def probe() -> dict:
            def wrap(state_id: str) -> dict:
                return {
                    "type": "repeat", "min": 1, "max": 1, "chance_all": 0.5,
                    "actions": [{
                        "type": "state", "state_id": state_id,
                        "target": "FIXED_ALL_ENEMIES", "duration": 1,
                        "removable": True,
                    }],
                }

            return {
                "id": "wz_probe",
                "type": "COMMAND",
                "target": "SELF",
                "triggers": [{
                    "event": "BATTLE_START",
                    "chance": 1.0,
                    "actions": [{
                        "type": "conditional",
                        "iterate": "SELF",
                        "actions": [wrap("disarm"), wrap("silence")],
                        "branches": [
                            {
                                "conditions": {
                                    "owner_position": "COMMANDER"
                                },
                                "retarget": True,
                            },
                            {"retarget": True},
                        ],
                    }],
                }],
            }

        config = {
            "teams": [
                {"generals": [_general("甲", skills=[probe()])]},
                {"generals": _enemy_team()},
            ],
        }
        patterns: set[tuple[bool, bool]] = set()
        for battle in _run_seeds(config, seeds=24):
            applied = {
                event.payload.get("state_id")
                for event in battle.context.event_bus.history
                if event.event_type.name == "STATE_APPLIED"
            }
            patterns.add(("disarm" in applied, "silence" in applied))
        self.assertEqual(
            patterns,
            {(True, True), (True, False), (False, True), (False, False)},
            "缴械与计穷四种组合都应出现（独立判定）",
        )


class SuJiangBranchChanceTests(unittest.TestCase):
    """溯江摇橹式分支 chance：同一条件组内按身份不同概率。"""

    def test_branch_chance_by_position(self) -> None:
        def probe() -> dict:
            return {
                "id": "sj_probe",
                "type": "COMMAND",
                "target": "SELF",
                "triggers": [{
                    "event": "SELF_ACTION_START",
                    "chance": 1.0,
                    "actions": [{
                        "type": "conditional",
                        "iterate": "SELF",
                        "actions": [{
                            "type": "state",
                            "state_id": "cleanse_marker",
                            "target": "SELF",
                            "duration": 1,
                            "removable": True,
                        }],
                        "branches": [
                            {
                                "conditions": {
                                    "owner_position": "NOT_COMMANDER"
                                },
                                "chance": 0.5,
                                "retarget": True,
                            },
                            {
                                "conditions": {
                                    "owner_position": "COMMANDER"
                                },
                                "chance": 0.6,
                                "retarget": True,
                            },
                        ],
                    }],
                }],
            }

        config = {
            "max_rounds": 1,
            "special_states": {
                "cleanse_marker": {
                    "name": "净化标记（测试）",
                    "side": "buff",
                    "effects": [{"kind": "damage_taken_up", "rate": 0.0}],
                }
            },
            "teams": [
                {
                    "generals": [
                        _general("甲", speed=300, skills=[probe()]),
                        _general(
                            "乙", position="DEPUTY_1", speed=200,
                            skills=[probe()],
                        ),
                    ]
                },
                {"generals": _enemy_team()},
            ],
        }
        battles = _run_seeds(config, seeds=24)
        commander_fired: set[bool] = set()
        deputy_fired: set[bool] = set()
        for battle in battles:
            targets = {
                event.target_id
                for event in battle.context.event_bus.history
                if event.event_type.name == "STATE_APPLIED"
                and event.payload.get("state_id") == "cleanse_marker"
            }
            commander_fired.add("A1" in targets)
            deputy_fired.add("A2" in targets)
        self.assertEqual(
            commander_fired, {True, False}, "主将分支 0.6 应有成功与失败"
        )
        self.assertEqual(
            deputy_fired, {True, False}, "副将分支 0.5 应有成功与失败"
        )


if __name__ == "__main__":
    unittest.main()
