# -*- coding: utf-8 -*-
"""肉身铁壁（rou_shen_tie_bi，v4.96，2026-12-12，周泰自带）。

描述："战斗中，为友军承担（30%，友军主将为60%）的伤害效果（承担的兵刃
伤害额外受自身统率影响降低），当友军兵力高于70%时，使其造成伤害提高18%
（受统率影响），若主将为孙权，造成伤害提高的基础值增加至30%。"
（用户口径 2026-12-12：兵刃承担减免以承担比例 30% 为基数受统率放大
a=b=327 c=1 → 满统率 63%；增伤 18% a=b=381 c=1 → 35%）

口径：
- 分担：战前 iterate ALL_ALLIES（排除自己）damage_share——主将位 60%、
  其他 30%（分支 target_position）；
- 兵刃承担减免：share_weapon_reduction 0.30 受统率冻结（引擎侧只对
  WEAPON 伤害缩小分担率）；
- 增伤：持有者行动开始每回合刷新，目标兵力 > 70% 才施加（分支
  target_troops_ratio_above 0.7）；孙权主将时基础 30%（team_commander_names）。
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

SKILL_ID = "rou_shen_tie_bi"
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


# 敌方：一发大兵刃（0.5 兵力打掉 >30% 制造"兵力高于70%"的分界）
_NUKER = {
    "id": "nuker", "type": "ACTIVE", "activation_chance": 1.0,
    "target": "FIXED_ALL_ENEMIES",
    "actions": [
        {"type": "damage", "damage_type": "WEAPON", "coefficient": 0.9,
         "target": "FIXED_ALL_ENEMIES"},
    ],
}


def _battle(team, rounds=1, seed=5):
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": {SKILL_ID: _entry(), "nuker": _NUKER},
        "teams": [ {"generals": team},
                  {"generals": [_g("敌", speed=50, attack=1500,
                                    carried_skills=["nuker"])]} ],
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


class ShapeTests(unittest.TestCase):

    def test_entry_shape(self) -> None:
        entry = _entry()
        self.assertEqual(entry["type"], "PASSIVE")
        self.assertEqual([t["event"] for t in entry["triggers"]],
                         ["PRE_BATTLE_SKILL", "ACTION_START_SKILLS"])
        share_cond = entry["triggers"][0]["actions"][0]
        self.assertEqual(share_cond["iterate"], "ALL_ALLIES")
        share_state = share_cond["actions"][0]
        self.assertEqual(share_state["state_id"], "damage_share")
        self.assertEqual(share_state["rate"], 0.3)
        self.assertEqual(share_state["share_weapon_reduction"], 0.3)
        self.assertEqual(share_state["share_weapon_reduction_scaling"],
                         {"attribute": "DEFENSE", "a": 327, "b": 327, "c": 1})
        self.assertEqual(
            share_cond["branches"][0]["overrides"]["1"]["rate"], 0.6)
        buff_cond = entry["triggers"][1]["actions"][0]
        buff_state = buff_cond["actions"][0]
        self.assertEqual(buff_state["state_id"], "arena_outgoing_up")
        self.assertEqual(buff_state["rate"], 0.18)
        self.assertEqual(buff_state["rate_scaling"],
                         {"attribute": "DEFENSE", "a": 381, "b": 381, "c": 1})
        self.assertEqual(
            buff_cond["branches"][0]["conditions"],
            {"all": [{"target_troops_ratio_above": 0.7},
                     {"team_commander_names": ["孙权"]}]})


class BehaviorTests(unittest.TestCase):

    def test_share_rates_by_position_and_weapon_reduction(self) -> None:
        # 主将位友军 60% / 副将位友军 30%；兵刃承担减免按周泰统率冻结。
        team = [
            _g("主将友军", defense=100, speed=200),
            _g("周泰", position="DEPUTY_1", defense=327,
               inherent_skill=SKILL_ID, speed=300),
            _g("副将友军", position="DEPUTY_2", defense=100),
        ]
        from sgs_v2.battle_core.stage9_state_params import DamageShareStateParams
        battle = _battle(team)
        seen: dict[str, object] = {}

        def on_applied(event):
            p = event.payload or {}
            if p.get("state_id") == "damage_share" and p.get(
                    "source_skill_id") == SKILL_ID:
                unit = next(u for u in battle.context.units.values()
                            if u.unit_id == event.target_id)
                seen[unit.name] = battle.context.states.find(
                    owner_id=event.target_id, state_id="damage_share")[0
                ].runtime_params

        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, on_applied)
        battle.run()
        zhou = _unit(battle, "周泰")
        self.assertNotIn("周泰", seen, "不给自己分担")
        self.assertIn("主将友军", seen)
        self.assertIn("副将友军", seen)
        cmd_params = seen["主将友军"]
        dep_params = seen["副将友军"]
        self.assertIsInstance(cmd_params, DamageShareStateParams)
        self.assertAlmostEqual(
            cmd_params.ratio.numerator / cmd_params.ratio.denominator, 0.6,
            msg="友军主将承担 60%")
        self.assertAlmostEqual(
            dep_params.ratio.numerator / dep_params.ratio.denominator, 0.3,
            msg="其他友军承担 30%")
        # 兵刃减免冻结值 = 0.3 × (1+D/327)，D = 周泰施加时实时统率
        from battle_arena import scaling as _scaling
        battle_probe = _battle(team)
        zhou_probe = None

        def on_round(event):
            nonlocal zhou_probe
            zhou_probe = _scaling.unit_attribute_value(
                battle_probe.context,
                next(u for u in battle_probe.context.units.values()
                     if u.name == "周泰"), "DEFENSE")

        battle_probe.context.event_bus.subscribe(
            EventType.ROUND_STARTED, on_round)
        battle_probe.run()
        expected = 0.3 * (1 + zhou_probe / 327)
        self.assertAlmostEqual(
            cmd_params.weapon_share_reduction.numerator
            / cmd_params.weapon_share_reduction.denominator,
            expected, delta=1e-6,
            msg="兵刃承担减免按施加时统率冻结")
        self.assertAlmostEqual(
            dep_params.weapon_share_reduction.numerator
            / dep_params.weapon_share_reduction.denominator,
            expected, delta=1e-6)

    def test_buff_requires_troops_above_70(self) -> None:
        # 敌方先手（速度 500）全体兵刃：R1 周泰行动时两友军仍 > 70% 都获得
        # 增伤；R2 脆皮友军掉到 ~61% 不再获得（防御差制造分界）。
        config = parse_config({
            "max_rounds": 2, "seed": 5,
            "skill_library": {SKILL_ID: _entry(), "nuker": _NUKER},
            "teams": [
                {"generals": [
                    _g("主将友军", defense=3000, speed=200),
                    _g("周泰", position="DEPUTY_1", defense=381,
                       inherent_skill=SKILL_ID, speed=300),
                    _g("脆皮友军", position="DEPUTY_2", defense=100,
                       speed=100),
                ]},
                {"generals": [_g("敌", speed=500, attack=1500,
                                  carried_skills=["nuker"])]},
            ],
        })
        battle = build_battle(config, seed=5)
        battle.run()
        applied = _history(battle, EventType.STATE_APPLIED,
                           state_id="arena_outgoing_up",
                           source_skill_id=SKILL_ID)
        # R1 施加的状态在 R2 重施时尚未到期 → 覆盖走 STATE_REFRESHED
        #（payload 无 source_skill_id，按阵容内唯一性并入同回合统计）。
        refreshed = _history(battle, EventType.STATE_REFRESHED,
                             state_id="arena_outgoing_up")
        full = _unit(battle, "主将友军")
        wounded = _unit(battle, "脆皮友军")
        r1 = {e.target_id for e in applied if e.round_no == 1}
        r2 = {e.target_id for e in applied + refreshed if e.round_no == 2}
        self.assertEqual(r1, {full.unit_id, wounded.unit_id},
                         "R1 两友军兵力 > 70%：都获得增伤")
        self.assertEqual(r2, {full.unit_id},
                         "R2 脆皮友军兵力 ~61% ≤ 70%：不再获得")

    def test_sun_quan_commander_upgrades_base(self) -> None:
        # 主将为孙权：增伤基础值 30%（仍受统率缩放）。
        battle = _battle([
            _g("孙权", defense=100, speed=200),
            _g("周泰", position="DEPUTY_1", defense=381,
               inherent_skill=SKILL_ID, speed=300),
        ])
        rates: list[float] = []

        def on_applied(event):
            p = event.payload or {}
            if (p.get("state_id") == "arena_outgoing_up"
                    and p.get("source_skill_id") == SKILL_ID):
                inst = battle.context.states.find(
                    owner_id=event.target_id,
                    state_id="arena_outgoing_up",
                )[0]
                params = inst.runtime_params
                rates.append(float(getattr(params, "rate", 0.0)))

        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, on_applied)
        battle.run()
        self.assertTrue(rates, "孙权主将：增伤已施加")
        # 基础 0.30 × (1+D/381)，D = 周泰实时统率（381×1.2 = 457.2）
        from battle_arena import scaling as _scaling
        d_value = _scaling.unit_attribute_value(
            battle.context, _unit(battle, "周泰"), "DEFENSE")
        for rate in rates:
            self.assertAlmostEqual(rate, 0.30 * (1 + d_value / 381),
                                   delta=1e-6, msg="孙权主将基础值 30%")


if __name__ == "__main__":
    unittest.main()
