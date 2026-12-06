# -*- coding: utf-8 -*-
"""v4.87 E 块：实时属性明文存储（push 模型）。

口径（用户 2026-12-06）：武将实时属性明文存 ``UnitRuntime.realtime_
attributes``；施加/移除/到期/物理删除/有效性翻转（施加者阵亡）都立即
重算；读取 O(1) 直读。

断言时机注意（v4.82 教训）：战斗结束清场会移除全部状态并触发重算——
run() 之后存储恒为面板值；行为断言一律在事件流内采样。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import build_battle  # noqa: E402
from battle_arena.config import parse_config  # noqa: E402
from battle_arena.scaling import unit_attribute_value  # noqa: E402

from sgs_v2.battle_core.events import EventType  # noqa: E402


def _g(name, speed=100, attack=200, defense=200, intelligence=200, **extra):
    base = {"name": name, "attack": attack, "defense": defense,
            "speed": speed, "intelligence": intelligence, "troops": 10000}
    base.update(extra)
    return base


def _battle(*, skills, rounds=2, seed=7):
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": {"probe": {
            "id": "probe", "name": "属性探针", "type": "COMMAND",
            "target": "SELF",
            "triggers": [{"event": "ACTION_START_SKILLS", "chance": 1.0,
                          "actions": skills}],
        }},
        "teams": [
            {"generals": [_g("甲", speed=50, position="COMMANDER",
                             inherent_skill="probe")]},
            {"generals": [_g("敌", speed=60, position="COMMANDER")]},
        ],
    })
    return build_battle(config, seed=seed)


class AttributeStoreTests(unittest.TestCase):

    def test_store_updated_during_battle(self) -> None:
        # 施加 -50：包装钩子在落地后重算——第 1 回合行动结束采样 150。
        samples = []
        battle = _battle(skills=[{"type": "attribute", "attribute": "attack",
                                  "amount": -50, "duration": 99}])
        a1 = battle.context.units["A1"]

        def _sample(event):
            if getattr(event, "actor_id", None) == "A1":
                samples.append(a1.realtime_attributes["attack"])

        battle.context.event_bus.subscribe(EventType.UNIT_ACTION_ENDED, _sample)
        battle.run()
        self.assertIn(150.0, samples, f"行动中存储应为 150，采样 {samples}")

    def test_expiry_updates_store(self) -> None:
        # duration 1（仅第 1 回合施加 max_round:1）：第 2 回合行动开始
        # 到期移除 → 该回合行动结束采样 200。
        samples = []
        config = parse_config({
            "max_rounds": 2, "seed": 7,
            "skill_library": {"probe": {
                "id": "probe", "name": "属性探针", "type": "COMMAND",
                "target": "SELF",
                "triggers": [{
                    "event": "ACTION_START_SKILLS", "chance": 1.0,
                    "conditions": {"max_round": 1},
                    "actions": [{"type": "attribute", "attribute": "attack",
                                 "amount": -50, "duration": 1}],
                }],
            }},
            "teams": [
                {"generals": [_g("甲", speed=50, position="COMMANDER",
                                 inherent_skill="probe")]},
                {"generals": [_g("敌", speed=60, position="COMMANDER")]},
            ],
        })
        battle = build_battle(config, seed=7)
        a1 = battle.context.units["A1"]

        def _sample(event):
            if getattr(event, "actor_id", None) == "A1":
                samples.append((event.round_no,
                                a1.realtime_attributes["attack"]))

        battle.context.event_bus.subscribe(EventType.UNIT_ACTION_ENDED, _sample)
        battle.run()
        round2 = [v for r, v in samples if r == 2]
        self.assertTrue(round2, f"应有第 2 回合采样， got {samples}")
        self.assertAlmostEqual(round2[0], 200.0)

    def test_physical_remove_updates_store(self) -> None:
        # states.remove（不发事件）也必须触发重算——v4.58 包装升级点。
        samples = []
        battle = _battle(skills=[{"type": "attribute", "attribute": "attack",
                                  "amount": -50, "duration": 99}])
        a1 = battle.context.units["A1"]

        def _remove_and_sample(event):
            if getattr(event, "actor_id", None) != "A1":
                return
            samples.append(a1.realtime_attributes["attack"])
            instance = battle.context.states.find(
                owner_id="A1", state_id="runtime_attribute_bonus")[0]
            battle.context.states.remove(instance.instance_id)
            samples.append(a1.realtime_attributes["attack"])

        battle.context.event_bus.subscribe(
            EventType.UNIT_ACTION_ENDED, _remove_and_sample)
        battle.run()
        self.assertEqual(samples[:2], [150.0, 200.0],
                         f"物理删除前 150 / 删除后立即 200，got {samples}")

    def test_battle_end_cleared_back_to_panel(self) -> None:
        # 清场移除全部状态 → 存储回面板（run 后可断言，锁清场行为）。
        battle = _battle(skills=[{"type": "attribute", "attribute": "attack",
                                  "amount": -50, "duration": 99}])
        battle.run()
        a1 = battle.context.units["A1"]
        self.assertAlmostEqual(a1.realtime_attributes["attack"], 200.0)

    def test_engine_fallback_without_store(self) -> None:
        # 存储未初始化（None）→ AttributeSystem 回落现算，行为不变。
        battle = _battle(skills=[{"type": "attribute", "attribute": "attack",
                                  "amount": -50, "duration": 99}])
        b1 = battle.context.units["B1"]
        b1.realtime_attributes = None
        samples = []

        def _sample(event):
            if getattr(event, "actor_id", None) == "A1":
                samples.append(
                    unit_attribute_value(battle.context, b1, "ATTACK"))

        battle.context.event_bus.subscribe(EventType.UNIT_ACTION_ENDED, _sample)
        battle.run()
        self.assertIn(200.0, samples)


if __name__ == "__main__":
    unittest.main()
