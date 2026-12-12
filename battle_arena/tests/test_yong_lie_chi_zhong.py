# -*- coding: utf-8 -*-
"""勇烈持重（yong_lie_chi_zhong，v4.96，2026-12-12，程普自带）。

描述："受到伤害时，有35%概率清除自身负面状态，同时使随机敌军单体进入
震慑状态，持续1回合，该效果每回合最多触发一次。"

口径：
- 受到伤害 = DAMAGE_RECEIVED + subject_side SELF；
- 35% + 每回合最多一次 = chance 0.35 + once_per_round；
- 清除自身负面 = cleanse（缺省 SELF）；随机敌军单体震慑 1 回合。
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

SKILL_ID = "yong_lie_chi_zhong"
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


# 敌方：双段兵刃主动战法（每次行动打持有者两下，制造"同回合多次受伤"）。
_NUKER = {
    "id": "nuker", "type": "ACTIVE", "activation_chance": 1.0,
    "target": "FIXED_ALL_ENEMIES",
    "actions": [
        {"type": "damage", "damage_type": "WEAPON", "coefficient": 0.2},
        {"type": "damage", "damage_type": "WEAPON", "coefficient": 0.2},
    ],
}
# 敌方指挥：战前给持有者施一个标准负面（计穷）供清除断言。
_DEBUFFER = {
    "id": "debuffer", "type": "COMMAND", "target": "SELF",
    "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
        {"type": "state", "state_id": "silence",
         "target": "SINGLE_DETERMINISTIC_ENEMY", "duration": 9,
         "removable": True},
    ]}],
}


def _battle(rounds=1, seed=5):
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": {SKILL_ID: _entry(), "nuker": _NUKER,
                          "debuffer": _DEBUFFER},
        "teams": [
            {"generals": [_g("程普", speed=50, inherent_skill=SKILL_ID)]},
            {"generals": [_g("敌", speed=300, inherent_skill="debuffer",
                              carried_skills=["nuker"]),
                          _g("敌2", position="DEPUTY_1", speed=10)]},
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
        ok = True
        for k, v in filters.items():
            # target_id / actor_id / round_no 是事件顶层字段，其余在 payload
            if k in ("target_id", "actor_id", "round_no"):
                if getattr(e, k) != v:
                    ok = False
                    break
            elif p.get(k) != v:
                ok = False
                break
        if ok:
            out.append(e)
    return out


def _force(battle, expected):
    """把等于 expected 的概率判定强制成功，其余照旧。"""
    original = battle.context.random.chance

    def forced(probability):
        if abs(float(probability) - expected) < 1e-9:
            return True
        return original(probability)

    battle.context.random.chance = forced


class ShapeTests(unittest.TestCase):

    def test_entry_shape(self) -> None:
        entry = _entry()
        self.assertEqual(entry["type"], "PASSIVE")
        trigger = entry["triggers"][0]
        self.assertEqual(trigger["event"], "DAMAGE_RECEIVED")
        self.assertEqual(trigger["chance"], 0.35)
        self.assertTrue(trigger["once_per_round"])
        self.assertEqual(trigger["conditions"], {"subject_side": "SELF"})
        types = [a["type"] for a in trigger["actions"]]
        self.assertEqual(types, ["cleanse", "state"])
        self.assertEqual(trigger["actions"][1]["state_id"], "stun")
        self.assertEqual(trigger["actions"][1]["target"], "SINGLE_RANDOM_ENEMY")


class BehaviorTests(unittest.TestCase):

    def test_cleanses_self_and_stuns_enemy_once_per_round(self) -> None:
        battle = _battle(rounds=1)
        _force(battle, 0.35)          # 35% 判定必成
        battle.run()
        holder = _unit(battle, "程普")
        # ① 负面被清除：silence 有 STATE_REMOVED（敌指挥战前施加的）
        removed = _history(battle, EventType.STATE_REMOVED,
                           state_id="silence", target_id=holder.unit_id)
        self.assertTrue(removed, "① 清除自身负面状态")
        # ② 随机敌军单体震慑
        stuns = _history(battle, EventType.STATE_APPLIED, state_id="stun")
        self.assertEqual(len(stuns), 1, "② 震慑 1 名敌军，且每回合只触发一次")
        self.assertNotEqual(stuns[0].target_id, holder.unit_id)
        # ③ 敌方 nuker 打了两下（同回合第二次受伤不重复触发）
        hits = _history(battle, EventType.DAMAGE_DEALT,
                        source_skill_id="nuker")
        self.assertGreaterEqual(len(hits), 2, "敌方同回合打了两段")


if __name__ == "__main__":
    unittest.main()
