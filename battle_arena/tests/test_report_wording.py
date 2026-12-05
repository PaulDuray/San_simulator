# -*- coding: utf-8 -*-
"""v4.85 换执行者战报句式（用户口径 2026-12-05）：

group + target_as_actor 使执行者 ≠ 战法携带者时：
- 伤害行：因为{携带者}的【{战法}】的作用，{执行者}对 {目标} 造成 {n} 点兵力伤害（剩余 {r}）
- 被抵御行：同前缀 + "…的伤害被抵御（伤害降为 0，剩余 {r}）"
- 治疗行：因为{携带者}的【{战法}】的作用，{执行者}使 {目标} 恢复 {n} 兵力
执行者 = 携带者（正常行）逐字不变；携带者查不到回退旧句式。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import build_battle  # noqa: E402
from battle_arena.config import parse_config  # noqa: E402
from battle_arena.report import format_event, render_report  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402

_SWAP_DAMAGE = {
    "type": "group", "target": "FIXED_ALL_TEAM", "target_as_actor": True,
    "actions": [{"type": "damage", "target": "FIXED_ALL_ENEMIES",
                 "damage_type": "WEAPON", "coefficient": 1.0}],
}
_SWAP_HEAL = {
    "type": "group", "target": "FIXED_ALL_TEAM", "target_as_actor": True,
    "actions": [{"type": "recovery", "target": "SINGLE_LOWEST_TROOPS_TEAM",
                 "heal_coefficient": 0.5, "attribute": "INTELLIGENCE"}],
}
_PLAIN_DAMAGE = {
    "type": "damage", "target": "FIXED_ALL_ENEMIES",
    "damage_type": "WEAPON", "coefficient": 1.0,
}
_PLAIN_HEAL = {
    "type": "recovery", "target": "SELF",
    "heal_coefficient": 0.5, "attribute": "INTELLIGENCE",
}


def _g(name, speed=100, **extra):
    base = {"name": name, "attack": 200, "defense": 200, "speed": speed,
            "intelligence": 200, "troops": 10000}
    base.update(extra)
    return base


def _battle(*, seed=7, swap=_SWAP_DAMAGE, plain=None, enemy_skill=None,
            speeds=(40, 60, 300)):
    """A 队甲（speeds[0]，携带 probe）+ 乙（speeds[1]）；B 队丙（speeds[2]）。

    ``plain``：甲的第二个触发器动作（正常执行者行对照）。
    ``enemy_skill``：丙的战法动作（如施加抵御）。
    """
    probe = {
        "id": "probe_swap", "name": "换执行者测试", "type": "COMMAND",
        "target": "SELF",
        "triggers": [
            {"event": "ACTION_START_SKILLS", "chance": 1.0, "actions": [swap]},
        ],
    }
    if plain:
        probe["triggers"].append(
            {"event": "ACTION_START_SKILLS", "chance": 1.0, "actions": [plain]}
        )
    lib = {"probe_swap": probe}
    enemy_generals = [_g("丙", speed=speeds[2], position="COMMANDER")]
    if enemy_skill:
        lib["probe_enemy"] = {
            "id": "probe_enemy", "name": "敌方测试", "type": "COMMAND",
            "target": "SELF",
            "triggers": [{"event": "ACTION_START_SKILLS", "chance": 1.0,
                          "actions": [enemy_skill]}],
        }
        enemy_generals[0]["inherent_skill"] = "probe_enemy"
    config = parse_config({
        "max_rounds": 1, "seed": seed,
        "skill_library": lib,
        "teams": [
            {"generals": [
                _g("甲", speed=speeds[0], position="COMMANDER",
                   inherent_skill="probe_swap"),
                _g("乙", speed=speeds[1], position="DEPUTY_1"),
            ]},
            {"generals": enemy_generals},
        ],
    })
    return build_battle(config, seed=seed)


def _lines(battle):
    text = render_report(battle.context, battle.scheduler.records)
    return [line.strip() for line in text.splitlines()]


class SwapActorDamageTests(unittest.TestCase):
    """① 换执行者伤害行新句式；② 正常行（执行者=携带者）不变。"""

    def test_swapped_and_normal_lines(self) -> None:
        # 乙 speed 高先动：换执行者行；甲后动：正常行。
        battle = _battle(swap=_SWAP_DAMAGE, plain=_PLAIN_DAMAGE,
                         speeds=(40, 60, 300))
        battle.run()
        swapped = [l for l in _lines(battle)
                   if "因为甲的【换执行者测试】的作用，乙对" in l]
        self.assertTrue(swapped, "应出现换执行者伤害行")
        self.assertRegex(
            swapped[0],
            r"^因为甲的【换执行者测试】的作用，乙对 丙 造成 \d+ 点兵力伤害"
            r"（剩余 \d+）$",
        )
        normal = [l for l in _lines(battle)
                  if l.startswith("甲 的【换执行者测试】对 丙 造成")]
        self.assertTrue(normal, "执行者=携带者应保持原句式")

    def test_swapped_heal_line_and_normal_heal(self) -> None:
        # 治疗新句式（伤兵池口径：乙伤更重、两轮都选中乙）——
        # 甲执行（actor=携带者）→ 旧句式；乙执行 → 新句式。
        # 敌方先全体打一波，确保目标掉兵且有伤兵池。
        battle = _battle(swap=_SWAP_HEAL, plain=_PLAIN_HEAL,
                         speeds=(40, 60, 300),
                         enemy_skill={"type": "damage",
                                      "target": "FIXED_ALL_ENEMIES",
                                      "damage_type": "WEAPON",
                                      "coefficient": 0.5})
        battle.run()
        normal = [l for l in _lines(battle)
                  if l.startswith("乙 恢复") and "来源 甲，换执行者测试" in l]
        self.assertTrue(normal, "actor=携带者的治疗行保持原句式")
        swapped = [l for l in _lines(battle)
                   if "因为甲的【换执行者测试】的作用，乙使 乙 恢复" in l]
        self.assertTrue(swapped, "应出现换执行者治疗行（乙使 乙 恢复）")
        self.assertRegex(
            swapped[0],
            r"^因为甲的【换执行者测试】的作用，乙使 乙 恢复 \d+ 兵力$",
        )
        # 执行者=携带者的普通治疗（甲给自己）也保持原句式。
        self.assertTrue(
            any(l.startswith("甲 恢复") and "来源 甲，换执行者测试" in l
                for l in _lines(battle)),
            "普通治疗行保持原句式",
        )


class BarrierZeroSwapTests(unittest.TestCase):
    """③ 换执行者被抵御行新句式。"""

    def test_barrier_zero_swapped_line(self) -> None:
        # 丙先动给自己抵御 3 次（乙普攻、甲自身段、乙换执行段各耗 1）；
        # 换执行段被抵御 → 新句式；甲自身段被抵御 → 旧句式不变。
        battle = _battle(
            swap=_SWAP_DAMAGE, plain=_PLAIN_DAMAGE, speeds=(40, 60, 300),
            enemy_skill={"type": "state", "state_id": "barrier",
                         "target": "SELF", "duration": 1, "uses": 3},
        )
        battle.run()
        blocked = [l for l in _lines(battle)
                   if "因为甲的【换执行者测试】的作用，乙对 丙 的伤害被抵御" in l]
        self.assertTrue(blocked, "换执行者被抵御行应出现")
        self.assertRegex(
            blocked[0],
            r"伤害被抵御（伤害降为 0，剩余 \d+）$",
        )
        normal_blocked = [l for l in _lines(battle)
                          if l.startswith("甲 的【换执行者测试】对 丙 的伤害被抵御")]
        self.assertTrue(normal_blocked, "执行者=携带者的被抵御行保持原句式")


class TwoTeamDisambiguationTests(unittest.TestCase):
    """⑤ 两队各带同一战法：取与执行者同队的携带者。"""

    def test_same_skill_both_teams(self) -> None:
        # B 队丙也带 probe_swap：丁（B 队执行者）的行必须写"因为丙的"，
        # 不得误挂 A 队携带者甲（owners[0] 注册序在 A 队）。
        config = parse_config({
            "max_rounds": 1, "seed": 7,
            "skill_library": {"probe_swap": {
                "id": "probe_swap", "name": "换执行者测试", "type": "COMMAND",
                "target": "SELF",
                "triggers": [{"event": "ACTION_START_SKILLS", "chance": 1.0,
                              "actions": [_SWAP_DAMAGE]}],
            }},
            "teams": [
                {"generals": [
                    _g("甲", speed=40, position="COMMANDER",
                       inherent_skill="probe_swap"),
                    _g("乙", speed=60, position="DEPUTY_1"),
                ]},
                {"generals": [
                    _g("丙", speed=300, position="COMMANDER",
                       inherent_skill="probe_swap"),
                    _g("丁", speed=310, position="DEPUTY_1"),
                ]},
            ],
        })
        battle = build_battle(config, seed=7)
        battle.run()
        lines = _lines(battle)
        b_side = [l for l in lines if "因为丙的【换执行者测试】的作用，丁对" in l]
        self.assertTrue(b_side, "B 队换执行者行应挂同队携带者丙")
        self.assertTrue(any("因为甲的【换执行者测试】的作用，乙对" in l
                            for l in lines), "A 队行挂甲")


class FallbackTests(unittest.TestCase):
    """⑥ 携带者查不到 → 回退旧句式（不抛错）。"""

    def test_unknown_skill_keeps_old_line(self) -> None:
        battle = _battle()
        battle.run()
        event = SimpleNamespace(
            event_type=EventType.DAMAGE_DEALT,
            actor_id="A1", target_id="B1", round_no=1,
            payload={"damage": 5, "target_remaining_troops": 95,
                     "source_skill_id": "no_such_skill"},
        )
        line = format_event(event, battle.context, skill_names={})
        self.assertEqual(
            line,
            "甲 的【no_such_skill】对 丙 造成 5 点兵力伤害（剩余 95）",
        )


if __name__ == "__main__":
    unittest.main()
