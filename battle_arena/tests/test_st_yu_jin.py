# -*- coding: utf-8 -*-
"""ST于禁（st_yu_jin，v5.11）+ 当敌制决。

口径（用户 2026-12-18 裁决，同持节镇西）：a/b 校准基准 =
(加点后面板 × 1.2 + 20) × 1.1（b = 92.4 恒定）；保「翻倍 + 三倍」
两点 + floor 8% 保底。受击后使伤害来源受伤 +8% 可叠加（无上限）。
政治/魅力照搬三战普通于禁（slgsim：57/0.7、53/0.4）。
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import build_battle  # noqa: E402
from battle_arena.config import (  # noqa: E402
    AttributeScaling,
    parse_config,
)
from sgs_v2.battle_core.events import EventType  # noqa: E402

_LIB = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
_SPECIAL = _LIB["special_states"]

_SKILL = _LIB["skill_library"]["st_dang_di_zhi_jue"]
_LIB_MAP = {"st_dang_di_zhi_jue": _SKILL}

# 于禁统率锚点（v5.11 解算）：a=-157.828、面板1=242.9、b=92.4。
_YU_JIN_A = -157.828
_PANEL1 = 242.9


def _cal(panel: float) -> float:
    return (round(panel, 1) * 1.2 + 20) * 1.1


def _g(name, speed=100, attack=200, defense=200, intelligence=200, **extra):
    base = {"name": name, "attack": attack, "defense": defense,
            "speed": speed, "intelligence": intelligence, "troops": 10000}
    base.update(extra)
    return base


def _battle(teams, *, skill_lib=None, rounds=4, seed=7):
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": skill_lib or {},
        "special_states": _SPECIAL,
        "teams": teams,
    })
    return build_battle(config, seed=seed)


def _history(battle, *names):
    return [
        e for e in battle.context.event_bus.history
        if e.event_type.name in names
    ]


def _yu_jin(with_skill=True, **extra):
    # SPEAR A 适性 ×1.0 → 实时统率 = 面板；默认统率=cal1（翻倍点）。
    general = _g("ST于禁", speed=90, defense=_cal(_PANEL1),
                 position="COMMANDER", troop_type="SPEAR",
                 inherent_skill="st_dang_di_zhi_jue" if with_skill else None)
    general.update(extra)
    return general


def _enemies(*, attack=200):
    return [
        _g("敌甲", speed=60, attack=attack, position="COMMANDER",
           troop_type="SPEAR"),
        _g("敌乙", speed=55, attack=attack, position="DEPUTY_1",
           troop_type="SPEAR"),
        _g("敌丙", speed=50, attack=attack, position="DEPUTY_2",
           troop_type="SPEAR"),
    ]


class ShapeTests(unittest.TestCase):

    def test_general_shape(self) -> None:
        g = json.loads(
            (ROOT / "data" / "generals.json").read_text(encoding="utf-8")
        )["general_library"]["st_yu_jin"]
        self.assertEqual(g["name"], "ST于禁")
        self.assertEqual(g["faction"], "魏")
        self.assertEqual(g["command_cost"], 6)
        self.assertEqual(g["star"], 5)
        self.assertEqual(
            g["aptitudes"],
            {"CAVALRY": "C", "SHIELD": "S", "BOW": "C",
             "SPEAR": "A", "SIEGE": "A"},
        )
        expected = {"attack": (85.0, 2.00), "intelligence": (62.0, 0.8),
                    "defense": (90.0, 2.10), "speed": (43.0, 0.58),
                    # 政治/魅力照搬三战普通于禁（slgsim 抓取，已校验
                    # 50 级 = base + 49 × growth）
                    "politics": (57.0, 0.7), "charisma": (53.0, 0.4)}
        for key, (base, growth) in expected.items():
            self.assertEqual(g["base_attributes"][key], base)
            self.assertEqual(g["growth"][key], growth)
        self.assertEqual(g["inherent_skill"], "st_dang_di_zhi_jue")

    def test_skill_shape(self) -> None:
        t1, t2 = _SKILL["triggers"]
        self.assertEqual(_SKILL["type"], "COMMAND")
        # 战前自减伤 50% 整场
        self.assertEqual(t1["event"], "PRE_BATTLE_SKILL")
        self.assertEqual(t1["actions"][0]["state_id"], "arena_incoming_down")
        self.assertEqual(t1["actions"][0]["rate"], 0.5)
        self.assertEqual(t1["actions"][0]["duration"], 99)
        # 受击后来源受伤 +8% 可叠加（无上限：不写 max_stacks）
        self.assertEqual(t2["event"], "DAMAGE_RECEIVED")
        self.assertEqual(t2["conditions"], {"subject_side": "SELF"})
        action = t2["actions"][0]
        self.assertEqual(action["state_id"], "arena_incoming_up")
        self.assertEqual(action["target"], "TRIGGER_COUNTERPART")
        self.assertEqual(action["rate"], 0.08)
        self.assertEqual(action["rate_floor"], 0.08)
        self.assertEqual(action["stack_mode"], "accumulate")
        self.assertNotIn("max_stacks", action, "无上限叠层不写 max_stacks")
        self.assertEqual(action["duration"], 99)
        self.assertEqual(action["removable"], True)


class ScalingTests(unittest.TestCase):
    """校准点：全统率加点 → factor 2（8%→16%）；满配 → 3（24%）；
    低属性 factor 0 → floor 8% 保底。"""

    def test_anchor_points(self) -> None:
        raw = _SKILL["triggers"][1]["actions"][0]["rate_scaling"]
        scaling = AttributeScaling(
            attribute=raw["attribute"], a=raw["a"], b=raw["b"], c=raw["c"]
        )
        self.assertEqual(raw["attribute"], "DEFENSE")
        self.assertAlmostEqual(raw["a"], _YU_JIN_A, places=3)
        self.assertAlmostEqual(raw["b"], 92.4, places=3)
        self.assertAlmostEqual(scaling.factor(_cal(_PANEL1)), 2.0, places=6)
        self.assertAlmostEqual(scaling.factor(_cal(_PANEL1) + 92.4), 3.0,
                               places=6)
        self.assertEqual(scaling.factor(50.0), 0.0)

    def test_runtime_first_stack_rate(self) -> None:
        # 运行时校准点：于禁统率=cal1 → 来源首层受伤提升 16%。
        battle = _battle(
            [
                {"generals": [_yu_jin()]},
                {"generals": _enemies()},
            ],
            skill_lib=_LIB_MAP, rounds=2, seed=7,
        )
        rates = []

        def snap(event) -> None:
            if (event.payload or {}).get("state_id") != "arena_incoming_up":
                return
            if event.event_type.name != "STATE_APPLIED":
                return
            for inst in battle.context.states.states_of(event.target_id):
                if inst.state_id == "arena_incoming_up":
                    rates.append(float(inst.runtime_params.rate))
                    break

        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, snap)
        battle.run()
        self.assertTrue(rates, "受击后应给来源施加受伤提升")
        self.assertAlmostEqual(min(rates), 0.16, places=6,
                               msg=f"翻倍点首层应 16%：{rates}")


class EffectTests(unittest.TestCase):

    @staticmethod
    def _incoming_total(with_skill: bool) -> int:
        battle = _battle(
            [
                {"generals": [_yu_jin(with_skill)]},
                {"generals": _enemies()},
            ],
            skill_lib=_LIB_MAP if with_skill else {},
            rounds=2, seed=7,
        )
        battle.run()
        return sum(
            int((event.payload or {}).get("damage", 0))
            for event in _history(battle, "DAMAGE_DEALT")
            if event.target_id == "A1"
            and int((event.payload or {}).get("damage", 0)) > 0
        )

    def test_pre_battle_halves_incoming(self) -> None:
        # 战前 50% 减伤：同 seed 对照，带战法的于禁受到的总伤害更低。
        with_skill = self._incoming_total(True)
        without_skill = self._incoming_total(False)
        self.assertGreater(without_skill, 0, "对照局于禁应受到伤害")
        self.assertLess(
            with_skill, without_skill,
            f"战前减伤应显著降低所受伤害：{with_skill} vs {without_skill}",
        )

    def test_source_stacks_no_cap(self) -> None:
        # 伤害来源身上的受伤提升无上限：6 回合内同一来源叠超 4 层。
        battle = _battle(
            [
                {"generals": [_yu_jin()]},
                {"generals": _enemies()},
            ],
            skill_lib=_LIB_MAP, rounds=6, seed=7,
        )
        battle.run()
        per_source = {"B1": 0, "B2": 0, "B3": 0}
        for event in _history(battle, "STATE_APPLIED", "STATE_REFRESHED"):
            if ((event.payload or {}).get("state_id") == "arena_incoming_up"
                    and event.target_id in per_source):
                per_source[event.target_id] += 1
        self.assertTrue(any(per_source.values()),
                        "受击后应给来源施加受伤提升")
        self.assertGreater(
            max(per_source.values()), 4,
            f"无上限叠层应能超过 4 层：{per_source}",
        )


if __name__ == "__main__":
    unittest.main()
