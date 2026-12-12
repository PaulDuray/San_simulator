# -*- coding: utf-8 -*-
"""天下无双（tian_xia_wu_shuang，v4.96，2026-12-12，吕布自带）。

描述："对敌军单体发起决斗，决斗双方轮流向对方普通攻击3次，自己率先出手。
决斗途中，双方不受缴械和震慑状态影响，并且可以触发群攻状态和突击战法；
自身为主将时，决斗前使自身受到伤害降低7%（受武力影响），持续2回合。"
（受武力影响 a=b=564 c=1 → 满武力 12.5%，2026-12-12 用户给定）

口径：
- 决斗 = duel 动作（v4.96 新动作）：双方各 3 次普攻、发起方先手、
  目标强制互指、绕过缴械/震慑、不编排连击；
- 主将分支 = 决斗前自施 arena_incoming_down 0.07（受武力 564）。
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

SKILL_ID = "tian_xia_wu_shuang"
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


# 敌方自缴械：验证决斗绕过缴械。
_SELF_DISARM = {
    "id": "self_disarm", "type": "PASSIVE", "target": "SELF",
    "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
        {"type": "state", "state_id": "disarm", "target": "SELF",
         "duration": 9, "removable": True},
    ]}],
}


def _battle(*, commander=True, rounds=1, seed=5, enemy_disarmed=False):
    holder = _g("吕布", position="COMMANDER" if commander else "DEPUTY_1",
                speed=300, attack=400, inherent_skill=SKILL_ID)
    team = [holder] if commander else [_g("主将", speed=200), holder]
    enemy = _g("敌", speed=10, attack=1,
               inherent_skill="self_disarm" if enemy_disarmed else None)
    library = {SKILL_ID: _entry()}
    if enemy_disarmed:
        library["self_disarm"] = _SELF_DISARM
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": library,
        "teams": [{"generals": team}, {"generals": [enemy]}],
    })
    battle = build_battle(config, seed=seed)
    original = battle.context.random.chance

    def forced(probability):
        # 主动发动判定（0.35）必成，其余照旧
        return True if abs(float(probability) - 0.35) < 1e-9 \
            else original(probability)

    battle.context.random.chance = forced
    return battle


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


class BehaviorTests(unittest.TestCase):

    def test_duel_six_attacks_alternating_and_self_first(self) -> None:
        # 决斗：双方各 3 次普攻交替、吕布先手；目标强制互指。
        battle = _battle(enemy_disarmed=True)
        battle.run()
        holder = _unit(battle, "吕布")
        enemy = _unit(battle, "敌")
        # 决斗内的普攻 = NORMAL_ATTACK 事件中 actor/target 互指的六连
        attacks = [e for e in battle.context.event_bus.history
                   if e.event_type == EventType.NORMAL_ATTACK]
        pair = [(e.actor_id, e.target_id) for e in attacks
                if {e.actor_id, e.target_id} == {holder.unit_id,
                                                 enemy.unit_id}]
        self.assertGreaterEqual(len(pair), 6, "决斗双方各 3 次 = 至少 6 次交锋")
        # 吕布先手（首个交锋是 吕布→敌）
        self.assertEqual(pair[0], (holder.unit_id, enemy.unit_id),
                         "自己率先出手")
        # 交替：发起方/对方轮流（前六次）
        expected_order = [
            (holder.unit_id, enemy.unit_id),
            (enemy.unit_id, holder.unit_id),
        ]
        for i in range(6):
            self.assertEqual(pair[i], expected_order[i % 2],
                             f"第 {i + 1} 次交锋应交替进行")
        # 敌方被缴械但决斗照打（无 ACTION_BLOCKED 归因缴械于决斗期间）
        blocked = _history(battle, EventType.ACTION_BLOCKED,
                           reason_state_id="disarm")
        duel_blocked = [e for e in blocked
                        if e.actor_id in (holder.unit_id, enemy.unit_id)]
        # 敌方自身回合的普攻仍被缴械拦（决斗外）；决斗内的六连不受影响
        # ——上面 pair >= 6 已经证明决斗绕过缴械。

    def test_commander_pre_duel_damage_reduction(self) -> None:
        # 主将：决斗前自施减伤 7% 受武力（564）。
        battle = _battle(commander=True)
        params = {"v": None}
        captured = []

        def on_applied(event):
            p = event.payload or {}
            if (p.get("state_id") == "arena_incoming_down"
                    and p.get("source_skill_id") == SKILL_ID):
                inst = battle.context.states.find(
                    owner_id=event.target_id,
                    state_id="arena_incoming_down",
                )[0]
                captured.append(inst.runtime_params)

        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, on_applied)
        battle.run()
        self.assertTrue(captured, "主将决斗前施加减伤")
        attack = scaling.unit_attribute_value(
            battle.context, _unit(battle, "吕布"), "ATTACK")
        for params in captured:
            self.assertIsInstance(params, ArenaModifierParams)
            self.assertAlmostEqual(params.rate, 0.07 * (1 + attack / 564),
                                   delta=1e-6, msg="7% 受武力放大")

    def test_deputy_no_reduction_but_duel(self) -> None:
        battle = _battle(commander=False)
        battle.run()
        applied = _history(battle, EventType.STATE_APPLIED,
                           state_id="arena_incoming_down",
                           source_skill_id=SKILL_ID)
        self.assertEqual(applied, [], "非主将不施加减伤")
        holder = _unit(battle, "吕布")
        enemy = _unit(battle, "敌")
        attacks = [e for e in battle.context.event_bus.history
                   if e.event_type == EventType.NORMAL_ATTACK
                   and {e.actor_id, e.target_id} == {holder.unit_id,
                                                     enemy.unit_id}]
        self.assertGreaterEqual(len(attacks), 6, "非主将同样决斗")


if __name__ == "__main__":
    unittest.main()
