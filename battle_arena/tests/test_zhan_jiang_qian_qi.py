# -*- coding: utf-8 -*-
"""斩将搴旗（zhan_jiang_qian_qi，v4.96，2026-12-12，张飞队备选主动）。

描述："对敌军群体（2人）造成兵刃伤害（伤害率118%），并有50%概率
（受武力影响）对其施加1回合计穷。"（受武力影响 a=b=1044, c=1：
满红典藏动态全武力张飞 417.75 → 70%，2026-12-12 用户给定）

口径：
- 群体（2 人）= group CHOOSE_N_RANDOM_ENEMIES 2，伤害与计穷同组目标；
- 计穷概率 = 0.5 × (武力+1044)/1044。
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

SKILL_ID = "zhan_jiang_qian_qi"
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
            {"generals": [_g("持有者", speed=300, attack=400,
                              inherent_skill=SKILL_ID)]},
            {"generals": [
                _g("敌", speed=200, attack=1),
                _g("敌2", position="DEPUTY_1", speed=100, attack=1),
            ]},
        ],
    })
    return build_battle(config, seed=seed)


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
        self.assertEqual(entry["type"], "ACTIVE")
        self.assertEqual(entry["activation_chance"], 0.4)
        group = entry["actions"][0]
        self.assertEqual(group["type"], "group")
        self.assertEqual(group["target"], "CHOOSE_N_RANDOM_ENEMIES")
        self.assertEqual(group["target_count"], 2)
        damage, silence = group["actions"]
        self.assertEqual(damage["damage_type"], "WEAPON")
        self.assertEqual(damage["coefficient"], 1.18)
        self.assertEqual(silence["state_id"], "silence")
        self.assertEqual(silence["chance"], 0.5)
        self.assertEqual(silence["chance_scaling"],
                         {"attribute": "ATTACK", "a": 1044, "b": 1044, "c": 1})
        self.assertEqual(silence["duration"], 1)


class BehaviorTests(unittest.TestCase):

    def test_damage_and_silence_chance_formula(self) -> None:
        battle = _battle(rounds=1)
        original = battle.context.random.chance
        silence_chances: list[float] = []
        holder = _unit(battle, "持有者")
        attack_at_cast: list[float] = []

        def on_round_started(event):
            attack_at_cast.append(scaling.unit_attribute_value(
                battle.context, holder, "ATTACK"))

        battle.context.event_bus.subscribe(EventType.ROUND_STARTED,
                                            on_round_started)

        def forced(probability):
            value = float(probability)
            if abs(value - 0.4) < 1e-9:      # 发动判定必成
                return True
            expected = 0.5 * (attack_at_cast[0] + 1044) / 1044
            if abs(value - expected) < 1e-6:
                silence_chances.append(value)
                return True
            return original(probability)

        battle.context.random.chance = forced
        battle.run()
        # ① 群体（2 人）兵刃 118%
        damage = _history(battle, EventType.DAMAGE_DEALT,
                          source_skill_id=SKILL_ID)
        enemies = {u.unit_id for u in battle.context.units.values()
                   if u.team_id != holder.team_id}
        self.assertEqual({e.target_id for e in damage}, enemies, "① 2 人全中")
        for e in damage:
            self.assertEqual((e.payload or {}).get("damage_type"), "WEAPON")
            self.assertAlmostEqual((e.payload or {}).get("coefficient"), 1.18)
        # ② 计穷落在 2 个目标上（掷骰值 = 公式值）
        self.assertEqual(len(silence_chances), 2, "② 两目标各掷一次")
        expected = 0.5 * (attack_at_cast[0] + 1044) / 1044
        for value in silence_chances:
            self.assertAlmostEqual(value, expected, places=6,
                                   msg="概率 = 0.5×(武力+1044)/1044")
        silences = _history(battle, EventType.STATE_APPLIED,
                            state_id="silence", source_skill_id=SKILL_ID)
        self.assertEqual({e.target_id for e in silences}, enemies,
                         "② 强制成功后两目标计穷")


if __name__ == "__main__":
    unittest.main()
