# -*- coding: utf-8 -*-
"""魅惑（mei_huo，v4.96，2026-12-12，王异队备选被动）。

描述："自己受到普通攻击时，有45%几率使攻击者进入混乱、计穷、虚弱状态的
一种，持续1回合，自身为女性时，触发几率额外受智力影响。"
（受智力影响 a=b=1066, c=1，2026-12-12 用户给定：王异满红典藏动态全智力
355.23 → 60%）

口径：
- 受到普攻 = NORMAL_ATTACK_AFTER + subject_side ANY + target_side SELF；
- 攻击者 = TRIGGER_COUNTERPART（受击视角的事件对方）；
- 三选一 = state_ids + apply_type random + apply_amounts 1（溯江摇橹同型）；
- 女性分支 = conditional owner_gender FEMALE 覆盖 chance_scaling；
  general.gender 标签经 builder 写入 context.metadata 女性集合。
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
from battle_arena.config import ConfigError, parse_config  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402

SKILL_ID = "mei_huo"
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


def _battle(holder_gender=None, holder_iq=100, rounds=1, seed=5):
    holder_extra = {"intelligence": holder_iq}
    if holder_gender is not None:
        holder_extra["gender"] = holder_gender
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": {SKILL_ID: _entry()},
        "teams": [
            # 持有者速度低：先吃敌方普攻再行动
            {"generals": [_g("持有者", speed=10, inherent_skill=SKILL_ID,
                              **holder_extra)]},
            {"generals": [_g("攻击者", speed=300, attack=1)]},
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
        self.assertEqual(entry["type"], "PASSIVE")
        trigger = entry["triggers"][0]
        self.assertEqual(trigger["event"], "NORMAL_ATTACK_AFTER")
        self.assertEqual(trigger["conditions"],
                         {"subject_side": "ANY", "target_side": "SELF"})
        cond = trigger["actions"][0]
        state = cond["actions"][0]
        self.assertEqual(state["state_ids"],
                         ["confusion", "silence", "weakness"])
        self.assertEqual(state["apply_type"], "random")
        self.assertEqual(state["apply_amounts"], 1)
        self.assertEqual(state["chance"], 0.45)
        self.assertEqual(state["target"], "TRIGGER_COUNTERPART")
        branch = cond["branches"][0]
        self.assertEqual(branch["conditions"], {"owner_gender": "FEMALE"})
        self.assertEqual(branch["overrides"]["1"]["chance_scaling"],
                         {"attribute": "INTELLIGENCE", "a": 1066, "b": 1066,
                          "c": 1})


class BehaviorTests(unittest.TestCase):

    def test_male_holder_flat_45(self) -> None:
        # 未标注性别：判定值 = 0.45，命中后攻击者被三选一之一（1 回合）。
        battle = _battle()
        original = battle.context.random.chance
        rolled: list[float] = []

        def forced(probability):
            value = float(probability)
            if abs(value - 0.45) < 1e-9:
                rolled.append(value)
                return True
            return original(probability)

        battle.context.random.chance = forced
        battle.run()
        attacker = _unit(battle, "攻击者")
        self.assertTrue(rolled, "有一次 0.45 判定")
        applied = _history(battle, EventType.STATE_APPLIED,
                           source_skill_id=SKILL_ID)
        self.assertTrue(applied, "判定成功后施加了一种状态")
        for e in applied:
            self.assertEqual(e.target_id, attacker.unit_id, "施加给攻击者")
            self.assertIn((e.payload or {}).get("state_id"),
                          ("confusion", "silence", "weakness"))

    def test_female_holder_scales_with_intelligence(self) -> None:
        # 女性：判定值 = 0.45 × (智力+1066)/1066。
        battle = _battle(holder_gender="FEMALE", holder_iq=300)
        original = battle.context.random.chance
        rolled: list[float] = []
        holder = _unit(battle, "持有者")
        iq_at_cast: list[float] = []

        def on_round_started(event):
            iq_at_cast.append(scaling.unit_attribute_value(
                battle.context, holder, "INTELLIGENCE"))

        battle.context.event_bus.subscribe(EventType.ROUND_STARTED,
                                            on_round_started)

        def forced(probability):
            value = float(probability)
            expected = 0.45 * (iq_at_cast[0] + 1066) / 1066
            if abs(value - expected) < 1e-6:
                rolled.append(value)
                return True
            return original(probability)

        battle.context.random.chance = forced
        battle.run()
        self.assertTrue(rolled, "有一次受智力放大的判定")
        expected = 0.45 * (iq_at_cast[0] + 1066) / 1066
        self.assertAlmostEqual(rolled[0], expected, places=6)


class ValidationTests(unittest.TestCase):

    def test_invalid_gender_condition_rejected(self) -> None:
        entry = _entry()
        entry["triggers"][0]["actions"][0]["branches"][0]["conditions"] = {
            "owner_gender": "中性"}
        with self.assertRaises(ConfigError):
            _battle_with(entry)


def _battle_with(entry):
    config = parse_config({
        "max_rounds": 1, "seed": 5,
        "skill_library": {SKILL_ID: entry},
        "teams": [
            {"generals": [_g("持有者", speed=10, inherent_skill=SKILL_ID)]},
            {"generals": [_g("攻击者", speed=300, attack=1)]},
        ],
    })
    return build_battle(config, seed=5)


if __name__ == "__main__":
    unittest.main()
