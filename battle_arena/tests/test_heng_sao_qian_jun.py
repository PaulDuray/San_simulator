# -*- coding: utf-8 -*-
"""横扫千军（heng_sao_qian_jun，v4.96，2026-12-12，张飞队备选主动）。

描述："对敌军全体造成100%兵刃伤害，若目标已处于缴械或计穷状态则有
30%概率使目标处于震慑状态，持续1回合。"

口径：
- 全体 100% 兵刃 = 顶层 target FIXED_ALL_ENEMIES + damage WEAPON 1.0；
- 已缴械/计穷 → 30% 震慑 = conditional iterate FIXED_ALL_ENEMIES，
  分支 conditions any(has_state disarm / silence)（水淹七军同型）；
- 未处于缴械/计穷的目标不进分支、不掷 30%。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import build_battle  # noqa: E402
from battle_arena.config import parse_config  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402

SKILL_ID = "heng_sao_qian_jun"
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


# 敌方 1 号自带战前自缴械（制造"已缴械"目标），2 号干净。
_SELF_DISARM = {
    "id": "self_disarm", "type": "PASSIVE", "target": "SELF",
    "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
        {"type": "state", "state_id": "disarm", "target": "SELF",
         "duration": 9, "removable": True},
    ]}],
}


def _battle(rounds=1, seed=5):
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": {SKILL_ID: _entry(), "self_disarm": _SELF_DISARM},
        "teams": [
            {"generals": [_g("持有者", speed=300, inherent_skill=SKILL_ID)]},
            {"generals": [
                _g("敌缴械", speed=200, attack=1, inherent_skill="self_disarm"),
                _g("敌干净", position="DEPUTY_1", speed=100, attack=1),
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
        self.assertEqual(entry["target"], "FIXED_ALL_ENEMIES")
        damage = entry["actions"][0]
        self.assertEqual(damage["damage_type"], "WEAPON")
        self.assertEqual(damage["coefficient"], 1.0)
        cond = entry["actions"][1]
        self.assertEqual(cond["iterate"], "FIXED_ALL_ENEMIES")
        conditions = cond["branches"][0]["conditions"]
        self.assertEqual(conditions, {"any": [{"has_state": "disarm"},
                                              {"has_state": "silence"}]})
        stun = cond["branches"][0]["actions"][0]
        self.assertEqual(stun["state_id"], "stun")
        self.assertEqual(stun["chance"], 0.3)


class BehaviorTests(unittest.TestCase):

    def test_aoe_damage_and_conditional_stun(self) -> None:
        battle = _battle(rounds=1)
        original = battle.context.random.chance
        rolled: list[float] = []

        def forced(probability):
            value = float(probability)
            if abs(value - 0.4) < 1e-9:      # 发动判定必成
                return True
            if abs(value - 0.3) < 1e-9:      # 震慑判定必成（只对已缴械目标掷）
                rolled.append(value)
                return True
            return original(probability)

        battle.context.random.chance = forced
        battle.run()
        disarmed = _unit(battle, "敌缴械")
        clean = _unit(battle, "敌干净")
        # ① 全体兵刃 100%
        damage = _history(battle, EventType.DAMAGE_DEALT,
                          source_skill_id=SKILL_ID)
        self.assertEqual({e.target_id for e in damage},
                         {disarmed.unit_id, clean.unit_id}, "① 对敌军全体")
        for e in damage:
            self.assertEqual((e.payload or {}).get("damage_type"), "WEAPON")
            self.assertAlmostEqual((e.payload or {}).get("coefficient"), 1.0)
        # ② 已缴械目标被震慑，干净目标未掷骰
        stuns = _history(battle, EventType.STATE_APPLIED, state_id="stun",
                         source_skill_id=SKILL_ID)
        self.assertEqual({e.target_id for e in stuns}, {disarmed.unit_id},
                         "② 只有已缴械目标可被震慑")
        self.assertEqual(len(rolled), 1, "干净目标不进分支、不掷 30%")


if __name__ == "__main__":
    unittest.main()
