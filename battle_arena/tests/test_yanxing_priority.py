# -*- coding:utf-8 -*-
"""雁行阵伪报优先转移回归（v4.60）。

- 判定一：主将的伪报优先转移（判定成功且主将有伪报 → 只转伪报，占 1 种）；
- 判定一成功但主将无伪报 → 判定二：我军任一伪报（随机取一人）优先转移；
- 判定一失败 → 不进行判定二，直接普通抽取；
- 接收方刚毅拦截时来源仍失去状态（v4.60 转移只负责转出）；
- 优先命中的伪报从随机抽取池剔除，不会被重复转移（v4.68 修复）。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config, ConfigError

GUARD = {
    "id": "guard_probe",
    "name": "刚毅探针",
    "type": "COMMAND",
    "target": "SELF",
    "triggers": [
        {"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
            {"type": "state", "state_id": "gang_yi", "target": "SELF",
             "effect_chance": 1.0, "duration": 99, "removable": False}
        ]}
    ],
}

OTHER_DEBUFF = {
    "id": "other_debuff",
    "name": "其它负面",
    "type": "PASSIVE",
    "target": "SELF",
    "triggers": [
        {"event": "ROUND_START", "chance": 1.0, "actions": [
            {"type": "state", "state_id": "po_zhan", "target": "SELF",
             "duration": 5, "removable": True}
        ]}
    ],
}


def _yanxing(*, priority: dict | None, kinds=(1, 2)) -> dict:
    action = {
        "type": "transfer",
        "source": "FIXED_ALL_TEAM",
        "target": "SINGLE_RANDOM_ENEMY",
        "side": "debuff",
        "kinds": list(kinds),
        "duration": 1,
    }
    if priority is not None:
        action["priority"] = priority
    return {
        "id": "yan_xing_zhen",
        "name": "雁行阵",
        "type": "FORMATION",
        "applicable_troop_types": ["BOW"],
        "target": "SELF",
        "triggers": [
            {"event": "ACTION_START_SKILLS", "chance": 1.0,
             "actions": [action]}
        ],
    }


def _false_report_holder_skill() -> dict:
    return {
        "id": "fr_source",
        "name": "伪报源",
        "type": "COMMAND",
        "target": "SELF",
        "triggers": [
            {"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
                {"type": "state", "state_id": "false_report",
                 "target": "SELF", "expires_round": 99,
                 "removable": True}
            ]}
        ],
    }


def _general(name: str, *, speed=100, skills=(), position="COMMANDER", **extra) -> dict:
    general = {
        "name": name,
        "position": position,
        "troops": 100000,
        "attack": 10,
        "defense": 100,
        "speed": speed,
        "intelligence": 10,
        "carried_skills": list(skills),
        "troop_type": "BOW",
        "aptitudes": {"BOW": "S"},
    }
    general.update(extra)
    return general


def _run(team_a, team_b, library, *, max_rounds=1, seed=1):
    config = parse_config(
        {
            "max_rounds": max_rounds,
            "seed": seed,
            "skill_library": library,
            "teams": [{"generals": team_a}, {"generals": team_b}],
        }
    )
    battle = build_battle(config, seed=seed)
    battle.run()
    return battle


def _fr_applied_owners(battle):
    """伪报落地（STATE_APPLIED）的接收方列表。"""
    return [
        p.get("owner_id")
        for e in battle.context.event_bus.history
        for p in [e.payload or {}]
        if e.event_type.name == "STATE_APPLIED"
        and p.get("state_id") == "false_report"
    ]


def _fr_moved_sources(battle):
    """伪报被转移（STATE_TRANSFERRED / MOVE）的原持有者列表。"""
    return [
        e.target_id or p.get("owner_id")
        for e in battle.context.event_bus.history
        for p in [e.payload or {}]
        if e.event_type.name == "STATE_TRANSFERRED"
        and (e.payload or {}).get("state_id") == "false_report"
    ]


PRIORITY_STEPS = [
    {"source": "TEAM_COMMANDER", "chance": 1.0},
    {"source": "FIXED_ALL_TEAM", "chance": 1.0},
]


class YanxingPriorityTests(unittest.TestCase):
    def test_commander_false_report_transferred_first(self) -> None:
        # 主将有伪报：判定一命中，只转主将的伪报（kinds=[1,1] 不再转其它）。
        library = {
            "yan_xing_zhen": _yanxing(
                priority={"state_ids": ["false_report"], "steps": PRIORITY_STEPS},
                kinds=(1, 1),
            ),
            "fr_source": _false_report_holder_skill(),
            "other_debuff": OTHER_DEBUFF,
        }
        battle = _run(
            [
                _general("甲", speed=300,
                         skills=["yan_xing_zhen", "fr_source"]),
                _general("丙", speed=90, skills=["other_debuff"],
                         position="DEPUTY_1"),
            ],
            [_general("乙", speed=10, skills=["other_debuff"])],
            library,
        )
        # 接收方 = 敌方乙（B1）获得伪报；我军甲（A1）的伪报被转走。
        # 初始施加（战前）给主将 A1；转移后再施加给敌方 B1。
        owners = _fr_applied_owners(battle)
        self.assertIn("A1", owners, "战前伪报源应施加给主将")
        self.assertIn("B1", owners, "转移后敌方应获得伪报")
        moved = _fr_moved_sources(battle)
        self.assertEqual(moved, ["A1"], "应转移主将甲的伪报")

    def test_commander_without_fr_falls_to_step_two(self) -> None:
        # 主将无伪报、副将有：判定二命中，副将伪报优先转移。
        library = {
            "yan_xing_zhen": _yanxing(
                priority={"state_ids": ["false_report"], "steps": PRIORITY_STEPS},
                kinds=(1, 1),
            ),
            "fr_source": _false_report_holder_skill(),
            "other_debuff": OTHER_DEBUFF,
        }
        battle = _run(
            [
                _general("甲", speed=300, skills=["yan_xing_zhen"]),
                _general("丙", speed=90, skills=["fr_source"],
                         position="DEPUTY_1"),
            ],
            [_general("乙", speed=10, skills=["other_debuff"])],
            library,
        )
        moved = _fr_moved_sources(battle)
        self.assertEqual(moved, ["A2"], "应转移副将丙的伪报")
        owners = _fr_applied_owners(battle)
        self.assertIn("A2", owners, "战前伪报源应施加给副将")
        self.assertIn("B1", owners, "转移后敌方应获得伪报")

    def test_step_one_fail_skips_step_two(self) -> None:
        # 判定一（概率 0）失败：不进行判定二 → 无优先。普通抽取可能抽到
        # 伪报也可能抽到其它负面——断言伪报**不是每局都被优先转移**
        # （若判定二被错误执行会 100% 转伪报）。
        priority = {
            "state_ids": ["false_report"],
            "steps": [
                {"source": "TEAM_COMMANDER", "chance": 0.0},
                {"source": "FIXED_ALL_TEAM", "chance": 1.0},
            ],
        }
        library = {
            "yan_xing_zhen": _yanxing(priority=priority, kinds=(1, 1)),
            "fr_source": _false_report_holder_skill(),
            "other_debuff": OTHER_DEBUFF,
        }
        moved_count = 0
        not_moved_count = 0
        for seed in range(1, 25):
            battle = _run(
                [
                    _general("甲", speed=300,
                             skills=["yan_xing_zhen", "fr_source"]),
                    _general("丙", speed=90, skills=["other_debuff"],
                             position="DEPUTY_1"),
                ],
                [_general("乙", speed=10, skills=["other_debuff"])],
                library,
                seed=seed,
            )
            moved = _fr_moved_sources(battle)
            if moved and moved[0] == "A1":
                moved_count += 1
            else:
                not_moved_count += 1
        self.assertGreater(moved_count, 0, "普通抽取应可能抽到伪报")
        self.assertGreater(not_moved_count, 0, "普通抽取应可能抽到其它负面")


class PriorityKindLeavesDrawPoolTests(unittest.TestCase):
    """v4.68 修复：优先命中的伪报从随机抽取池剔除，不会被重复转移。

    旧实现只扣减名额、没把优先种类从抽取池拿掉——随机抽取可能再次抽中
    同一个伪报实例，于是同一次雁行阵触发把它施加两次：第一份落地，第二份
    被“已持有”拦截（战报多出“已持有【伪报】，施加无效”），并占掉本应
    转走的另一种减益。真实复现：种子 870102932，皇马 vs 汉弓第 1 回合。
    """

    def _run_worst_case(self, *, kinds, seed=1):
        library = {
            "yan_xing_zhen": _yanxing(
                priority={"state_ids": ["false_report"], "steps": PRIORITY_STEPS},
                kinds=kinds,
            ),
            "fr_source": _false_report_holder_skill(),
            "other_debuff": OTHER_DEBUFF,
        }
        config = parse_config({
            "max_rounds": 1,
            "seed": seed,
            "skill_library": library,
            "teams": [
                {"generals": [
                    _general("甲", speed=300,
                             skills=["yan_xing_zhen", "fr_source"]),
                    _general("丙", speed=90, skills=["other_debuff"],
                             position="DEPUTY_1"),
                ]},
                {"generals": [_general("乙", speed=10, skills=["other_debuff"])]},
            ],
        })
        battle = build_battle(config, seed=seed)
        pools_with_false_report = []
        original = battle.context.random.sample

        def worst_case_sample(population, k, *args, **kwargs):
            # 最坏情况：抽取池里只要出现伪报就必被抽中（旧实现必现重复）。
            keys = [p for p in population
                    if isinstance(p, tuple) and p[0] == "false_report"]
            if keys:
                pools_with_false_report.append(list(population))
                return keys[:k] if k else []
            return original(population, k, *args, **kwargs)

        battle.context.random.sample = worst_case_sample
        battle.run()
        return battle, pools_with_false_report

    def _rejections(self, battle):
        return [
            e for e in battle.context.event_bus.history
            if e.event_type.name == "STATE_APPLICATION_REJECTED"
            and (e.payload or {}).get("state_id") == "false_report"
            and (e.payload or {}).get("reason") == "REAPPLY_ALREADY_HELD"
        ]

    def test_priority_false_report_not_drawn_again(self) -> None:
        # kinds=[2,2]：伪报占 1 种，另 1 种应转走丙的破绽（而不是再转一次伪报）。
        battle, pools = self._run_worst_case(kinds=(2, 2))
        self.assertEqual(pools, [], "优先命中的伪报不得再进入随机抽取池")
        self.assertEqual(self._rejections(battle), [],
                         "同一伪报不得被施加两次（不应出现“已持有，施加无效”）")
        self.assertEqual(_fr_applied_owners(battle), ["A1", "B1"],
                         "战前给甲一次、转移给乙一次")
        self.assertEqual(_fr_moved_sources(battle), ["A1"])
        po_zhan_to_enemy = [
            e for e in battle.context.event_bus.history
            if e.event_type.name == "STATE_APPLIED"
            and (e.payload or {}).get("state_id") == "po_zhan"
            and (e.payload or {}).get("source_skill_id") == "yan_xing_zhen"
        ]
        self.assertEqual(len(po_zhan_to_enemy), 1,
                         "省下的名额转走了另一种减益（丙的破绽）")

    def test_priority_only_kind_still_transfers(self) -> None:
        # 我军只有伪报一种负面、kinds=[2,2]：抽取池为空，只转伪报、不报错。
        library = {
            "yan_xing_zhen": _yanxing(
                priority={"state_ids": ["false_report"], "steps": PRIORITY_STEPS},
                kinds=(2, 2),
            ),
            "fr_source": _false_report_holder_skill(),
        }
        battle = _run(
            [_general("甲", speed=300, skills=["yan_xing_zhen", "fr_source"])],
            [_general("乙", speed=10)],
            library,
        )
        self.assertEqual(_fr_moved_sources(battle), ["A1"])
        self.assertEqual(_fr_applied_owners(battle), ["A1", "B1"])
        self.assertEqual(self._rejections(battle), [])


class TransferOwnershipTests(unittest.TestCase):
    def test_receiver_block_still_removes_source(self) -> None:
        # v4.60 转移只负责转出：接收方刚毅拦截伪报时，来源仍失去伪报。
        library = {
            "yan_xing_zhen": _yanxing(priority={
                "state_ids": ["false_report"],
                "steps": [
                    {"source": "TEAM_COMMANDER", "chance": 1.0},
                    {"source": "FIXED_ALL_TEAM", "chance": 1.0},
                ],
            }),
            "fr_source": _false_report_holder_skill(),
            "guard_probe": GUARD,
        }
        battle = _run(
            [
                _general("甲", speed=300, skills=["yan_xing_zhen"]),
                _general("丙", speed=90, skills=["fr_source"],
                         position="DEPUTY_1"),
            ],
            [_general("乙", speed=10, skills=["guard_probe"])],
            library,
        )
        owners = _fr_applied_owners(battle)
        self.assertEqual(owners, ["A2"], "战前只有副将获得伪报")
        self.assertNotIn("B1", owners, "刚毅拦截后接收方不获得伪报")
        moved = _fr_moved_sources(battle)
        self.assertEqual(moved, ["A2"], "来源方伪报应被转移出去（MOVE）")


class ConfigValidationTests(unittest.TestCase):
    def _config(self, action: dict) -> dict:
        return {
            "max_rounds": 1,
            "skill_library": {
                "bad": {
                    "id": "bad", "name": "坏转移", "type": "PASSIVE",
                    "target": "SELF",
                    "triggers": [
                        {"event": "ROUND_START", "chance": 1.0,
                         "actions": [action]}
                    ],
                }
            },
            "teams": [
                {"generals": [_general("甲", skills=["bad"])]},
                {"generals": [_general("乙", speed=10)]},
            ],
        }

    def test_priority_requires_side(self) -> None:
        with self.assertRaises(ConfigError):
            parse_config(self._config(
                {"type": "transfer", "source": "FIXED_ALL_TEAM",
                 "target": "SINGLE_RANDOM_ENEMY",
                 "priority": {"state_ids": ["false_report"],
                              "steps": [{"source": "FIXED_ALL_TEAM",
                                         "chance": 0.5}]}}))

    def test_priority_rejects_unknown_keys(self) -> None:
        with self.assertRaises(ConfigError):
            parse_config(self._config(
                {"type": "transfer", "source": "FIXED_ALL_TEAM",
                 "target": "SINGLE_RANDOM_ENEMY", "side": "debuff",
                 "priority": {"state_ids": ["false_report"], "foo": 1,
                              "steps": [{"source": "FIXED_ALL_TEAM",
                                         "chance": 0.5}]}}))

    def test_priority_rejects_empty_steps(self) -> None:
        with self.assertRaises(ConfigError):
            parse_config(self._config(
                {"type": "transfer", "source": "FIXED_ALL_TEAM",
                 "target": "SINGLE_RANDOM_ENEMY", "side": "debuff",
                 "priority": {"state_ids": ["false_report"], "steps": []}}))


if __name__ == "__main__":
    unittest.main()
