# -*- coding: utf-8 -*-
"""守望相助（shou_wang_xiang_zhu，v4.96，2026-12-12，SP都督弓队指挥）。

描述："战斗前2回合，使我军主将武力、智力提升24（受智力影响），第3回合起，
每回合为我军群体（2-3人）回复兵力（治疗率88%，受智力影响）。"
（受智力影响 a=b=608, c=1，2026-12-12 用户给定：满红典藏动态全智力陆逊
407.97 → 约 +40 点）

口径：
- 前 2 回合主将武智提升 = 战前 attribute TEAM_COMMANDER，duration 2；
- 第 3 回合起每回合 = ACTION_START_SKILLS + conditions min_round 3；
- 群体（2-3 人）= CHOOSE_N_RANDOM_TEAM [2,3]；治疗走 recovery 内置公式。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import build_battle, scaling  # noqa: E402
from battle_arena.config import parse_config  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402

SKILL_ID = "shou_wang_xiang_zhu"
_LIB = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))


def _entry():
    skill = json.loads(json.dumps(_LIB["skill_library"][SKILL_ID]))
    skill["id"] = SKILL_ID
    return skill


def _g(name, position="COMMANDER", speed=100, **extra):
    base = {"name": name, "position": position, "troops": 20000,
            "attack": 300, "defense": 300, "speed": speed, "intelligence": 100,
            "troop_type": "SPEAR", "aptitudes": {"SPEAR": "S"}}
    base.update(extra)
    return base


def _config(with_skill, rounds, seed=5):
    return parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": {SKILL_ID: _entry()} if with_skill else {},
        "teams": [
            {"generals": [
                _g("陆逊", speed=300, intelligence=400,
                  inherent_skill=SKILL_ID if with_skill else None),
                _g("周瑜", position="DEPUTY_1", speed=200),
                _g("吕蒙", position="DEPUTY_2", speed=100),
            ]},
            {"generals": [_g("敌", speed=50, attack=800)]},
        ],
    })


def _unit(battle, name):
    for unit in battle.context.units.values():
        if getattr(unit, "name", None) == name:
            return unit
    raise AssertionError(f"unit not found: {name}")


def _history(battle, event_type, **filters):
    out = []
    for e in battle.context.event_bus.history:
        if e.event_type != event_type:
            continue
        p = e.payload or {}
        if all(p.get(k) == v for k, v in filters.items()):
            out.append(e)
    return out


class ShapeTests(unittest.TestCase):

    def test_entry_shape(self) -> None:
        entry = _entry()
        self.assertEqual(entry["type"], "COMMAND")
        self.assertEqual([t["event"] for t in entry["triggers"]],
                         ["PRE_BATTLE_SKILL", "ACTION_START_SKILLS"])
        attr = entry["triggers"][0]["actions"][0]
        self.assertEqual(attr["target"], "TEAM_COMMANDER")
        self.assertEqual(attr["attribute"], ["attack", "intelligence"])
        self.assertEqual(attr["amount"], 24)
        self.assertEqual(attr["scaling"],
                         {"attribute": "INTELLIGENCE", "a": 608, "b": 608, "c": 1})
        self.assertEqual(attr["duration"], 2)
        heal_trigger = entry["triggers"][1]
        self.assertEqual(heal_trigger["conditions"], {"min_round": 3})
        group = heal_trigger["actions"][0]
        self.assertEqual(group["target"], "CHOOSE_N_RANDOM_TEAM")
        self.assertEqual(group["target_count"], [2, 3])
        recovery = group["actions"][0]
        self.assertEqual(recovery["attribute"], "INTELLIGENCE")
        self.assertEqual(recovery["heal_coefficient"], 0.88)


class BehaviorTests(unittest.TestCase):

    def test_commander_buff_first_two_rounds_only(self) -> None:
        # 对照场（无战法）取主将基础智力，加成 = 24×(I0+608)/608。
        # 快照点 = 持有者行动结束时：战前 duration 2 在持有者第 3 回合
        # 行动开始时到期（先驱突击同口径），回合开始的快照会早于到期。
        def run(with_skill):
            battle = build_battle(_config(with_skill, rounds=3), seed=5)
            holder = _unit(battle, "陆逊")
            values: list[float] = []

            def on_action_ended(event):
                if event.actor_id == holder.unit_id:
                    values.append(scaling.unit_attribute_value(
                        battle.context, holder, "INTELLIGENCE"))

            battle.context.event_bus.subscribe(EventType.UNIT_ACTION_ENDED,
                                                on_action_ended)
            battle.run()
            return values

        with_skill_values = run(True)
        without_skill_values = run(False)
        self.assertEqual(len(with_skill_values), 3, "持有者三回合都有行动")
        base_i = without_skill_values[0]
        expected = 24 * (base_i + 608) / 608
        # 前 2 回合带加成，第 3 回合（行动开始时到期）回落
        self.assertAlmostEqual(with_skill_values[0], base_i + expected, delta=1e-6)
        self.assertAlmostEqual(with_skill_values[1], base_i + expected, delta=1e-6)
        self.assertAlmostEqual(with_skill_values[2], base_i, delta=1e-6,
                               msg="duration 2：第 3 回合行动开始时到期")

    def test_heal_from_round3(self) -> None:
        battle = build_battle(_config(True, rounds=3), seed=5)
        battle.run()
        heals = _history(battle, EventType.TROOPS_RECOVERED,
                         source_skill_id=SKILL_ID)
        self.assertTrue(heals, "第 3 回合起有治疗")
        self.assertTrue(all(e.round_no >= 3 for e in heals),
                        "第 3 回合前不治疗")
        holder = _unit(battle, "陆逊")
        team_ids = {u.unit_id for u in battle.context.units.values()
                    if u.team_id == holder.team_id}
        self.assertTrue({e.target_id for e in heals} <= team_ids, "只治我军")


if __name__ == "__main__":
    unittest.main()
