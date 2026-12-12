# -*- coding: utf-8 -*-
"""御敌屏障（yu_di_ping_zhang，v4.96，2026-12-12，周泰队备选指挥）。

描述："战斗前4回合，使我军群体（2人）受到的伤害降低25%。"

口径：
- 前 4 回合 = 战前施加 expires_round 4（暂避其锋同型）；
- 我军群体（2 人）= CHOOSE_N_RANDOM_TEAM 2（min=max 写死防截断）；
- 受到的伤害降低 25% = arena_incoming_down rate 0.25。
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

SKILL_ID = "yu_di_ping_zhang"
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


def _battle(rounds=5, seed=5):
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": {SKILL_ID: _entry()},
        "teams": [
            {"generals": [
                _g("持有者", speed=300, inherent_skill=SKILL_ID),
                _g("队友乙", position="DEPUTY_1", speed=200),
                _g("队友丙", position="DEPUTY_2", speed=100),
            ]},
            {"generals": [_g("敌", speed=10, attack=1)]},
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
        self.assertEqual(entry["type"], "COMMAND")
        trigger = entry["triggers"][0]
        self.assertEqual(trigger["event"], "PRE_BATTLE_SKILL")
        group = trigger["actions"][0]
        self.assertEqual(group["type"], "group")
        self.assertEqual(group["target"], "CHOOSE_N_RANDOM_TEAM")
        self.assertEqual(group["target_count"], 2)
        state = group["actions"][0]
        self.assertEqual(state["state_id"], "arena_incoming_down")
        self.assertEqual(state["rate"], 0.25)
        self.assertEqual(state["expires_round"], 4)


class BehaviorTests(unittest.TestCase):

    def test_two_allies_get_incoming_down_expires_round4(self) -> None:
        battle = _battle(rounds=5)
        battle.run()
        team = {name: _unit(battle, name)
                for name in ("持有者", "队友乙", "队友丙")}
        team_ids = {u.unit_id for u in team.values()}
        applied = _history(battle, EventType.STATE_APPLIED,
                           state_id="arena_incoming_down",
                           source_skill_id=SKILL_ID)
        targets = {e.target_id for e in applied}
        self.assertEqual(len(targets), 2, "群体（2 人）")
        self.assertTrue(targets <= team_ids, "只给我军")
        self.assertEqual(len(applied), 2, "只施加一次，无重复")
        # 前 4 回合有效、第 5 回合到期
        expired = _history(battle, EventType.STATE_EXPIRED,
                           state_id="arena_incoming_down")
        self.assertEqual({e.round_no for e in expired}, {5}, "第 5 回合到期")


if __name__ == "__main__":
    unittest.main()
