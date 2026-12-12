# -*- coding: utf-8 -*-
"""神射（shen_she，v4.96，2026-12-12，太史慈自带）。

描述："战斗中，使自己获得连击状态，并使普通攻击目标武力和统率降低25，
可叠加，持续2回合。"

口径：
- 连击 = 战前挂 combo（duration 99，被动增益不可驱散）；
- 普攻目标武统 -25 可叠加 = NORMAL_ATTACK_AFTER（subject_side SELF）对
  TRIGGER_TARGET 施加 attribute flat -25（attack+defense），duration 2、
  max_stacks 99 + stack_group。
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

SKILL_ID = "shen_she"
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


def _battle(holder_extra=None, rounds=1, seed=5):
    holder_extra = holder_extra or {}
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": {SKILL_ID: _entry()},
        "teams": [
            {"generals": [_g("太史慈", speed=300, inherent_skill=SKILL_ID,
                              **holder_extra)]},
            {"generals": [_g("敌", attack=200, defense=200, speed=10)]},
        ],
    })
    return build_battle(config, seed=seed)


def _unit(battle, name):
    for unit in battle.context.units.values():
        if getattr(unit, "name", None) == name:
            return unit
    raise AssertionError(f"unit not found: {name}")


class ShapeTests(unittest.TestCase):

    def test_entry_shape(self) -> None:
        entry = _entry()
        self.assertEqual(entry["type"], "PASSIVE")
        self.assertEqual([t["event"] for t in entry["triggers"]],
                         ["PRE_BATTLE_SKILL", "NORMAL_ATTACK_AFTER"])
        self.assertEqual(entry["triggers"][0]["actions"][0]["state_id"], "combo")
        attr = entry["triggers"][1]["actions"][0]
        self.assertEqual(attr["target"], "TRIGGER_TARGET")
        self.assertEqual(attr["attribute"], ["attack", "defense"])
        self.assertEqual(attr["amount"], -25)
        self.assertEqual(attr["duration"], 2)
        self.assertEqual(attr["max_stacks"], 99)


class BehaviorTests(unittest.TestCase):

    def test_pre_battle_combo(self) -> None:
        battle = _battle()
        applied = []
        battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED, lambda e: applied.append(e))
        battle.run()
        holder = _unit(battle, "太史慈")
        combos = [e for e in applied
                  if (e.payload or {}).get("state_id") == "combo"
                  and e.target_id == holder.unit_id]
        self.assertTrue(combos, "战前获得连击状态")

    def test_normal_attack_targets_attribute_down_and_stacks(self) -> None:
        # 连击：R1 内 2 次普攻各叠一层（attack+defense 各 -25/层，可叠加）；
        # 属性修正在普攻结算后落地，R2 回合开始时读实时属性核对总差 -50。
        battle = _battle(rounds=2)
        enemy = _unit(battle, "敌")
        normal_attacks: list = []
        round2_attack: list[float] = []
        round2_defense: list[float] = []

        def on_normal_attack(event):
            normal_attacks.append(event)

        def on_round_started(event):
            if event.round_no == 2:
                round2_attack.append(scaling.unit_attribute_value(
                    battle.context, enemy, "ATTACK"))
                round2_defense.append(scaling.unit_attribute_value(
                    battle.context, enemy, "DEFENSE"))

        battle.context.event_bus.subscribe(EventType.NORMAL_ATTACK,
                                            on_normal_attack)
        battle.context.event_bus.subscribe(EventType.ROUND_STARTED,
                                            on_round_started)
        battle.run()
        holder = _unit(battle, "太史慈")
        own = [e for e in normal_attacks
               if e.actor_id == holder.unit_id and e.round_no == 1]
        self.assertGreaterEqual(len(own), 2, "连击：第 1 回合至少 2 次普攻")
        self.assertTrue(all(e.target_id == enemy.unit_id for e in own),
                        "普攻目标唯一")
        # 基准 = 无战法对照场（S 适性放大 200 → 240）
        base_config = parse_config({
            "max_rounds": 2, "seed": 5, "skill_library": {},
            "teams": [
                {"generals": [_g("太史慈", speed=300)]},
                {"generals": [_g("敌", attack=200, defense=200, speed=10)]},
            ],
        })
        base_battle = build_battle(base_config, seed=5)
        base_enemy = _unit(base_battle, "敌")
        base_attack = scaling.unit_attribute_value(
            base_battle.context, base_enemy, "ATTACK")
        base_defense = scaling.unit_attribute_value(
            base_battle.context, base_enemy, "DEFENSE")
        self.assertAlmostEqual(round2_attack[0], base_attack - 50, delta=1e-6,
                               msg="2 层武力降低：R1 两次普攻各叠 -25")
        self.assertAlmostEqual(round2_defense[0], base_defense - 50, delta=1e-6,
                               msg="2 层统率降低：R1 两次普攻各叠 -25")


if __name__ == "__main__":
    unittest.main()
