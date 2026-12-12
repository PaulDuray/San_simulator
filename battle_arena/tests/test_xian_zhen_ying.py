# -*- coding: utf-8 -*-
"""陷阵营（xian_zhen_ying，v4.96，2026-12-12，SP袁绍队兵种战法）。

描述："将盾兵进阶为无往不利的陷阵营：我军全体武力、统率提高22点，战斗前
3回合获得急救状态，受到伤害时有40%概率获得治疗（治疗率60%，受智力影响）；
若高顺统领，则治疗触发概率和治疗率将额外受统率影响。"
（高顺分支 a=b=500, c=1，2026-12-12 用户给定；heal_coefficient_scaling
为 v4.96 新键——施加时冻结倍率）

口径：
- 我军全体武统 +22 = 战前 attribute flat 22，duration 99 不可驱散；
- 前 3 回合急救 = first_aid recovery_model TREATMENT + INTELLIGENCE，
  effect_chance 0.4 / heal_coefficient 0.6，duration 3；
- 高顺统领（owner_names 分支）= 概率与治疗率施加时按统率冻结放大。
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

SKILL_ID = "xian_zhen_ying"
_LIB = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))


def _entry():
    skill = json.loads(json.dumps(_LIB["skill_library"][SKILL_ID]))
    skill["id"] = SKILL_ID
    return skill


def _g(name, position="COMMANDER", speed=100, **extra):
    base = {"name": name, "position": position, "troops": 20000,
            "attack": 300, "defense": 300, "speed": speed, "intelligence": 100,
            "troop_type": "SHIELD", "aptitudes": {"SHIELD": "S"}}
    base.update(extra)
    return base


def _config(holder_name, defense):
    return parse_config({
        "max_rounds": 1, "seed": 5,
        "skill_library": {SKILL_ID: _entry()},
        "teams": [
            {"generals": [
                _g(holder_name, speed=300, defense=defense,
                   inherent_skill=SKILL_ID),
                _g("队友乙", position="DEPUTY_1", speed=200),
            ]},
            {"generals": [_g("敌", speed=50, attack=1)]},
        ],
    })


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


def _first_aid_params(battle):
    """战前施加完成时（第一个 ROUND_STARTED 回调）抓 first_aid 实例参数。"""
    captured: list = []

    def on_round_started(event):
        for instance in battle.context.states.find(state_id="first_aid"):
            params = instance.runtime_params
            captured.append(params)

    battle.context.event_bus.subscribe(EventType.ROUND_STARTED,
                                        on_round_started)
    battle.run()
    return captured


class ShapeTests(unittest.TestCase):

    def test_entry_shape(self) -> None:
        entry = _entry()
        self.assertEqual(entry["type"], "TROOP")
        self.assertEqual(entry["required_troop_type"], "SHIELD")
        self.assertEqual(entry["special_troop_id"], "XIANZHEN")
        pre = entry["triggers"][0]["actions"]
        attr = pre[0]
        self.assertEqual(attr["target"], "FIXED_ALL_TEAM")
        self.assertEqual(attr["attribute"], ["attack", "defense"])
        self.assertEqual(attr["amount"], 22)
        self.assertEqual(attr["duration"], 99)
        self.assertFalse(attr["removable"])
        cond = pre[1]
        self.assertEqual(cond["iterate"], "SELF")
        branch = cond["branches"][0]
        self.assertEqual(branch["conditions"],
                         {"owner_names": ["高顺", "SP高顺"]})
        override = branch["overrides"]["1"]
        self.assertEqual(override["effect_chance"], 0.4)
        self.assertEqual(override["effect_chance_scaling"],
                         {"attribute": "DEFENSE", "a": 500, "b": 500, "c": 1})
        self.assertEqual(override["heal_coefficient"], 0.6)
        self.assertEqual(override["heal_coefficient_scaling"],
                         {"attribute": "DEFENSE", "a": 500, "b": 500, "c": 1})
        fallback_state = cond["actions"][0]
        self.assertEqual(fallback_state["state_id"], "first_aid")
        self.assertEqual(fallback_state["recovery_model"], "TREATMENT")
        self.assertEqual(fallback_state["attribute"], "INTELLIGENCE")
        self.assertEqual(fallback_state["effect_chance"], 0.4)
        self.assertEqual(fallback_state["heal_coefficient"], 0.6)
        self.assertEqual(fallback_state["duration"], 3)


class BehaviorTests(unittest.TestCase):

    def test_all_team_attribute_up_and_basic_first_aid(self) -> None:
        # 普通统领（非高顺）：概率/治疗率不吃统率缩放。
        battle = build_battle(_config("统领", defense=400), seed=5)
        params = _first_aid_params(battle)
        self.assertEqual(len(params), 2, "我军全体（2 人）获得急救")
        for p in params:
            self.assertAlmostEqual(p.probability, 0.4)
            self.assertAlmostEqual(
                p.recovery_potency_context.heal_coefficient, 0.6)

    def test_all_team_attack_defense_up_22(self) -> None:
        # 对照场（无战法）取基础值，带战法场第 1 回合读实时属性：差 = +22。
        def first_round_defense(with_skill):
            config = _config("统领", defense=400)
            if not with_skill:
                config = parse_config({
                    "max_rounds": 1, "seed": 5, "skill_library": {},
                    "teams": [
                        {"generals": [
                            _g("统领", speed=300, defense=400),
                            _g("队友乙", position="DEPUTY_1", speed=200),
                        ]},
                        {"generals": [_g("敌", speed=50, attack=1)]},
                    ],
                })
            battle = build_battle(config, seed=5)
            snapshots: list[float] = []

            def on_round_started(event):
                snapshots.append(scaling.unit_attribute_value(
                    battle.context, _unit(battle, "统领"), "DEFENSE"))

            battle.context.event_bus.subscribe(EventType.ROUND_STARTED,
                                                on_round_started)
            battle.run()
            return snapshots[0]

        with_skill = first_round_defense(True)
        without_skill = first_round_defense(False)
        self.assertAlmostEqual(with_skill, without_skill + 22, delta=1e-6,
                               msg="我军全体统率 +22")

    def test_gao_shun_branch_freezes_scaled_params(self) -> None:
        # 高顺统领：施加时按实时统率冻结放大（defense 400 + S 适性）。
        battle = build_battle(_config("高顺", defense=400), seed=5)
        holder = _unit(battle, "高顺")
        defense_at_apply: list[float] = []

        def on_round_started(event):
            defense_at_apply.append(scaling.unit_attribute_value(
                battle.context, holder, "DEFENSE"))

        battle.context.event_bus.subscribe(EventType.ROUND_STARTED,
                                            on_round_started)
        params = _first_aid_params(battle)
        self.assertEqual(len(params), 2)
        factor = (defense_at_apply[0] + 500) / 500
        for p in params:
            self.assertAlmostEqual(p.probability, 0.4 * factor, places=6,
                                   msg="触发概率 0.4×(统率+500)/500")
            self.assertAlmostEqual(
                p.recovery_potency_context.heal_coefficient,
                0.6 * factor, places=6,
                msg="治疗率 0.6×(统率+500)/500（施加时冻结）")


if __name__ == "__main__":
    unittest.main()
