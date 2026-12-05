# -*- coding:utf-8 -*-
"""刚勇无前（gang_yong_wu_qian，v4.82）：受兵刃伤害 → 下次行动会心 + 一次性增伤。

口径（用户 2026-12-05 确认）：会心率 +20%（effect_chance）；增伤 65% 用
通用 uses:1（每笔伤害消费一次后移除）；重复受伤 = 刷新不叠加。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import build_battle  # noqa: E402
from battle_arena.config import parse_config  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402

_LIB = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
_SPECIAL = _LIB["special_states"]


def _g(name, speed=100, **extra):
    base = {"name": name, "attack": 300, "defense": 300, "speed": speed,
            "intelligence": 100, "troops": 20000}
    base.update(extra)
    return base


def _entry():
    return json.loads(json.dumps(_LIB["skill_library"]["gang_yong_wu_qian"]))


def _battle(entry, *, enemy_damage=None, rounds=2, seed=5):
    lib = {"probe": entry, "nuker": {
        "id": "nuker", "type": "ACTIVE", "activation_chance": 1.0,
        "damage": enemy_damage or [{"type": "WEAPON", "coefficient": 1.0}],
    }}
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": lib,
        "special_states": _SPECIAL,
        "teams": [
            # 乙先手（普攻打甲触发），甲后手带刚勇无前 + 输出战法
            {"generals": [_g("乙", speed=300)]},
            {"generals": [_g("甲", speed=50, inherent_skill="nuker",
                              carried_skills=["probe"])]},
        ],
    })
    return build_battle(config, seed=seed)


def _events(battle, event_type, **filters):
    out = []
    for e in battle.context.event_bus.history:
        if e.event_type.name != event_type:
            continue
        p = e.payload or {}
        if all(p.get(k) == v for k, v in filters.items()):
            out.append(e)
    return out


class ShapeTests(unittest.TestCase):

    def test_library_entry_shape(self) -> None:
        entry = _entry()
        self.assertEqual(entry["type"], "PASSIVE")
        trigger = entry["triggers"][0]
        self.assertEqual(trigger["event"], "DAMAGE_RECEIVED")
        self.assertEqual(
            trigger["conditions"],
            {"subject_side": "SELF", "damage_types": ["WEAPON"]},
        )
        actions = trigger["actions"][0]["actions"]
        by_state = {a["state_id"]: a for a in actions}
        self.assertEqual(by_state["critical"]["effect_chance"], 0.2)
        self.assertEqual(by_state["arena_outgoing_up"]["rate"], 0.65)
        self.assertEqual(by_state["arena_outgoing_up"]["uses"], 1)
        for a in actions:
            self.assertEqual(a["duration"], 1)


class BehaviorTests(unittest.TestCase):

    def test_weapon_hit_triggers_strategy_does_not(self) -> None:
        # 乙自缴械：只放谋略战法、无兵刃普攻——谋略伤害不应触发。
        disarmer = {
            "id": "disarmer", "type": "PASSIVE", "target": "SELF",
            "triggers": [{
                "event": "PRE_BATTLE_SKILL", "chance": 1.0,
                "actions": [{"type": "state", "state_id": "disarm",
                              "duration": 9, "target": "SELF"}],
            }],
        }
        lib = {"probe": _entry(), "striker": {
            "id": "striker", "type": "ACTIVE", "activation_chance": 1.0,
            "damage": [{"type": "STRATEGY", "coefficient": 1.0}],
        }, "disarmer": disarmer}
        config = parse_config({
            "max_rounds": 2, "seed": 5,
            "skill_library": lib,
            "special_states": _SPECIAL,
            "teams": [
                {"generals": [_g("乙", speed=300, inherent_skill="disarmer",
                                  carried_skills=["striker"])]},
                {"generals": [_g("甲", speed=50, carried_skills=["probe"])]},
            ],
        })
        battle = build_battle(config, seed=5)
        battle.run()
        strategy_hits = _events(battle, "DAMAGE_DEALT", damage_type="STRATEGY")
        self.assertTrue(strategy_hits, "谋略伤害发生过")
        applied = [
            e for e in _events(battle, "STATE_APPLIED",
                               state_id="arena_outgoing_up")
            if e.target_id == "B1"
        ]
        self.assertFalse(applied, "谋略伤害不触发（负向）")

        battle2 = _battle(_entry())
        battle2.run()
        applied2 = [
            e for e in _events(battle2, "STATE_APPLIED",
                               state_id="arena_outgoing_up")
            if e.target_id == "B1"
        ]
        self.assertTrue(applied2, "兵刃伤害触发")

    def test_boost_covers_next_action_first_hit_only(self) -> None:
        # 甲带两段输出：受乙普攻触发后，甲行动的第一段吃 65% 增伤、
        # 第二段回落（uses:1）。
        battle = _battle(_entry(), enemy_damage=[
            {"type": "WEAPON", "coefficient": 0.1},
        ], rounds=1)
        # 给甲两段输出
        battle_lib = {"probe": _entry(), "nuker": {
            "id": "nuker", "type": "ACTIVE", "activation_chance": 1.0,
            "damage": [
                {"type": "WEAPON", "coefficient": 1.0},
                {"type": "WEAPON", "coefficient": 1.0},
            ],
        }}
        config = parse_config({
            "max_rounds": 1, "seed": 5,
            "skill_library": battle_lib,
            "special_states": _SPECIAL,
            "teams": [
                {"generals": [_g("乙", speed=300)]},
                {"generals": [_g("甲", speed=50, inherent_skill="nuker",
                                  carried_skills=["probe"])]},
            ],
        })
        battle = build_battle(config, seed=5)
        # 基线对照
        config_base = parse_config({
            "max_rounds": 1, "seed": 5,
            "skill_library": {"nuker": battle_lib["nuker"]},
            "special_states": _SPECIAL,
            "teams": [
                {"generals": [_g("乙", speed=300)]},
                {"generals": [_g("甲", speed=50, inherent_skill="nuker")]},
            ],
        })
        base = build_battle(config_base, seed=5)
        battle.run()
        base.run()

        def dmg(b):
            return [
                e.payload.get("damage")
                for e in b.context.event_bus.history
                if e.event_type.name == "DAMAGE_DEALT"
                and e.actor_id == "B1"
                and e.payload.get("source_skill_id") == "nuker"
            ]
        boosted, baseline = dmg(battle), dmg(base)
        self.assertEqual(len(boosted), 2)
        self.assertGreater(boosted[0], baseline[0] * 1.4, "第一段吃到增伤")
        self.assertLess(boosted[1], baseline[1] * 1.15, "第二段回落（uses:1）")

    def test_critical_state_applied_to_self(self) -> None:
        battle = _battle(_entry())
        battle.run()
        applied = [
            e for e in _events(battle, "STATE_APPLIED", state_id="critical")
            if e.target_id == "B1"
        ]
        self.assertTrue(applied, "受兵刃伤害后给自己加会心状态")
        params = applied[0].payload.get("runtime_params")
        chance = getattr(params, "chance", None)
        if chance is None and isinstance(params, dict):
            chance = params.get("chance")
        self.assertAlmostEqual(float(chance), 0.2)

    def test_repeated_weapon_hits_refresh_not_stack(self) -> None:
        # 多次受伤只刷新：实例数恒 1（同来源刷新，v4.62 口径）。
        battle = _battle(_entry(), enemy_damage=[
            {"type": "WEAPON", "coefficient": 0.1},
            {"type": "WEAPON", "coefficient": 0.1},
        ], rounds=2)
        counts = set()

        def snapshot(e):
            if e.payload.get("state_id") == "arena_outgoing_up":
                counts.add(len(battle.context.states.find(
                    owner_id="B1", state_id="arena_outgoing_up")))

        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, snapshot)
        battle.run()
        self.assertTrue(counts)
        self.assertEqual(counts, {1}, "重复受伤刷新不叠加（实例恒 1）")


if __name__ == "__main__":
    unittest.main()
