# -*- coding: utf-8 -*-
"""围师必阙（wei_shi_bi_que，v4.96，2026-12-12，SP朱儁自带）。

描述："战斗中，当敌军群体（2人）处于溃逃或叛逃状态时压制敌军，使敌军
造成的谋略伤害降低39%（受统率影响，触发后每回合递减1/3），战斗第2回合，
使敌军全体进入叛逃状态（伤害率120%，受武力或智力最高一项影响，无视
防御），持续2回合；自身为主将时，谋略伤害降低值提升至45%。"
（受统率影响 a=b=398 c=1 → 满统率 75%，2026-12-12 用户给定）

口径：
- 压制条件 = enemy_state_holders_min（敌方 rout/rebellion 持有数 ≥2）；
- 谋略减伤 = arena_outgoing_down damage_type STRATEGY + round_decay 1/3
  （触发后每回合线性递减 39→26→13→0）；
- R2 叛逃 = rebellion 120%（引擎原生：受武或智最高、无视防御）；
- 主将 45% = owner_position COMMANDER 分支覆盖 rate。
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
from battle_arena.damage_rules import ArenaModifierParams  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402

SKILL_ID = "wei_shi_bi_que"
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


# 配合战法：敌方指挥战前给两名敌军施加溃逃（制造 enemy_state_holders_min）。
_ROUTER = {
    "id": "router", "type": "COMMAND", "target": "SELF",
    "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
        {"type": "state", "state_id": "rout",
         "continuous_damage_coefficient": 0.5,
         "target": "FIXED_ALL_TEAM", "duration": 9, "removable": True},
    ]}],
}


def _config(*, holder_position="COMMANDER", with_router=True, rounds=4,
            holder_defense=398):
    holder = _g("SP朱儁", position=holder_position, defense=holder_defense,
                speed=300, inherent_skill=SKILL_ID)
    team_a = [holder]
    if holder_position != "COMMANDER":
        team_a.insert(0, _g("主将", speed=200))
    enemies = [
        _g("敌甲", speed=150, attack=1),
        _g("敌乙", position="DEPUTY_1", speed=100, attack=1),
    ]
    if with_router:
        enemies[0] = _g("敌甲", speed=150, attack=1,
                        inherent_skill="router")
    library = {SKILL_ID: _entry()}
    if with_router:
        library["router"] = _ROUTER
    return parse_config({
        "max_rounds": rounds, "seed": 5,
        "skill_library": library,
        "teams": [{"generals": team_a}, {"generals": enemies}],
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
        self.assertEqual(entry["type"], "COMMAND")
        suppress, rebellion = entry["triggers"]
        self.assertEqual(suppress["event"], "ACTION_START_SKILLS")
        cond = suppress["actions"][0]
        state = cond["actions"][0]
        self.assertEqual(state["state_id"], "arena_outgoing_down")
        self.assertEqual(state["rate"], 0.39)
        self.assertEqual(state["damage_type"], "STRATEGY")
        self.assertAlmostEqual(state["round_decay"], 0.3333, places=4)
        self.assertEqual(state["rate_scaling"],
                         {"attribute": "DEFENSE", "a": 398, "b": 398, "c": 1})
        self.assertEqual(
            cond["branches"][1]["conditions"],
            {"enemy_state_holders_min": {"states": ["rout", "rebellion"],
                                         "count": 2}})
        self.assertEqual(cond["branches"][0]["overrides"]["1"]["rate"], 0.45)
        self.assertEqual(rebellion["conditions"], {"min_round": 2,
                                                   "max_round": 2})
        self.assertEqual(rebellion["actions"][0]["state_id"], "rebellion")
        self.assertAlmostEqual(
            rebellion["actions"][0]["continuous_damage_coefficient"], 1.2)


class BehaviorTests(unittest.TestCase):

    def test_suppression_requires_two_dot_holders(self) -> None:
        # 敌方自带 router：战前两名敌军都带溃逃 → R1 持有者行动时压制落地；
        # 无 router（无人带溃逃）时不施加。
        battle = build_battle(_config(with_router=True), seed=5)
        battle.run()
        applied = _history(battle, EventType.STATE_APPLIED,
                           state_id="arena_outgoing_down",
                           source_skill_id=SKILL_ID)
        self.assertTrue(applied, "两名敌军带溃逃：压制施加")
        # 冻结幅度 = 0.39 × (1+统率/398)（主将位 → 基础 0.45）
        battle_probe = build_battle(_config(with_router=True), seed=5)
        holder = _unit(battle_probe, "SP朱儁")
        d_value = scaling.unit_attribute_value(
            battle_probe.context, holder, "DEFENSE")
        params = None

        def on_applied(event):
            nonlocal params
            p = event.payload or {}
            if (p.get("state_id") == "arena_outgoing_down"
                    and p.get("source_skill_id") == SKILL_ID):
                params = battle_probe.context.states.find(
                    owner_id=event.target_id,
                    state_id="arena_outgoing_down")[0].runtime_params

        battle_probe.context.event_bus.subscribe(
            EventType.STATE_APPLIED, on_applied)
        battle_probe.run()
        self.assertIsInstance(params, ArenaModifierParams)
        self.assertAlmostEqual(params.rate, 0.45 * (1 + d_value / 398),
                               delta=1e-6, msg="主将基础 45% 受统率放大")
        self.assertAlmostEqual(params.round_decay, 0.3333, places=4)
        self.assertEqual(params.damage_type.name, "STRATEGY")

        battle_no = build_battle(_config(with_router=False), seed=5)
        battle_no.run()
        applied_no = _history(battle_no, EventType.STATE_APPLIED,
                              state_id="arena_outgoing_down",
                              source_skill_id=SKILL_ID)
        self.assertTrue(all(e.round_no >= 3 for e in applied_no),
                        "R1 无人带溃逃/叛逃：不压制（R2 自身叛逃落地后"
                        "R3 起条件成立属正确行为）")

    def test_rebellion_applied_round2_only(self) -> None:
        battle = build_battle(_config(rounds=3), seed=5)
        battle.run()
        applied = _history(battle, EventType.STATE_APPLIED,
                           state_id="rebellion",
                           source_skill_id=SKILL_ID)
        rounds_seen = {e.round_no for e in applied}
        self.assertEqual(rounds_seen, {2}, "只在第 2 回合施加叛逃")
        enemies = {_unit(battle, "敌甲").unit_id, _unit(battle, "敌乙").unit_id}
        self.assertEqual({e.target_id for e in applied}, enemies,
                         "敌军全体")


if __name__ == "__main__":
    unittest.main()
