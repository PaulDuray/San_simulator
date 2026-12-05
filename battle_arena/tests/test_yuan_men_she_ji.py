# -*- coding:utf-8 -*-
"""辕门射戟（自定义·无双骑；主动 40%·准备 1 回合）——受武力影响的增减伤（v4.77 回归）。

描述："准备1回合：使自身造成的伤害增加40%（受武力影响，封顶90%）并获得必中，持续2回合；
准备完成后对战斗属性之和最高的敌军单体造成333%兵刃伤害，并使敌军全体造成伤害降低30%
（受武力影响，封顶50%），持续2回合。"

口径（数据既有，a/b/c 用户给定）：
- 增伤：0.4 × (武力 − 246.5) / 70，封顶 0.9 —— 武力 300 → 30.57%，≥ 404.5 → 90%，≤ 246.5 → 0；
- 减伤：0.3 × (武力 − 216.5) / 100，封顶 0.5 —— 武力 300 → 25.05%，≥ 383.2 → 50%，≤ 216.5 → 0。

v4.77 修复：两条状态写在 prepare_effects / effects（引擎原生路径），此前原生路径不执行
rate_scaling / rate_cap，增减伤从入库起一直是定值 40% / 30%。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena.config import parse_config
from sgs_v2.battle_core.events import EventType

ROOT = Path(__file__).resolve().parents[1]
SKILL_ID = "yuan_men_she_ji"
# 每回合都能发动的探针战法：用它看"自身造成的伤害"有没有被增伤放大
PROBE = {"id": "a_probe", "type": "ACTIVE", "activation_chance": 1.0,
         "target": "SINGLE_DETERMINISTIC_ENEMY",
         "damage": {"type": "WEAPON", "coefficient": 0.3}}


def _entry():
    raw = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
    skill = json.loads(json.dumps(raw["skill_library"][SKILL_ID]))
    skill["id"] = SKILL_ID
    skill["activation_chance"] = 1.0          # 准备流程每回合必然走到
    return skill


def _general(name, position="COMMANDER", **extra):
    general = {
        "name": name, "position": position, "troops": 10000, "attack": 100,
        "defense": 100, "speed": 100, "intelligence": 100,
    }
    general.update(extra)
    return general


def _battle(attack, *, with_skill, max_rounds=3):
    holder = _general("持有者", attack=attack, speed=300,
                      carried_skills=["a_probe", SKILL_ID] if with_skill else ["a_probe"])
    config = parse_config({
        "max_rounds": max_rounds, "seed": 5,
        "skill_library": {SKILL_ID: _entry(), "a_probe": PROBE},
        "teams": [
            {"generals": [holder]},
            # 三名敌军：第 2 回合的 333% 只打死不完，减伤照常落到敌军全体
            {"generals": [
                _general("敌", attack=1, defense=300, speed=10),
                _general("敌2", "DEPUTY_1", attack=1, defense=300, speed=10),
                _general("敌3", "DEPUTY_2", attack=1, defense=300, speed=10),
            ]},
        ],
    })
    battle = build_battle(config, seed=5)
    rates: dict[str, list[float]] = {}
    damage: dict[int, list[int]] = {}
    battle.context.event_bus.subscribe(
        EventType.STATE_APPLIED,
        lambda e: _record_rate(e, rates)
        if (e.payload or {}).get("source_skill_id") == SKILL_ID else None,
    )
    battle.context.event_bus.subscribe(
        EventType.DAMAGE_DEALT,
        lambda e: damage.setdefault(e.round_no, []).append((e.payload or {}).get("damage"))
        if (e.payload or {}).get("source_skill_id") == "a_probe" else None,
    )
    battle.run()
    return rates, damage


def _record_rate(event, rates):
    payload = event.payload or {}
    state_id = payload.get("state_id")
    if state_id not in ("arena_outgoing_up", "arena_outgoing_down"):
        return
    params = payload.get("runtime_params") or {}
    rate = params.get("rate") if isinstance(params, dict) else params.rate
    rates.setdefault(state_id, []).append(rate)


class YuanMenSheJiTests(unittest.TestCase):
    def test_rates_scale_with_attack(self) -> None:
        for attack, expected_up, expected_down in (
            (100, 0.0, 0.0),                               # 低于阈值 → 0
            (300, 0.4 * 53.5 / 70, 0.3 * 83.5 / 100),      # 线性段
            (500, 0.9, 0.5),                               # 封顶
        ):
            with self.subTest(attack=attack):
                rates, _damage = _battle(attack, with_skill=True)
                ups = rates.get("arena_outgoing_up", [])
                downs = rates.get("arena_outgoing_down", [])
                self.assertTrue(ups, "准备段的自增伤应施加")
                self.assertTrue(downs, "准备完成后的敌军全体减伤应施加")
                for value in ups:
                    self.assertAlmostEqual(value, expected_up, places=9)
                for value in downs:
                    self.assertAlmostEqual(value, expected_down, places=9)

    def test_buff_only_changes_damage_when_rate_positive(self) -> None:
        # 第 2 回合（准备完成）探针战法的兵刃伤害：武力 450（封顶 90%）时提高；
        # 武力 100（倍率为负 → 幅度 0）时与不带辕门射戟的对照一致。
        # 第 1 回合两边的探针伤害必须相等（准备回合增益尚未生效，随机序列对齐）。
        for attack, boosted in ((450, True), (100, False)):
            with self.subTest(attack=attack):
                _rates, with_skill = _battle(attack, with_skill=True)
                _rates, baseline = _battle(attack, with_skill=False)
                self.assertEqual(with_skill[1], baseline[1], "第 1 回合增益尚未生效")
                self.assertTrue(with_skill.get(2) and baseline.get(2), "第 2 回合双方都在场")
                if boosted:
                    self.assertGreater(with_skill[2][0], baseline[2][0], "增伤应放大自身伤害")
                else:
                    self.assertEqual(with_skill[2][0], baseline[2][0], "幅度为 0 时不应有增伤")


if __name__ == "__main__":
    unittest.main()
