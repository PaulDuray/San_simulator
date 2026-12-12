# -*- coding: utf-8 -*-
"""盛气凌敌（sheng_qi_ling_di，v4.96，2026-12-12，周泰队指挥）。

描述："战斗开始后前2回合，使敌军群体（2人）每回合都有90%的几率陷入
缴械状态，无法进行普通攻击"

口径：
- 前 2 回合 = ACTION_START_SKILLS（携带者行动开始）+ conditions max_round 2；
- 敌军群体（2 人）= CHOOSE_N_RANDOM_ENEMIES 2；
- 每回合 90% 缴械 1 回合，每目标独立掷骰。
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

SKILL_ID = "sheng_qi_ling_di"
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


def _battle(rounds=3, seed=5):
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": {SKILL_ID: _entry()},
        "teams": [
            {"generals": [_g("持有者", speed=300, inherent_skill=SKILL_ID)]},
            {"generals": [
                _g("敌", speed=200, attack=1),
                _g("敌2", position="DEPUTY_1", speed=150, attack=1),
                _g("敌3", position="DEPUTY_2", speed=100, attack=1),
            ]},
        ],
    })
    return build_battle(config, seed=seed)


def _history(battle, event_type, **filters):
    out = []
    for e in battle.context.event_bus.history:
        if e.event_type != event_type:
            continue
        p = e.payload or {}
        if all(p.get(k) == v for k, v in filters.items()):
            out.append(e)
    return out


def _force(battle, expected):
    original = battle.context.random.chance

    def forced(probability):
        if abs(float(probability) - expected) < 1e-9:
            return True
        return original(probability)

    battle.context.random.chance = forced


class ShapeTests(unittest.TestCase):

    def test_entry_shape(self) -> None:
        entry = _entry()
        self.assertEqual(entry["type"], "COMMAND")
        trigger = entry["triggers"][0]
        self.assertEqual(trigger["event"], "ACTION_START_SKILLS")
        self.assertEqual(trigger["conditions"], {"max_round": 2})
        group = trigger["actions"][0]
        self.assertEqual(group["target"], "CHOOSE_N_RANDOM_ENEMIES")
        self.assertEqual(group["target_count"], 2)
        state = group["actions"][0]
        self.assertEqual(state["state_id"], "disarm")
        self.assertEqual(state["chance"], 0.9)
        self.assertEqual(state["duration"], 1)


class BehaviorTests(unittest.TestCase):

    def test_first_two_rounds_disarm_two_enemies(self) -> None:
        battle = _battle(rounds=3)
        _force(battle, 0.9)          # 90% 判定必成
        battle.run()
        applied = _history(battle, EventType.STATE_APPLIED, state_id="disarm",
                           source_skill_id=SKILL_ID)
        # R1 的缴械（duration 1）在 R2 重施时对部分目标尚未到期：控制类
        # ONCE 语义 → 重施被 STATE_APPLICATION_REJECTED（目标仍处于缴械）。
        # REJECTED 也带 source_skill_id，一并计入"每回合覆盖 2 名敌军"。
        rejected = _history(battle, EventType.STATE_APPLICATION_REJECTED,
                            state_id="disarm", source_skill_id=SKILL_ID)
        by_round: dict[int, set] = {}
        for e in applied + rejected:
            by_round.setdefault(e.round_no, set()).add(e.target_id)
        self.assertEqual({len(v) for v in by_round.values()}, {2},
                         "每回合 2 名敌军处于缴械覆盖")
        self.assertEqual(sorted(by_round), [1, 2], "只在第 1、2 回合")

    def test_round3_no_new_disarm(self) -> None:
        battle = _battle(rounds=3)
        _force(battle, 0.9)
        battle.run()
        applied = _history(battle, EventType.STATE_APPLIED, state_id="disarm",
                           source_skill_id=SKILL_ID)
        self.assertTrue(all(e.round_no <= 2 for e in applied),
                        "第 3 回合起不再施加")


if __name__ == "__main__":
    unittest.main()
