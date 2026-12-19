# -*- coding: utf-8 -*-
"""高橹连营（gao_lu_lian_ying，v4.96，2026-12-12，SP袁绍自带）。

描述："战斗开始时，架起箭楼，填装10次（次数为0时将失效），每回合发射
2次，有50%概率（受武力影响）额外发射1次，对敌军单体造成兵刃伤害（每次
目标独立选择，伤害率82%）并有50%概率使其受到伤害提高6%，可叠加2次，
首回合额外造成缴械效果，每回合有75%概率无法普通攻击，持续2回合；
自身为主将时，每回合会填装1次。"
（受武力影响 a=b=498 c=1 → 满武力 84%，2026-12-12 用户给定）

口径：
- 箭楼 = arrow_tower 计数状态（stack_mode instance；战前 10 实例、
  发射 remove 1 层、主将每回合填装 1 实例、层数 0 时不发射）；
- 发射 = group SINGLE_RANDOM_ENEMY：damage WEAPON 0.82 +
  arena_incoming_up 0.06（instance 叠加 max 2；每次命中 50% 概率施加，
  v5.15 补——与伤害并列、不绑定）；
- 首回合附带缴械 = disarm block_probability 0.75 duration 2
  （v4.96 新键：每次尝试普攻掷 75%）。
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

SKILL_ID = "gao_lu_lian_ying"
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


def _battle(*, commander=True, rounds=2, seed=5, force_extra=None):
    holder = _g("SP袁绍" if commander else "SP袁绍副将",
                position="COMMANDER" if commander else "DEPUTY_1",
                speed=300, inherent_skill=SKILL_ID)
    team = [holder] if commander else [_g("主将", speed=200), holder]
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": {SKILL_ID: _entry()},
        "teams": [
            {"generals": team},
            {"generals": [_g("敌", speed=10, attack=1)]},
        ],
    })
    battle = build_battle(config, seed=seed)
    if force_extra is not None:
        # 额外发射概率判定强制成功/失败（0.5×(武力+498)/498）
        original = battle.context.random.chance

        def forced(probability):
            value = float(probability)
            attack = scaling.unit_attribute_value(
                battle.context, _unit(battle, holder["name"]), "ATTACK")
            expected = 0.5 * (attack + 498) / 498
            if abs(value - expected) < 1e-6:
                return force_extra
            return original(probability)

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

    def test_tower_stacks_and_shots_with_extra(self) -> None:
        # 主将：战前 10 层；每回合填装 +1、发射 2+1（额外判定强制成功）。
        battle = _battle(rounds=2, force_extra=True)
        battle.run()
        applied = _history(battle, EventType.STATE_APPLIED,
                           state_id="arrow_tower")
        removed = _history(battle, EventType.STATE_REMOVED,
                           state_id="arrow_tower")
        by_round_apply = {}
        for e in applied:
            by_round_apply[e.round_no] = by_round_apply.get(e.round_no, 0) + 1
        self.assertEqual(by_round_apply.get(0), 10, "战前填装 10 次")
        self.assertEqual(by_round_apply.get(1), 1, "R1 主将填装 1")
        self.assertEqual(by_round_apply.get(2), 1, "R2 主将填装 1")
        rm_by_round = {}
        for e in removed:
            rm_by_round[e.round_no] = rm_by_round.get(e.round_no, 0) + 1
        self.assertEqual(rm_by_round.get(1), 3, "R1 发射 2+1 次消耗 3 层")
        self.assertEqual(rm_by_round.get(2), 3, "R2 发射 2+1 次消耗 3 层")
        # 发射伤害：每回合 3 段 WEAPON 0.82
        shots = _history(battle, EventType.DAMAGE_DEALT,
                         source_skill_id=SKILL_ID)
        for round_no in (1, 2):
            round_shots = [e for e in shots if e.round_no == round_no]
            self.assertEqual(len(round_shots), 3, f"R{round_no} 发射 3 次")
            for e in round_shots:
                self.assertEqual((e.payload or {}).get("damage_type"),
                                 "WEAPON")
                self.assertAlmostEqual(
                    (e.payload or {}).get("coefficient"), 0.82)

    def test_no_extra_when_roll_fails(self) -> None:
        battle = _battle(rounds=1, force_extra=False)
        battle.run()
        shots = _history(battle, EventType.DAMAGE_DEALT,
                         source_skill_id=SKILL_ID)
        self.assertEqual(len(shots), 2, "额外判定失败：只发射 2 次")

    def test_first_round_disarm_and_no_disarm_later(self) -> None:
        battle = _battle(rounds=2, force_extra=True)
        battle.run()
        disarms = _history(battle, EventType.STATE_APPLIED, state_id="disarm",
                           source_skill_id=SKILL_ID)
        self.assertTrue(disarms, "首回合发射附带缴械")
        self.assertTrue(all(e.round_no == 1 for e in disarms),
                        "只有首回合附带")
        # 缴械参数：block_probability 0.75（每次尝试普攻掷）
        params = None
        battle2 = _battle(rounds=1, force_extra=True)

        def on_applied(event):
            nonlocal params
            p = event.payload or {}
            if (p.get("state_id") == "disarm"
                    and p.get("source_skill_id") == SKILL_ID):
                inst = battle2.context.states.find(
                    owner_id=event.target_id, state_id="disarm")[0]
                params = inst.runtime_params

        battle2.context.event_bus.subscribe(EventType.STATE_APPLIED,
                                             on_applied)
        battle2.run()
        self.assertAlmostEqual(params.block_probability, 0.75, places=6)

    def test_deputy_no_reload(self) -> None:
        # 副将位：无每回合填装——R4 起箭楼耗尽（10 - 2×2 - 额外 ≈ 数轮后 0）。
        battle = _battle(commander=False, rounds=4, force_extra=True)
        battle.run()
        shots = _history(battle, EventType.DAMAGE_DEALT,
                         source_skill_id=SKILL_ID)
        by_round = {}
        for e in shots:
            by_round[e.round_no] = by_round.get(e.round_no, 0) + 1
        # 10 层、每回合耗 3（无填装）：R1 3 + R2 3 + R3 3 + R4 1（只剩 1 层）
        self.assertEqual(by_round, {1: 3, 2: 3, 3: 3, 4: 1},
                         "无填装：10 层逐回合耗尽后停发")


class IncomingUpChanceTests(unittest.TestCase):
    """v5.15：「并有50%概率使其受到伤害提高6%」——每次命中 50% 判定施加。"""

    def _incoming_up_states(self):
        found = []

        def walk(node):
            if isinstance(node, dict):
                if (node.get("type") == "state"
                        and node.get("state_id") == "arena_incoming_up"):
                    found.append(node)
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for item in node:
                    walk(item)

        walk(_entry()["triggers"])
        return found

    def test_every_launch_rolls_fifty_percent(self) -> None:
        states = self._incoming_up_states()
        # v5.16：两条触发器合并为一条，发射块写成动作模板——由 6 份减到 3 份。
        self.assertEqual(len(states), 3, "一个触发器 3 个发射块")
        self.assertEqual({s.get("chance") for s in states}, {0.5})

    def test_forced_roll_decides_whether_it_applies(self) -> None:
        for forced in (True, False):
            with self.subTest(forced=forced):
                battle = _battle(rounds=1, force_extra=True)
                recorded = battle.context.random.chance  # 已包额外发射判定

                def forced_roll(probability, _recorded=recorded, _value=forced):
                    # 只接管 50% 那一次判定（额外发射是 0.5×(武力+498)/498）
                    if abs(float(probability) - 0.5) < 1e-9:
                        return _value
                    return _recorded(probability)

                battle.context.random.chance = forced_roll
                battle.run()
                applied = _history(battle, EventType.STATE_APPLIED,
                                   state_id="arena_incoming_up",
                                   source_skill_id=SKILL_ID)
                if forced:
                    self.assertTrue(applied, "判定成功：施加受到伤害提高")
                else:
                    self.assertEqual(applied, [], "判定失败：不施加")

    def test_each_shot_rolls_once_and_not_every_shot_applies(self) -> None:
        rolls = shots_total = applied_total = 0
        for seed in range(1, 11):
            battle = _battle(rounds=3, force_extra=True, seed=seed)
            recorded = battle.context.random.chance  # 已包额外发射判定

            def counting(probability, _recorded=recorded):
                nonlocal rolls
                if abs(float(probability) - 0.5) < 1e-9:
                    rolls += 1  # 额外发射是 0.5×(武力+498)/498，不会混进来
                return _recorded(probability)

            battle.context.random.chance = counting
            battle.run()
            shots_total += len(_history(battle, EventType.DAMAGE_DEALT,
                                        source_skill_id=SKILL_ID))
            applied_total += len(_history(battle, EventType.STATE_APPLIED,
                                          state_id="arena_incoming_up",
                                          source_skill_id=SKILL_ID))
        self.assertGreater(shots_total, 0)
        self.assertEqual(rolls, shots_total, "每次发射各掷一次 50%")
        self.assertGreater(applied_total, 0, "50% 判定会命中")
        self.assertLess(applied_total, shots_total,
                        "50% 判定不会每次都施加（改写前每次发射都施加）")


if __name__ == "__main__":
    unittest.main()
