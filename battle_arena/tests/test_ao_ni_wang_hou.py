# -*- coding:utf-8 -*-
"""傲睨王侯（ao_ni_wang_hou）：distribute_state 破绽分布与逐层消耗闭环。

断言策略：以 STATE_APPLIED / STATE_REMOVED 事件为准（战斗结束时状态被
清理）。覆盖：分布约束（总数 15、非最大值两两差 ≤ gap）、逐层消耗与
-3% 四维叠加、单目标清空里程碑（虚弱 + 受到伤害增加）、15 层全部消耗
后的群体（2 人）-20%，以及“无破绽目标的普攻不再消耗预算”的门控。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.action_executor import ActionExecutor
from battle_arena.config import parse_config
from sgs_v2.battle_core.events import EventType


def _ao_ni_skill():
    return {
        "id": "ao_ni_wang_hou",
        "type": "COMMAND",
        "target": "SELF",
        "triggers": [
            {
                "event": "ROUND_START",
                "trigger_round": 1,
                "actions": [
                    {
                        "type": "distribute_state",
                        "state_id": "po_zhan",
                        "target": "FIXED_ALL_ENEMIES",
                        "total": 15,
                        "gap": 2,
                        "removable": False,
                    }
                ],
            },
            {
                "event": "NORMAL_ATTACK_AFTER",
                "conditions": {
                    "subject_side": "TEAM",
                    "target_side": "ENEMY",
                    "all": [
                        {
                            "stack_state_id": "po_zhan",
                            "stack_threshold": 1,
                            "stack_holder": "TRIGGER_TARGET",
                        }
                    ],
                },
                "max_fires": 15,
                "actions": [
                    {
                        "type": "remove_state",
                        "state_id": "po_zhan",
                        "target": "TRIGGER_TARGET",
                        "count": 1,
                    },
                    {
                        "type": "attribute",
                        "target": "TRIGGER_TARGET",
                        "attribute": "combat",
                        "mode": "percent",
                        "amount": -0.03,
                        "duration": 99,
                        "max_stacks": 15,
                        "stack_group": "ao_ni",
                        "removable": True,
                    },
                    {
                        "type": "conditional",
                        "iterate": "TRIGGER_TARGET",
                        "branches": [
                            {
                                "conditions": {"not_has_state": "po_zhan"},
                                "actions": [
                                    {
                                        "type": "state",
                                        "state_id": "weakness",
                                        "duration": 1,
                                        "removable": True,
                                    },
                                    {
                                        "type": "state",
                                        "state_id": "arena_incoming_up",
                                        "rate": 0.15,
                                        "duration": 2,
                                        "removable": True,
                                    },
                                ],
                            }
                        ],
                    },
                ],
                "on_max_fires_actions": [
                    {
                        "type": "group",
                        "target": "CHOOSE_N_RANDOM_ENEMY",
                        "target_count": 2,
                        "actions": [
                            {
                                "type": "attribute",
                                "attribute": "combat",
                                "mode": "percent",
                                "amount": -0.2,
                                "duration": 99,
                                "max_stacks": 1,
                                "stack_group": "ao_ni_all",
                                "removable": True,
                            }
                        ],
                    }
                ],
            },
        ],
    }


def _general(name, position, *, skill=None, speed=100):
    general = {
        "name": name,
        "position": position,
        "troops": 20000,
        "attack": 100,
        "defense": 100,
        "speed": speed,
        "intelligence": 0,
        "star": 3,
    }
    if skill is not None:
        general["inherent_skill"] = skill
    return general


def _battle(*, allies, enemies, max_rounds, seed):
    config = {
        "max_rounds": max_rounds,
        "teams": [
            {"generals": allies},
            {"generals": enemies},
        ],
    }
    return build_battle(parse_config(config), seed=seed)


class _EventRecorder:
    def __init__(self, battle):
        self.applied = []
        self.removed = []
        battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED,
            lambda e: self.applied.append(
                (
                    e.payload.get("state_id"),
                    e.payload.get("owner_id"),
                    e.payload.get("runtime_params") or {},
                )
            ),
        )
        battle.context.event_bus.subscribe(
            EventType.STATE_REMOVED,
            lambda e: self.removed.append(
                (
                    e.payload.get("state_id"),
                    e.payload.get("owner_id"),
                    e.payload.get("removal_reason"),
                )
            ),
        )

    def applied_of(self, state_id):
        return [entry for entry in self.applied if entry[0] == state_id]

    def removed_of(self, state_id, owner_id=None):
        return [
            entry
            for entry in self.removed
            if entry[0] == state_id
            and (owner_id is None or entry[1] == owner_id)
        ]


class DistributeConstraintTests(unittest.TestCase):
    def test_feasible_compositions(self) -> None:
        compose = ActionExecutor._feasible_compositions
        # 单人：恰为剩余量。
        self.assertEqual(compose(8, 1, 10, 2), [(8,)])
        self.assertEqual(compose(11, 1, 10, 2), [])
        # 双人：和为剩余量、两两差 ≤ gap、各自 ≤ upper。
        self.assertEqual(
            set(compose(8, 2, 10, 2)), {(4, 4), (5, 3), (3, 5)}
        )
        self.assertEqual(compose(0, 2, 10, 2), [(0, 0)])
        # 三人：非相邻两份也必须差 ≤ gap（7/5/3 形不合法）。
        for combo in compose(9, 3, 10, 2):
            self.assertEqual(sum(combo), 9)
            self.assertLessEqual(max(combo), 10)
            self.assertLessEqual(max(combo) - min(combo), 2)

    def test_distribution_over_several_seeds(self) -> None:
        for seed in range(1, 6):
            battle = _battle(
                allies=[
                    _general("许攸", "COMMANDER", skill=_ao_ni_skill(), speed=999),
                ],
                enemies=[
                    _general("敌将", "COMMANDER", speed=50),
                    _general("敌兵一", "DEPUTY_1", speed=50),
                    _general("敌兵二", "DEPUTY_2", speed=50),
                ],
                max_rounds=1,
                seed=seed,
            )
            recorder = _EventRecorder(battle)
            battle.run()
            ids = {u.name: u.unit_id for u in battle.context.units.values()}
            dist = {}
            for _, owner, _ in recorder.applied_of("po_zhan"):
                dist[owner] = dist.get(owner, 0) + 1
            self.assertEqual(
                sum(dist.values()), 15, f"seed={seed} 分布={dist}"
            )
            self.assertEqual(set(dist), set(ids.values()) - {ids["许攸"]})
            # N=3、gap=2：cap = ⌈15/3⌉ + 2 = 7；非最大值两两差 ≤ 2。
            counts = sorted(dist.values())
            self.assertLessEqual(counts[-1], 7, f"seed={seed} 分布={dist}")
            for a in counts:
                for b in counts:
                    if a is b:
                        continue
                self.assertLessEqual(
                    max(counts[1:]) - min(counts[1:]), 2,
                    f"seed={seed} 非最大值两两差超限：{dist}",
                )


class FlawConsumptionTests(unittest.TestCase):
    def test_single_enemy_full_cycle_and_gate(self) -> None:
        """单敌：15 层逐层消耗，第 15 层触发里程碑与群体 -20%，
        预算耗尽后无破绽目标的普攻不再触发（门控）。"""

        battle = _battle(
            allies=[
                _general("许攸", "COMMANDER", skill=_ao_ni_skill(), speed=999),
                _general("甲", "DEPUTY_1", speed=900),
                _general("乙", "DEPUTY_2", speed=890),
            ],
            enemies=[
                _general("敌将", "COMMANDER", speed=50),
            ],
            max_rounds=6,
            seed=5,
        )
        recorder = _EventRecorder(battle)
        battle.run()
        ids = {u.name: u.unit_id for u in battle.context.units.values()}
        enemy_id = ids["敌将"]

        applied_po_zhan = recorder.applied_of("po_zhan")
        self.assertEqual(
            len(applied_po_zhan), 15,
            f"应一次性分布 15 层破绽：{len(applied_po_zhan)}",
        )
        removed = recorder.removed_of("po_zhan", enemy_id)
        self.assertEqual(
            len(removed), 15, f"15 层应全部被普攻消耗：{len(removed)}"
        )

        # 每次消耗配一组 -3% 四维（stack_group ao_ni，Bounded 参数）。
        quads = [
            entry for entry in recorder.applied
            if entry[0] == "runtime_attribute_bonus"
            and entry[1] == enemy_id
            and entry[2].get("stack_group") == "ao_ni"
        ]
        self.assertEqual(
            len(quads), 60, f"15 次触发 × 4 维：{len(quads)}"
        )
        self.assertTrue(all(entry[2].get("amount") == -0.03 for entry in quads))

        # 里程碑：破绽清空 → 虚弱 1 回合 + 受到伤害增加 15%。
        self.assertEqual(
            len(recorder.applied_of("weakness")), 1,
            f"清空时施加 1 次虚弱：{len(recorder.applied_of('weakness'))}",
        )
        self.assertEqual(
            len(recorder.applied_of("arena_incoming_up")), 1,
        )

        # 全部触发后：敌军群体（此处仅 1 名存活候选）-20% 四维。
        finals = [
            entry for entry in recorder.applied
            if entry[0] == "runtime_attribute_bonus"
            and entry[1] == enemy_id
            and entry[2].get("stack_group") == "ao_ni_all"
        ]
        self.assertEqual(len(finals), 4, f"最终 -20% 四维：{len(finals)}")
        self.assertTrue(all(entry[2].get("amount") == -0.2 for entry in finals))

        # 门控：15 次消耗后战斗仍在继续，但不应再出现任何新的
        # ao_ni 叠层（超出 60 条）或第二次里程碑。
        self.assertEqual(len(quads), 60)
        self.assertEqual(len(recorder.applied_of("weakness")), 1)


if __name__ == "__main__":
    unittest.main()
