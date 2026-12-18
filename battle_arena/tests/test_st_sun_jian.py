# -*- coding: utf-8 -*-
"""ST孙坚（st_sun_jian，v5.11）+ 勇挚刚毅。

口径（用户 2026-12-18 裁决，同持节镇西）：a/b 校准基准 =
(加点后面板 × 1.2 + 20) × 1.1（b = 92.4 恒定）；保「翻倍 + 三倍」
两点 + floor 5% 保底。受超最大兵力 10% 伤害的双增益各封顶 4 层。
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

_LIB = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
_SPECIAL = _LIB["special_states"]

_SKILL = _LIB["skill_library"]["st_yong_zhi_gang_yi"]
_LIB_MAP = {"st_yong_zhi_gang_yi": _SKILL}

# 孙坚属性锚点（v5.11 解算，b=92.4）：
_CAL = {
    "ATTACK": (-147.928, 235.4),   # (a, 面板1)——cal2 = cal1 + 92.4
    "DEFENSE": (-153.736, 239.8),
}


def _cal(panel: float) -> float:
    return (round(panel, 1) * 1.2 + 20) * 1.1


# 敌方自缴械（禁普攻）→ 只剩主动谋略，隔离 T1 兵刃反击路径。
_DISARM_PROBE = {
    "name": "缴械探针", "type": "COMMAND", "target": "SELF",
    "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
        {"type": "state", "state_id": "disarm", "target": "SELF",
         "duration": 99, "removable": False},
    ]}],
}

_STRAT_PROBE = {
    "name": "AOE谋略探针", "type": "ACTIVE", "activation_chance": 1.0,
    "target": "SELF", "triggers": [],
    "actions": [{"type": "damage", "target": "FIXED_ALL_ENEMIES",
                 "damage_type": "STRATEGY", "coefficient": 2.0}],
}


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


def _sun_jian(**extra):
    general = _g("ST孙坚", speed=90, position="COMMANDER",
                 troop_type="SPEAR",
                 inherent_skill="st_yong_zhi_gang_yi")
    general.update(extra)
    return general


def _enemies(count=3, *, attack=100, speed=60, skills=None):
    positions = ("COMMANDER", "DEPUTY_1", "DEPUTY_2")
    return [
        _g(f"敌{chr(0x7532 + i)}", speed=speed - i, attack=attack,
           position=positions[i], troop_type="SPEAR",
           carried_skills=list(skills or []))
        for i in range(count)
    ]


class ShapeTests(unittest.TestCase):

    def test_general_shape(self) -> None:
        g = json.loads(
            (ROOT / "data" / "generals.json").read_text(encoding="utf-8")
        )["general_library"]["st_sun_jian"]
        self.assertEqual(g["name"], "ST孙坚")
        self.assertEqual(g["faction"], "汉")
        self.assertEqual(g["command_cost"], 7)
        self.assertEqual(g["star"], 5)
        self.assertEqual(
            g["aptitudes"],
            {"CAVALRY": "A", "SHIELD": "S", "BOW": "B",
             "SPEAR": "S", "SIEGE": "A"},
        )
        expected = {"attack": (84.0, 2.07), "intelligence": (62.0, 0.85),
                    "defense": (83.0, 2.18), "speed": (56.0, 1.18),
                    "politics": (72.0, 1.10), "charisma": (90.0, 1.42)}
        for key, (base, growth) in expected.items():
            self.assertEqual(g["base_attributes"][key], base)
            self.assertEqual(g["growth"][key], growth)
        self.assertEqual(g["inherent_skill"], "st_yong_zhi_gang_yi")

    def test_skill_shape(self) -> None:
        t1, t2, t3 = _SKILL["triggers"]
        self.assertEqual(_SKILL["type"], "PASSIVE")
        # T1：受兵刃 60% 单体反击（系数 100%）
        self.assertEqual(t1["event"], "DAMAGE_RECEIVED")
        self.assertEqual(t1["chance"], 0.6)
        self.assertEqual(t1["conditions"],
                         {"subject_side": "SELF", "damage_types": ["WEAPON"]})
        self.assertEqual(t1["actions"][0]["target"], "SINGLE_RANDOM_ENEMY")
        self.assertEqual(t1["actions"][0]["coefficient"], 1.0)
        # T2：受谋略 40% 群体（2 人）兵刃反击（系数 80%）
        self.assertEqual(t2["chance"], 0.4)
        self.assertEqual(t2["conditions"]["damage_types"], ["STRATEGY"])
        group = t2["actions"][0]
        self.assertEqual(group["type"], "group")
        self.assertEqual(group["target"], "CHOOSE_N_RANDOM_ENEMY")
        self.assertEqual(group["target_count"], [2, 2])
        self.assertEqual(group["actions"][0]["coefficient"], 0.8)
        # T3：受超最大兵力 10% 伤害 → 双增益各封顶 4 层
        self.assertEqual(t3["chance"], 1.0)
        self.assertEqual(t3["conditions"], {
            "subject_side": "SELF", "damage_max_troops_ratio_above": 0.1})
        outgoing, recovery = t3["actions"]
        self.assertEqual(outgoing["state_id"], "arena_outgoing_up")
        self.assertEqual(outgoing["rate"], 0.05)
        self.assertEqual(outgoing["rate_floor"], 0.05)
        self.assertEqual(outgoing["stack_mode"], "accumulate")
        self.assertEqual(outgoing["max_stacks"], 4)
        self.assertEqual(recovery["state_id"], "runtime_received_recovery_bonus")
        self.assertEqual(recovery["rate"], 0.05)
        self.assertEqual(recovery["rate_floor"], 0.05)
        self.assertEqual(recovery["stack_mode"], "instance")
        self.assertEqual(recovery["max_stacks"], 4)


class ScalingTests(unittest.TestCase):
    """校准点：全对应属性加点 → factor 2（5%→10%）；满配 → 3（15%）；
    低属性 factor 0 → floor 5% 保底。"""

    def test_anchor_points(self) -> None:
        actions = _SKILL["triggers"][2]["actions"]
        for action, attribute in ((actions[0], "ATTACK"),
                                  (actions[1], "DEFENSE")):
            raw = action["rate_scaling"]
            scaling = AttributeScaling(
                attribute=raw["attribute"], a=raw["a"], b=raw["b"], c=raw["c"]
            )
            a, panel1 = _CAL[attribute]
            self.assertAlmostEqual(raw["a"], a, places=3)
            self.assertAlmostEqual(raw["b"], 92.4, places=3)
            self.assertAlmostEqual(scaling.factor(_cal(panel1)), 2.0, places=6)
            self.assertAlmostEqual(scaling.factor(_cal(panel1) + 92.4), 3.0,
                                   places=6)
            self.assertEqual(scaling.factor(50.0), 0.0)


class TriggerTests(unittest.TestCase):

    def test_weapon_counterattack_single(self) -> None:
        # 敌方纯普攻（无主动）→ 只受兵刃伤害 → 60% 单体反击：
        # 多种子内出现孙坚为攻击者的勇挚刚毅兵刃伤害。
        from sgs_v2.battle_core.events import EventType as ET
        counters = 0
        for seed in range(12):
            battle = _battle(
                [
                    {"generals": [_sun_jian()]},
                    {"generals": _enemies(3, attack=100)},
                ],
                skill_lib=_LIB_MAP, rounds=2, seed=seed,
            )
            battle.run()
            for event in _history(battle, "DAMAGE_DEALT"):
                payload = event.payload or {}
                if (event.actor_id == "A1"
                        and payload.get("source_skill_id") == "st_yong_zhi_gang_yi"
                        and payload.get("damage_type") == "WEAPON"):
                    counters += 1
        self.assertGreater(counters, 0, "12 个种子内应出现兵刃反击")

    def test_strategy_counterattack_two_targets(self) -> None:
        # 敌方自缴械 + AOE 谋略 → 只受谋略伤害 → 40% 群体反击：
        # 反击序列里出现相邻两个不同目标（一次触发打 2 人）。
        for seed in range(20):
            battle = _battle(
                [
                    {"generals": [_sun_jian(intelligence=50)]},
                    {"generals": _enemies(
                        3, attack=1, speed=60,
                        skills=["disarm_probe", "strat_probe"])},
                ],
                skill_lib={**_LIB_MAP,
                           "disarm_probe": _DISARM_PROBE,
                           "strat_probe": _STRAT_PROBE},
                rounds=2, seed=seed,
            )
            battle.run()
            targets = [
                event.target_id
                for event in _history(battle, "DAMAGE_DEALT")
                if event.actor_id == "A1"
                and (event.payload or {}).get("source_skill_id")
                == "st_yong_zhi_gang_yi"
            ]
            if any(a != b for a, b in zip(targets, targets[1:])):
                return  # 命中：一次群体反击打了两个不同目标
        self.fail("20 个种子内未出现打 2 人的群体反击")

    def test_big_hit_double_buffs_cap_four(self) -> None:
        # 敌方高攻普攻（伤害 >1000 = 10% 兵力）→ 双增益同步叠、
        # 各封顶 4 层：outgoing 走 APPLIED+REFRESHED 共 4 次，
        # recovery 走 instance APPLIED 4 次。
        from sgs_v2.battle_core.events import EventType as ET
        battle = _battle(
            [
                {"generals": [_sun_jian(defense=1, attack=332.728)]},
                {"generals": _enemies(3, attack=600)},
            ],
            skill_lib=_LIB_MAP, rounds=3, seed=7,
        )
        outgoing_events = []
        recovery_applied = 0

        def snap(event) -> None:
            nonlocal recovery_applied
            if event.target_id != "A1":
                return
            state_id = (event.payload or {}).get("state_id")
            if state_id == "arena_outgoing_up":
                outgoing_events.append(event.event_type.name)
            elif (state_id == "runtime_received_recovery_bonus"
                    and event.event_type.name == "STATE_APPLIED"):
                recovery_applied += 1

        for et in (ET.STATE_APPLIED, ET.STATE_REFRESHED):
            battle.context.event_bus.subscribe(et, snap)
        battle.run()
        self.assertEqual(len(outgoing_events), 4,
                         f"兵刃增伤应恰好叠 4 层：{outgoing_events}")
        self.assertEqual(recovery_applied, 4, "受疗增益应恰好叠 4 层")
        self.assertIn("STATE_APPLIED", outgoing_events)
        self.assertIn("STATE_REFRESHED", outgoing_events)

    def test_small_hit_no_buffs(self) -> None:
        # 小额伤害（远低于 10% 兵力阈值 1000）不触发双增益。
        from sgs_v2.battle_core.events import EventType as ET
        battle = _battle(
            [
                {"generals": [_sun_jian(defense=500)]},
                {"generals": _enemies(3, attack=1)},
            ],
            skill_lib=_LIB_MAP, rounds=2, seed=7,
        )
        battle.run()
        applied = {
            (event.payload or {}).get("state_id")
            for event in _history(battle, "STATE_APPLIED", "STATE_REFRESHED")
            if event.target_id == "A1"
        }
        self.assertNotIn("arena_outgoing_up", applied, "小伤害不应叠兵刃增伤")
        self.assertNotIn("runtime_received_recovery_bonus", applied,
                         "小伤害不应叠受疗增益")


if __name__ == "__main__":
    unittest.main()
