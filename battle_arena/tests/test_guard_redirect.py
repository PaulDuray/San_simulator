# -*- coding:utf-8 -*-
"""援护（guard，镇扼防拒）：状态施加、重复施加拒绝、集成冒烟。

断言策略：guard 施加通过 STATE_APPLIED 事件确认（战斗结束时状态被清理，
以事件为准）；重复施加拒绝直接调 enforce_application_conflict；另加
集成冒烟。援护重定向本身为引擎 guard 机制（目标决议 Step 7），JSON 开放
后由引擎自动生效。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config
from battle_arena.web_data import run_web_battle
from sgs_v2.battle_core.events import EventType
from sgs_v2.battle_core.stage11_application_policy import (
    enforce_application_conflict,
)
from sgs_v2.battle_core.stage9_state_params import GuardStateParams


def _manchong_skill(*, dispel_rate=0.55):
    return {
        "id": "zhen_e_fang_ju",
        "type": "COMMAND",
        "target": "SELF",
        "triggers": [
            {
                "event": "ROUND_START",
                "chance": 1.0,
                "actions": [
                    {"type": "group", "target": "SINGLE_RANDOM_ALLY",
                     "actions": [
                         {"type": "state", "state_id": "guard",
                          "duration": 2, "removable": True,
                          "dispel_chance": dispel_rate,
                          "dispel_chance_scaling": {"attribute": "INTELLIGENCE",
                                                    "a": 1853, "b": 1853, "c": 1}},
                         {"type": "state", "state_id": "recuperation",
                          "heal_coefficient": 1.92, "attribute": "INTELLIGENCE",
                          "duration": 1, "removable": True},
                     ]},
                ],
            },
        ],
    }


def _battle(*, manchong_troops=10000, max_rounds=2, manchong_skill=None):
    config = {
        "max_rounds": max_rounds,
        "teams": [
            {
                "generals": [
                    {
                        "name": "满宠",
                        "position": "COMMANDER",
                        "troops": manchong_troops,
                        "attack": 100,
                        "defense": 100,
                        "speed": 300,
                        "intelligence": 200,
                        "inherent_skill": manchong_skill or _manchong_skill(),
                        "star": 3,
                        "advancement": 0,
                    },
                    {
                        "name": "A",
                        "position": "DEPUTY_1",
                        "troops": 5000,
                        "attack": 100,
                        "defense": 100,
                        "speed": 100,
                        "intelligence": 0,
                        "star": 3,
                    },
                ]
            },
            {
                "generals": [
                    {
                        "name": "敌将",
                        "position": "COMMANDER",
                        "troops": 10000,
                        "attack": 100,
                        "defense": 100,
                        "speed": 100,
                        "intelligence": 0,
                        "star": 3,
                    },
                    {
                        "name": "敌兵",
                        "position": "DEPUTY_1",
                        "troops": 10000,
                        "attack": 100,
                        "defense": 100,
                        "speed": 100,
                        "intelligence": 0,
                        "star": 3,
                    },
                ]
            },
        ],
    }
    return build_battle(parse_config(config), seed=23)


class GuardApplyTests(unittest.TestCase):
    def test_guard_state_applied_to_ally(self) -> None:
        """满宠 ROUND_START 触发 → 援护施加到队友 A（非满宠自身）。"""

        battle = _battle()
        applied: list[tuple[str, str]] = []
        battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED,
            lambda e: applied.append(
                (e.payload.get("owner_id"), e.payload.get("state_id"))
            )
        )
        battle.run()
        ids = {u.name: u.unit_id for u in battle.context.units.values()}
        self.assertIn(
            (ids["A"], "guard"), applied,
            f"援护未施加到 A：{applied}",
        )
        # 满宠自身不应持有援护（SINGLE_RANDOM_ALLY 排除自身 + self-guard 拒绝）
        self.assertNotIn(
            (ids["满宠"], "guard"), applied,
            "满宠不应给自己施加援护",
        )


class GuardDuplicateTests(unittest.TestCase):
    def test_duplicate_guard_rejected_by_policy(self) -> None:
        """直接验证 enforce_application_conflict 对重复 guard 的拒绝。"""

        from sgs_v2.battle_core.state_instance import StateInstance

        battle = _battle()
        registry = battle.context.states
        instance = StateInstance(
            instance_id=registry.next_instance_id(),
            state_id="guard",
            owner_id="A2",
            source_id="A1",
            source_skill_id="zhen_e_fang_ju",
            applied_round=1,
            applied_phase="ROUND_START",
            runtime_params=GuardStateParams(protector_id="A1"),
        )
        registry.add(instance)
        with self.assertRaisesRegex(ValueError, "GUARD_ALREADY_PRESENT"):
            enforce_application_conflict(
                battle.context,
                state_id="guard",
                owner_id="A2",
                actual_runtime_params=GuardStateParams(
                    protector_id="A1"
                ),
            )


class LianHuanJiSmokeTests(unittest.TestCase):
    def test_zhen_e_fang_ju_integration(self) -> None:
        result = run_web_battle(
            {
                "seed": 11,
                "max_rounds": 8,
                "max_command_cost": 30,
                "teams": [
                    {
                        "generals": [
                            {"uid": "xu_you", "troops": 8000},
                            {"uid": "sp_ma_chao", "troops": 8000},
                            {"uid": "sp_huangfu_song", "troops": 8000},
                        ]
                    },
                    {
                        "generals": [
                            {"uid": "cao_cao", "troops": 8000},
                            {"uid": "si_ma_yi", "troops": 8000},
                            {"uid": "sp_zhou_yu", "troops": 8000},
                        ]
                    },
                ],
            }
        )
        self.assertTrue(result["ok"])


if __name__ == "__main__":
    unittest.main()
