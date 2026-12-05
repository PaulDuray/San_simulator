# -*- coding:utf-8 -*-
"""v4.82 通用 uses（状态生效次数）：账本、消费点与解析校验。

口径来源：计划 new-skills-gangyong-jiqi-v4.82.md §4.1（用户 2026-12-05 确认
"将 uses 扩展到所有状态"）——效果每"确实作用于一次结算/判定"扣 1，扣尽移除。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import build_battle  # noqa: E402
from battle_arena import config as arena_config  # noqa: E402
from battle_arena.config import ConfigError, parse_config, parse_state_spec  # noqa: E402

_SPECIAL = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))["special_states"]


def _g(name, speed=100, **extra):
    base = {"name": name, "attack": 300, "defense": 300, "speed": speed,
            "intelligence": 100}
    base.update(extra)
    return base


def _battle(skill_library, teams, *, rounds=2, seed=5):
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": skill_library,
        "special_states": _SPECIAL,
        "teams": teams,
    })
    return build_battle(config, seed=seed)


def _nuker(damage=None):
    return {
        "id": "nuker", "type": "ACTIVE", "activation_chance": 1.0,
        "damage": damage or [
            {"type": "WEAPON", "coefficient": 1.0},
            {"type": "WEAPON", "coefficient": 1.0},
        ],
    }


def _holder_probe(state_entry):
    """战前给 A1 施加指定状态条目的被动。"""
    action = {"type": "state", **state_entry}
    return {
        "id": "probe", "type": "PASSIVE", "target": "SELF",
        "triggers": [{
            "event": "PRE_BATTLE_SKILL", "chance": 1.0,
            "actions": [{"type": "group", "target": "SELF",
                         "actions": [action]}],
        }],
    }


_TEAMS = [
    {"generals": [_g("甲", speed=300), ]},
    {"generals": [_g("敌", speed=50)]},
]


def _skill_damage(battle, holder="A1", skill_id="nuker"):
    return [
        e.payload.get("damage")
        for e in battle.context.event_bus.history
        if e.event_type.name == "DAMAGE_DEALT"
        and e.actor_id == holder
        and e.payload.get("source_skill_id") == skill_id
    ]


class ParseValidationTests(unittest.TestCase):
    """解析层：实装族放行、未实装族报错（不留死键）。"""

    def test_consumed_families_parse(self) -> None:
        for entry in (
            {"state_id": "arena_outgoing_up", "rate": 0.2, "uses": 1, "duration": 2},
            {"state_id": "arena_incoming_down", "rate": 0.2, "uses": 3, "duration": 2},
            {"state_id": "critical", "effect_chance": 0.2, "uses": 2, "duration": 2},
            {"state_id": "strategy_critical", "effect_chance": 0.1, "uses": 1, "duration": 2},
            {"state_id": "barrier", "uses": 2, "duration": 2},
            {"state_id": "vigilance", "rate": 0.4, "uses": 2, "duration": 2},
        ):
            with self.subTest(state_id=entry["state_id"]):
                parse_state_spec(entry, "$.s")

    def test_unconsumed_family_rejected(self) -> None:
        with self.assertRaisesRegex(ConfigError, "uses 消费点未实装"):
            parse_state_spec({"state_id": "silence", "uses": 1, "duration": 2}, "$.s")

    def test_table_matches_state_uses(self) -> None:
        # config 的放行集 = 框架消费集 ∪ 引擎次数通道（两边独立维护，
        # 不一致时此用例拦截）。
        from battle_arena.state_uses import USES_ALLOWED_STATE_IDS

        self.assertEqual(
            arena_config._USES_ALLOWED_STATE_IDS, USES_ALLOWED_STATE_IDS
        )


class OutgoingUsesTests(unittest.TestCase):
    """造成侧：增伤只作用于 uses 次伤害，之后移除。"""

    def test_uses_1_boosts_first_hit_only(self) -> None:
        probe = _holder_probe({"state_id": "arena_outgoing_up",
                               "rate": 0.65, "uses": 1, "duration": 3})
        battle = _battle(
            {"probe": probe, "nuker": _nuker()},
            [
                {"generals": [_g("甲", speed=300, inherent_skill="nuker",
                                  carried_skills=["probe"])]},
                {"generals": [_g("敌", speed=50)]},
            ],
            rounds=1,
        )
        battle.run()
        dmg = _skill_damage(battle)
        self.assertEqual(len(dmg), 2, "两段战法伤害")
        self.assertGreater(dmg[0], dmg[1] * 1.4, "第一段吃到 65% 增伤")
        # 实例已因耗尽移除（战斗结束清场前由事件流确认——查 STATE_REMOVED
        # 由 uses 消费发出的移除轨迹）。
        removed = [
            e for e in battle.context.event_bus.history
            if e.event_type.name == "STATE_REMOVED"
            and e.payload.get("state_id") == "arena_outgoing_up"
        ]
        self.assertTrue(removed, "uses 耗尽后移除实例")

    def test_no_uses_boosts_every_hit(self) -> None:
        probe = _holder_probe({"state_id": "arena_outgoing_up",
                               "rate": 0.65, "duration": 3})
        battle = _battle(
            {"probe": probe, "nuker": _nuker()},
            [
                {"generals": [_g("甲", speed=300, inherent_skill="nuker",
                                  carried_skills=["probe"])]},
                {"generals": [_g("敌", speed=50)]},
            ],
            rounds=1,
        )
        battle.run()
        dmg = _skill_damage(battle)
        self.assertLess(abs(dmg[0] / dmg[1] - 1.0), 0.15, "无 uses：两段都增伤")


class IncomingUsesTests(unittest.TestCase):
    """受到侧：按 damage_type 匹配扣减，不匹配的类型不扣。"""

    def _run(self, attacker_damage):
        probe = _holder_probe({"state_id": "arena_incoming_down", "rate": 0.3,
                               "damage_type": "STRATEGY", "uses": 1, "duration": 9})
        return _battle(
            {"probe": probe, "striker": {
                "id": "striker", "type": "ACTIVE", "activation_chance": 1.0,
                "damage": attacker_damage,
            }},
            [
                {"generals": [_g("乙", speed=300, intelligence=200,
                                  inherent_skill="striker")]},
                {"generals": [_g("甲", speed=50, carried_skills=["probe"])]},
            ],
            rounds=3,
        )

    def test_matching_type_consumes_and_removes(self) -> None:
        battle = self._run([
            {"type": "STRATEGY", "coefficient": 1.0},
            {"type": "STRATEGY", "coefficient": 1.0},
        ])
        battle.run()
        taken = [
            e.payload.get("damage")
            for e in battle.context.event_bus.history
            if e.event_type.name == "DAMAGE_DEALT"
            and e.target_id == "B1"
            and e.payload.get("damage_type") == "STRATEGY"
        ]
        self.assertGreaterEqual(len(taken), 2)
        self.assertLess(taken[0], taken[1] * 0.85,
                        "第一笔吃到 30% 减伤、第二笔回落")

    def test_non_matching_type_does_not_consume(self) -> None:
        from sgs_v2.battle_core.events import EventType

        battle = self._run([
            {"type": "WEAPON", "coefficient": 1.0},
            {"type": "WEAPON", "coefficient": 1.0},
        ])
        seen = set()

        def snapshot(e):
            insts = battle.context.states.find(
                owner_id="B1", state_id="arena_incoming_down")
            seen.add(len(insts))

        battle.context.event_bus.subscribe(EventType.DAMAGE_DEALT, snapshot)
        battle.run()
        self.assertTrue(seen, "至少发生过一笔兵刃伤害")
        self.assertEqual(seen, {1}, "每笔兵刃伤害后实例仍在（类型不匹配不扣）")


class UsesCountTests(unittest.TestCase):
    """重施 = 按最新施加值重置（不叠加剩余次数）。"""

    def test_uses_2_boosts_both_hits(self) -> None:
        probe = _holder_probe({"state_id": "arena_outgoing_up",
                               "rate": 0.65, "uses": 2, "duration": 9})
        battle = _battle(
            {"probe": probe, "nuker": _nuker()},
            [
                {"generals": [_g("甲", speed=300, inherent_skill="nuker",
                                  carried_skills=["probe"])]},
                {"generals": [_g("敌", speed=50)]},
            ],
            rounds=1,
        )
        battle.run()
        dmg = _skill_damage(battle)
        base_battle = _battle(
            {"nuker": _nuker()},
            [
                {"generals": [_g("甲", speed=300, inherent_skill="nuker")]},
                {"generals": [_g("敌", speed=50)]},
            ],
            rounds=1,
        )
        base_battle.run()
        base = _skill_damage(base_battle)
        self.assertGreater(dmg[0], base[0] * 1.4, "第一段增伤")
        self.assertGreater(dmg[1], base[1] * 1.4, "uses:2 时第二段仍增伤")


if __name__ == "__main__":
    unittest.main()
