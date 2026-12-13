# -*- coding:utf-8 -*-
"""施放计数=发动成功才计入（2026-11-16 用户口径）。

发动判定失败、或判定成功后被神机妙算类取消（ACTIVATION_FAILED）的尝试
不计入 ``arena_cast_counts``；成功发动时递增点在首个效果组结算前，
自身触发器（密计诛逆类）仍读到当次序号。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena.config import parse_config
from battle_arena.general_progression import load_general_configs
from sgs_v2.battle_core.events import EventType


def _general(name, *, position="COMMANDER", speed=100, inherent=None):
    general = {
        "name": name,
        "position": position,
        "troops": 200000,
        "attack": 100,
        "defense": 100,
        "speed": speed,
        "intelligence": 50,
        "star": 3,
        "advancement": 0,
    }
    if inherent:
        general["inherent_skill"] = inherent
    return general


def _counts(battle, unit_id: str, skill_id: str) -> int:
    counts = battle.context.metadata.get("arena_cast_counts") or {}
    return int(counts.get(f"{unit_id}:{skill_id}", 0))


class FailedActivationNotCountedTests(unittest.TestCase):
    def test_never_activated_skill_has_no_count(self) -> None:
        """发动判定永不成功（rate 0）→ 计数不递增。"""

        probe = {
            "id": "rate_zero_probe", "type": "ACTIVE", "activation_chance": 0.0,
            "target": "SINGLE_RANDOM_ENEMY",
            "damages": [{"damage_type": "WEAPON", "coefficient": 1.0}],
        }
        config = {
            "max_rounds": 3,
            "teams": [
                {"generals": [_general("甲", speed=110, inherent=probe)]},
                {"generals": [_general("敌1")]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        battle.run()
        self.assertEqual(_counts(battle, "A1", "rate_zero_probe"), 0,
                         "判定失败的尝试不应计数")

    def test_second_successful_cast_triggers_cast2_gate(self) -> None:
        """cast_count_min 2 的触发器只在第二次成功发动时生效。"""

        probe = {
            "id": "count_probe", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SINGLE_RANDOM_ENEMY",
            "damages": [{"damage_type": "WEAPON", "coefficient": 0.1}],
            "triggers": [
                {"event": "ACTIVE_SKILL_AFTER", "chance": 1.0,
                 "cast_count_min": 2,
                 "actions": [{"type": "state", "state_id": "insight",
                              "target": "SELF", "duration": 99,
                              "removable": False}]},
            ],
        }
        config = {
            "max_rounds": 2,
            "teams": [
                {"generals": [_general("甲", speed=110, inherent=probe)]},
                {"generals": [_general("敌1")]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        applied = _collect_events(battle)
        battle.run()
        marked = [
            e for e in applied
            if e.payload.get("state_id") == "insight"
            and e.payload.get("owner_id") == "A1"
        ]
        self.assertEqual(len(marked), 1, "cast2+ 触发器应只在第二次成功发动生效")
        self.assertEqual(
            _counts(battle, "A1", "count_probe"), 2,
            "两次成功发动应计 2 次",
        )


def _collect_events(battle):
    events: list = []
    battle.context.event_bus.subscribe(EventType.STATE_APPLIED, events.append)
    return events


class ShuiYanSequenceTests(unittest.TestCase):
    """水淹七军真实条目：判定失败的尝试不计数。

    构造“失败→成功”开局（种子搜索），断言成功那次发动：
    - 只施加水攻（cast 1 口径），不触发 cast2+ 的受伤提升；
    - ``arena_cast_counts`` == 1（旧实现会把失败的首次尝试也计入 → 2）。
    """

    def test_failed_attempt_not_counted(self) -> None:
        data_dir = Path(__file__).resolve().parents[1] / "data"
        generals = json.loads(
            (data_dir / "generals.json").read_text(encoding="utf-8")
        )["general_library"]
        # v4.98 分离：config/data/team 三文件由 load_general_configs 合并
        # 成完整视图（拆分前这里是手工读单文件全量条目，语义相同）。
        configs = load_general_configs(data_dir)
        skills = json.loads(
            (data_dir / "skills.json").read_text(encoding="utf-8")
        )["skill_library"]

        def build(seed: int):
            merged = {
                gid: _merge(g, configs.get(gid))
                for gid, g in generals.items()
            }
            positions = {
                "sp_guan_yu": "COMMANDER", "zhang_jiao": "COMMANDER",
                "yu_ji": "DEPUTY_1", "zuo_ci": "DEPUTY_2",
            }
            for gid, pos in positions.items():
                merged[gid]["position"] = pos
            merged["sp_guan_yu"]["speed"] = 110.0
            merged["zhang_jiao"]["speed"] = 90.0
            config = {
                "max_rounds": 2,
                "general_library": merged,
                "skill_library": skills,
                "teams": [
                    {"generals": ["sp_guan_yu"]},
                    {"generals": ["zhang_jiao", "yu_ji"]},
                ],
            }
            return build_battle(parse_config(config), seed=seed)

        chosen = None
        for seed in range(1, 200):
            battle = build(seed)
            battle.run()
            outcomes = [
                r.status for r in battle.scheduler.records
                if r.skill_id == "shui_yan_qi_jun"
            ]
            if outcomes[:2] == ["ACTIVATION_FAILED", "ACTIVATED"]:
                chosen = (seed, outcomes)
                break
        self.assertIsNotNone(chosen, "未找到失败→成功开局的种子")
        seed, outcomes = chosen
        battle = build(seed)
        applied = _collect_events(battle)
        battle.run()
        floods = [
            e for e in applied
            if e.payload.get("state_id") == "flood"
            and e.payload.get("source_skill_id") == "shui_yan_qi_jun"
        ]
        buffs = [
            e for e in applied
            if e.payload.get("state_id") == "arena_incoming_up"
            and e.payload.get("source_skill_id") == "shui_yan_qi_jun"
        ]
        self.assertTrue(floods, "首次成功发动应施加水攻")
        self.assertFalse(
            buffs,
            "第一次成功发动只应施加水攻，不应触发 cast2+ 受伤提升",
        )
        self.assertEqual(
            _counts(battle, "A1", "shui_yan_qi_jun"), 1,
            "失败尝试不计入，成功一次计 1（旧实现会计 2）",
        )


def _merge(general, config):
    from battle_arena.general_progression import merge_general_config

    return merge_general_config(general, config)


class ShenJiMiaoSuanCancelNotCountedTests(unittest.TestCase):
    """神机妙算取消（判定成功但发动失败）不计数。"""

    def test_cancelled_cast_not_counted(self) -> None:
        caster = {
            "id": "victim_probe", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SINGLE_RANDOM_ENEMY",
            "damages": [{"damage_type": "WEAPON", "coefficient": 0.1}],
        }
        canceler = {
            "id": "cancel_probe", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "ACTIVE_SKILL_BEFORE", "chance": 1.0,
                 "conditions": {"subject_side": "ENEMY"},
                 "actions": [{"type": "cancel_active_skill"}]},
            ],
        }
        config = {
            "max_rounds": 2,
            "teams": [
                {"generals": [
                    _general("施法者", speed=90, inherent=caster),
                ]},
                {"generals": [
                    _general("军师", speed=110, inherent=canceler),
                ]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        battle.run()
        statuses = [
            r.status for r in battle.scheduler.records
            if r.skill_id == "victim_probe"
        ]
        self.assertIn("ACTIVATION_FAILED", statuses,
                      "被取消的发动应记为发动失败")
        self.assertEqual(
            _counts(battle, "A1", "victim_probe"), 0,
            "被神机妙算取消的发动不应计数",
        )


if __name__ == "__main__":
    unittest.main()
