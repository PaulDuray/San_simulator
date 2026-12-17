# -*- coding:utf-8 -*-
"""施放次数计数、damage_threshold、actor_position 与两个官方战法的回归。

- 水淹七军：cast 递进（受伤提升 → 立即结算 → 仅第 4 次 208% 兵刃）；
- 密计诛逆：单次伤害 > 300 阈值、斩杀按施加计数提升、兵刃由主将施放；
- settle_dot 动作：立即结算 DOT 冻结基座伤害（不清除状态）。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config
from battle_arena.web_data import run_web_battle
from sgs_v2.battle_core.events import EventType


def _general(name, *, troops=10000, intelligence=0, position="COMMANDER",
             speed=100, inherent=None, skills=None):
    general = {
        "name": name,
        "position": position,
        "troops": troops,
        "attack": 100,
        "defense": 100,
        "speed": speed,
        "intelligence": intelligence,
        "star": 3,
        "advancement": 0,
    }
    if inherent:
        general["inherent_skill"] = inherent
    if skills:
        general["carried_skills"] = skills
    return general


class CastCountTests(unittest.TestCase):
    def test_cast_count_increments_and_gates_triggers(self) -> None:
        """战法每成功施放一次计数 +1；cast_count_min 门控同战法触发器。"""

        strike = {
            "id": "count_probe",
            "type": "ACTIVE",
            "activation_chance": 1.0,
            "target": "SELF",
            "damages": [{"damage_type": "WEAPON", "coefficient": 0.1}],
            "triggers": [
                {
                    "event": "ACTIVE_SKILL_AFTER",
                    "chance": 1.0,
                    "cast_count_min": 2,
                    "actions": [
                        {"type": "state", "state_id": "insight",
                         "target": "SELF", "duration": 99,
                         "stack_mode": "instance", "removable": False},
                    ],
                }
            ],
        }
        config = {
            "max_rounds": 2,
            "teams": [
                {
                    "generals": [
                        _general("甲", skills=[strike], speed=300),
                        _general("乙", position="DEPUTY_1"),
                    ]
                },
                {"generals": [_general("丙")]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        applied: list[tuple[str, str]] = []
        battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED,
            lambda e: applied.append(
                (e.payload.get("owner_id"), e.payload.get("state_id"))
            )
        )
        battle.run()
        counts = battle.context.metadata.get("arena_cast_counts") or {}
        cast_n = counts.get("A1:count_probe", 0)
        # 甲 2 回合每回合施放一次 count_probe
        self.assertGreaterEqual(cast_n, 2)
        # 只有第 2 次及之后触发 → 恰好 cast_n - 1 次 insight
        insight_count = applied.count(("A1", "insight"))
        self.assertEqual(insight_count, cast_n - 1)


class DamageThresholdTests(unittest.TestCase):
    def test_damage_threshold_gates_trigger(self) -> None:
        """小伤害（≤300）不触发；大伤害（>300）触发。"""

        small = {
            "id": "small_hit",
            "type": "ACTIVE",
            "activation_chance": 1.0,
            "target": "SINGLE_LOWEST_TROOPS_ENEMY",
            "damages": [{"damage_type": "STRATEGY", "coefficient": 0.1}],
        }
        big = {
            "id": "big_hit",
            "type": "ACTIVE",
            "activation_chance": 1.0,
            "target": "SINGLE_LOWEST_TROOPS_ENEMY",
            "damages": [{"damage_type": "STRATEGY", "coefficient": 5.0}],
        }
        probe = {
            "id": "threshold_probe",
            "type": "COMMAND",
            "target": "SELF",
            "triggers": [
                {
                    "event": "DAMAGE_DEALT",
                    "chance": 1.0,
                    "conditions": {
                        "subject_side": "TEAM",
                        "damage_source_types": ["SKILL"],
                        "damage_threshold": 300,
                    },
                    "actions": [
                        {"type": "state", "state_id": "insight",
                         "target": "SELF", "duration": 99,
                         "stack_mode": "instance", "removable": False},
                    ],
                }
            ],
        }
        config = {
            "max_rounds": 1,
            "teams": [
                {
                    "generals": [
                        _general("甲", inherent=probe,
                                 skills=[small, big], speed=300),
                        _general("乙", position="DEPUTY_1"),
                    ]
                },
                {"generals": [_general("丙", troops=10000)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        applied: list[tuple[str, str]] = []
        battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED,
            lambda e: applied.append(
                (e.payload.get("owner_id"), e.payload.get("state_id"))
            )
        )
        battle.run()
        # 小伤害（约 10%）不触发；大伤害（约 500%）触发一次。
        self.assertEqual(applied.count(("A1", "insight")), 1)


class ActorPositionTests(unittest.TestCase):
    def test_actor_position_commander_executes(self) -> None:
        """触发器动作 actor_position=COMMANDER → 由主将执行。"""

        marker = {
            "id": "marker_skill",
            "type": "ACTIVE",
            "activation_chance": 1.0,
            "target": "SINGLE_LOWEST_TROOPS_ENEMY",
            "damages": [{"damage_type": "WEAPON", "coefficient": 0.1}],
        }
        probe = {
            "id": "actor_probe",
            "type": "COMMAND",
            "target": "SELF",
            "triggers": [
                {
                    "event": "ROUND_START",
                    "chance": 1.0,
                    "actor_override": "COMMANDER",
                    "actions": [
                        {"type": "damage", "damage_type": "WEAPON",
                         "coefficient": 0.5,
                         "target": "SINGLE_LOWEST_TROOPS_ENEMY"},
                    ],
                }
            ],
        }
        config = {
            "max_rounds": 1,
            "teams": [
                {
                    "generals": [
                        # 副将持有触发器（满宠场景）
                        _general("主将"),
                        _general("副将", position="DEPUTY_1",
                                 inherent=probe),
                    ]
                },
                {"generals": [_general("敌方", troops=10000)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        dealt: list[dict] = []

        def _on_dealt(event) -> None:
            payload = dict(event.payload or {})
            payload["event_actor_id"] = event.actor_id
            dealt.append(payload)

        battle.context.event_bus.subscribe(EventType.DAMAGE_DEALT, _on_dealt)
        battle.run()
        ids = {u.name: u.unit_id for u in battle.context.units.values()}
        probe_hits = [
            payload for payload in dealt
            if payload.get("source_skill_id") == "actor_probe"
        ]
        self.assertGreaterEqual(len(probe_hits), 1)
        for payload in probe_hits:
            self.assertEqual(payload["event_actor_id"], ids["主将"])


class SettleDotActionTests(unittest.TestCase):
    def test_settle_dot_deals_damage_and_keeps_state(self) -> None:
        """settle_dot 按「剩余跳数 × 单跳伤害率」立即结算；状态不清除。

        v4.52 口径（2026-11-26）：灼烧持续 3 回合、施加后第 1 回合立即结算
        = 剩余 3 跳；状态保留、之后 3 个回合的跳伤照常。详细口径见
        tests/test_settle_dot.py。
        """

        burn_skill = {
            "id": "burn_cmd",
            "type": "COMMAND",
            "target": "FIXED_ALL_ENEMIES",
            "apply_states": [
                {"state_id": "burn", "duration": 3, "removable": True,
                 "continuous_damage_coefficient": 0.8},
            ],
        }
        settle_skill = {
            "id": "settle_cmd",
            "type": "COMMAND",
            "target": "SELF",
            "triggers": [
                {
                    "event": "ROUND_START",
                    "chance": 1.0,
                    "conditions": {"min_round": 1, "max_round": 1},
                    "actions": [
                        {"type": "settle_dot", "state_id": "burn",
                         "target": "FIXED_ALL_ENEMIES"},
                    ],
                }
            ],
        }
        config = {
            "max_rounds": 2,
            "teams": [
                {
                    "generals": [
                        _general("甲", speed=300,
                                 inherent=burn_skill),
                        _general("甲副", position="DEPUTY_1",
                                 speed=200, inherent=settle_skill),
                    ]
                },
                {"generals": [_general("丙", troops=10000)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        settle_hits: list[dict] = []
        tick_hits: list[dict] = []
        notes: list[str] = []

        def _on_dealt(event) -> None:
            payload = dict(event.payload or {})
            if payload.get("source_state_id") != "burn":
                return
            bucket = (
                settle_hits
                if battle.context.current_phase == "ROUND_START"
                else tick_hits
            )
            payload["event_target_id"] = event.target_id
            bucket.append(payload)

        def _on_note(event) -> None:
            message = str((event.payload or {}).get("message", ""))
            if "立即结算" in message:
                notes.append(message)

        battle.context.event_bus.subscribe(EventType.DAMAGE_DEALT, _on_dealt)
        battle.context.event_bus.subscribe(EventType.BATTLE_NOTE, _on_note)
        battle.run()
        # 甲副（速度低于甲）在甲施加灼烧后的回合开始立即结算剩余 3 跳。
        self.assertEqual(len(settle_hits), 1)
        self.assertTrue(
            any("立即结算了" in note and "剩余 3 回合" in note
                for note in notes),
            f"立即结算战报行缺失：{notes}",
        )
        # 状态未清除：DOT 正常 tick 仍在（第 1、2 回合各一次）。
        self.assertGreaterEqual(len(tick_hits), 2)


class ShuiYanMiJiIntegrationTests(unittest.TestCase):
    def test_shui_yan_and_mi_ji_battle(self) -> None:
        result = run_web_battle(
            {
                "seed": 42,
                "max_rounds": 8,
                "max_command_cost": 30,
                "teams": [
                    {
                        "generals": [
                            # 马岱基础条目自带藤甲兵（要求全队盾兵）——
                            # 显式指定兵种，摆脱本地 general_data.json
                            # 活数据的依赖（v5.09）。
                            {"uid": "sp_guan_yu", "troops": 8000,
                             "troop_type": "SHIELD"},
                            {"uid": "ma_dai", "troops": 8000,
                             "troop_type": "SHIELD"},
                            {"uid": "liu_bei", "troops": 8000,
                             "troop_type": "SHIELD"},
                        ]
                    },
                    {
                        "generals": [
                            {"uid": "cao_cao", "troops": 8000},
                            {"uid": "si_ma_yi", "troops": 8000},
                            {"uid": "sp_zhou_yu", "troops": 8000},
                        ]
                    },
                ],
            }
        )
        self.assertTrue(result["ok"])
        report = result["result"]["report_text"]
        self.assertIn("水淹七军", report)
        self.assertIn("密计诛逆", report)


if __name__ == "__main__":
    unittest.main()
