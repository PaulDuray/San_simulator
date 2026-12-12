# -*- coding: utf-8 -*-
"""拓·镇扼防拒（tuo_zhen_e_fang_ju，v4.96，2026-12-12，SP都督弓队指挥）。

描述："每回合有45%概率（受智力影响）使我军单体（优先选除自己之外的副将）
援护所有友军并获得休整状态（治疗率165%，受智力影响），持续1回合，同时
使其在1回合内受到普通攻击时，有45%概率（受智力影响）移除攻击者的增益
状态。"（用户口径：拓版 b = 母本 b+100（800→900），a、c 不变）

口径：
- 母本镇扼防拒同构（guard + recuperation + guard.dispel_chance 只驱增益）；
- 概率 45% × (智力+800)/900、cap 0.95；
- 休整治疗率 165% 受智力（recuperation 内置公式）。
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

SKILL_ID = "tuo_zhen_e_fang_ju"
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


def _battle(rounds=1, seed=5):
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": {SKILL_ID: _entry()},
        "teams": [
            {"generals": [
                _g("持有者", speed=300, intelligence=400,
                   inherent_skill=SKILL_ID),
                _g("副将乙", position="DEPUTY_1", speed=200),
            ]},
            {"generals": [_g("敌", speed=100, attack=1)]},
        ],
    })
    return build_battle(config, seed=5)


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
        trigger = entry["triggers"][0]
        self.assertEqual(trigger["event"], "ACTION_START_SKILLS")
        self.assertEqual(trigger["chance"], 0.45)
        self.assertEqual(trigger["chance_scaling"],
                         {"attribute": "INTELLIGENCE", "a": 800, "b": 900,
                          "c": 1})
        self.assertEqual(trigger["chance_cap"], 0.95)
        group = trigger["actions"][0]
        self.assertEqual(group["target"],
                         "SINGLE_ALLY_PRIORITY_NOT_COMMANDER")
        guard, rest = group["actions"]
        self.assertEqual(guard["state_id"], "guard")
        self.assertEqual(guard["dispel_chance"], 0.45)
        self.assertEqual(guard["dispel_chance_scaling"],
                         {"attribute": "INTELLIGENCE", "a": 800, "b": 900,
                          "c": 1})
        self.assertEqual(rest["state_id"], "recuperation")
        self.assertEqual(rest["heal_coefficient"], 1.65)

    def test_mother_entry_unchanged(self) -> None:
        mother = _LIB["skill_library"]["zhen_e_fang_ju"]
        trigger = mother["triggers"][0]
        self.assertEqual(trigger["chance_scaling"]["b"], 800,
                         "母本 b 不变（拓版才 +100）")


class BehaviorTests(unittest.TestCase):

    def test_chance_formula_and_targets(self) -> None:
        battle = _battle()
        original = battle.context.random.chance
        holder = _unit(battle, "持有者")
        iq_at_cast: list[float] = []

        def on_round_started(event):
            iq_at_cast.append(scaling.unit_attribute_value(
                battle.context, holder, "INTELLIGENCE"))

        battle.context.event_bus.subscribe(EventType.ROUND_STARTED,
                                            on_round_started)

        def forced(probability):
            value = float(probability)
            expected = min(0.95, 0.45 * (iq_at_cast[0] + 800) / 900)
            if abs(value - expected) < 1e-6:
                return True
            return original(probability)

        battle.context.random.chance = forced
        battle.run()
        deputy = _unit(battle, "副将乙")
        # 优先选除自己之外的副将 → guard + recuperation 都落在副将乙
        guards = _history(battle, EventType.STATE_APPLIED, state_id="guard",
                          source_skill_id=SKILL_ID)
        rests = _history(battle, EventType.STATE_APPLIED,
                         state_id="recuperation",
                         source_skill_id=SKILL_ID)
        self.assertTrue(guards, "援护已施加")
        self.assertTrue(rests, "休整已施加")
        for e in guards + rests:
            self.assertEqual(e.target_id, deputy.unit_id,
                             "优先选除持有者之外的副将")


if __name__ == "__main__":
    unittest.main()
