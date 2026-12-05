# -*- coding:utf-8 -*-
"""统一执行路径（v4.81）：简写 → 动作的翻译规则与三入口改道。

口径来源：.zcode/plans/unified-execution-path-v4.81.md §4（L1-L5 与 4.2/4.3）。
同种子行为回归见 test_unified_parity（快照金样）；本文件只验翻译与调度的
结构性规则。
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
from battle_arena.config import parse_config  # noqa: E402
from battle_arena.custom_skills import build_prepare_plan, build_skill_plan  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402

_LIB = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
_SPECIAL = _LIB.get("special_states") or {}


def _spec(entry: dict):
    entry = {**entry, "id": entry.get("id", "probe")}
    raw = {
        "max_rounds": 3, "seed": 1,
        "skill_library": {entry["id"]: entry},
        "special_states": _SPECIAL,
        "teams": [
            {"generals": [_general("甲", speed=300, inherent_skill=entry["id"])]},
            {"generals": [_general("敌", speed=10, attack=1)]},
        ],
    }
    return parse_config(raw).teams[0].generals[0].skills[0]


def _general(name, position="COMMANDER", **extra):
    base = {"name": name, "position": position, "troops": 10000,
            "attack": 150, "defense": 400, "speed": 100, "intelligence": 250}
    base.update(extra)
    return base


class LoweringRuleTests(unittest.TestCase):
    """L1-L3：顺序、同目标并组、TRIGGER_TARGET 复用与载体条件。"""

    def test_same_target_entries_merge_into_one_group(self) -> None:
        spec = _spec({
            "id": "probe", "type": "ASSAULT", "activation_chance": 1.0,
            "damage": [{"type": "WEAPON", "coefficient": 1.8}],
            "apply_states": [{"state_id": "silence", "expires_round": 1}],
        })
        plan = build_skill_plan(spec)
        self.assertEqual(len(plan.lowered_actions), 1)
        group = plan.lowered_actions[0]
        self.assertEqual(group.target_mode, "TRIGGER_TARGET")
        self.assertEqual(len(group.actions), 2)  # 伤害 + 状态同一组
        self.assertEqual(plan.user_actions, ())
        self.assertTrue(plan.needs_carrier)  # 突击继承普攻目标 → 载体
        self.assertTrue(plan.lowered)

    def test_different_targets_split_into_groups_in_order(self) -> None:
        spec = _spec({
            "id": "probe", "type": "ACTIVE", "activation_chance": 1.0,
            "damage": [
                {"type": "STRATEGY", "coefficient": 1.28, "target": "SINGLE_LOWEST_TROOPS_ENEMY"},
                {"type": "STRATEGY", "coefficient": 1.28, "target": "SINGLE_HIGHEST_ATTACK_ENEMY"},
            ],
        })
        plan = build_skill_plan(spec)
        self.assertEqual(
            [g.target_mode for g in plan.lowered_actions],
            ["SINGLE_LOWEST_TROOPS_ENEMY", "SINGLE_HIGHEST_ATTACK_ENEMY"],
        )
        # 顶层 SINGLE_RANDOM_ENEMY 没被任何条目引用 → 不选目标（上兵伐谋口径）
        self.assertFalse(plan.needs_carrier)

    def test_referenced_random_top_uses_trigger_target(self) -> None:
        spec = _spec({
            "id": "probe", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SINGLE_RANDOM_ENEMY",
            "damage": {"type": "WEAPON", "coefficient": 1.0},
        })
        plan = build_skill_plan(spec)
        self.assertEqual(plan.lowered_actions[0].target_mode, "TRIGGER_TARGET")
        self.assertTrue(plan.needs_carrier)
        self.assertEqual(plan.carrier_target.engine_mode.name, "SINGLE_RANDOM_ENEMY")

    def test_deterministic_top_reuses_name_without_carrier(self) -> None:
        spec = _spec({
            "id": "probe", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "FIXED_ALL_ENEMIES",
            "damage": {"type": "WEAPON", "coefficient": 1.0},
        })
        plan = build_skill_plan(spec)
        self.assertEqual(plan.lowered_actions[0].target_mode, "FIXED_ALL_ENEMIES")
        self.assertFalse(plan.needs_carrier)

    def test_pure_action_skill_keeps_carrier(self) -> None:
        spec = _spec({
            "id": "probe", "type": "ACTIVE", "activation_chance": 1.0,
            "actions": [{"type": "damage", "damage_type": "WEAPON",
                         "coefficient": 1.0, "target": "SINGLE_RANDOM_ENEMY"}],
        })
        plan = build_skill_plan(spec)
        self.assertEqual(plan.lowered_actions, ())
        self.assertEqual(len(plan.user_actions), 1)
        self.assertTrue(plan.needs_carrier)  # 载体组现状保留

    def test_prepare_plan_carries_block_target_and_purge(self) -> None:
        spec = _spec({
            "id": "probe", "type": "ACTIVE", "activation_chance": 1.0,
            "preparation": "REQUIRED",
            "damage": {"type": "WEAPON", "coefficient": 1.0},
            "prepare_effects": {
                "target": "SINGLE_HIGHEST_BUFF_COUNT_ENEMY",
                "dispel": {"max": [2, 4]},
            },
        })
        plan = build_prepare_plan(spec)
        self.assertIsNotNone(plan)
        self.assertEqual(plan.lowered_actions, ())  # 只有 dispel → 无条目组
        self.assertTrue(plan.needs_carrier)
        self.assertEqual(
            plan.carrier_target.arena_spec.name if plan.carrier_target.arena_spec else None,
            "SINGLE_HIGHEST_BUFF_COUNT_ENEMY",
        )
        self.assertEqual(plan.dispel.max_min, 2)
        self.assertEqual(plan.dispel.max_max, 4)


class ExecutionBehaviorTests(unittest.TestCase):
    """三入口改道后的关键行为。"""

    @staticmethod
    def _battle(entry: dict, *, rounds: int = 3, seed: int = 3):
        entry = {**entry, "id": entry.get("id", "probe")}
        config = parse_config({
            "max_rounds": rounds, "seed": seed,
            "skill_library": {entry["id"]: entry},
            "special_states": _SPECIAL,
            "teams": [
                {"generals": [
                    _general("甲", speed=300, inherent_skill=entry["id"]),
                    _general("乙", "DEPUTY_1", speed=200),
                ]},
                {"generals": [
                    _general("敌一", speed=60, attack=1),
                    _general("敌二", "DEPUTY_1", speed=50, attack=1),
                ]},
            ],
        })
        return build_battle(config, seed=seed)

    def test_cast_count_increments_before_effects_settle(self) -> None:
        # 密计诛逆类：自身触发器在结算期间要看到当次施放序号——递增点必须
        # 在首个效果组实际结算前（on_first_targets）。
        entry = {
            "id": "probe", "type": "ACTIVE", "activation_chance": 1.0,
            "damage": {"type": "WEAPON", "coefficient": 0.1},
            "triggers": [{
                "event": "ACTIVE_SKILL_AFTER", "chance": 1.0,
                "actions": [{"type": "state", "state_id": "sure_hit",
                             "target": "SELF", "duration": 1}],
            }],
        }
        battle = self._battle(entry)
        battle.run()
        counts = battle.context.metadata.get("arena_cast_counts") or {}
        self.assertEqual(counts.get("A1:probe"), 3, "每回合各成功发动一次")

    def test_record_targets_come_from_selected_units(self) -> None:
        # 施放记录的目标 = 实际选中的目标（载体或收集），战报“目标”读它。
        entry = {
            "id": "probe", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SINGLE_DETERMINISTIC_ENEMY",
            "damage": {"type": "WEAPON", "coefficient": 0.1},
        }
        battle = self._battle(entry, rounds=1)
        battle.run()
        records = [r for r in battle.scheduler.records if r.skill_id == "probe"]
        self.assertTrue(records)
        self.assertEqual(records[0].target_ids, ("B1",))
        self.assertEqual(records[0].damage_target_ids, ("B1",))

    def test_pre_battle_gate_orders_note_before_actions(self) -> None:
        # 被动静态经闸门：战报“发动了【】”在效果之前、与引擎同款文案；
        # 与另一武将的 PRE_BATTLE_SKILL 触发器按速度顺序先后落地。
        passive = {
            "id": "static_passive", "type": "PASSIVE", "target": "SELF",
            "apply_states": [{"state_id": "sure_hit", "duration": 2}],
        }
        marker = {
            "id": "marker", "type": "PASSIVE", "target": "SELF",
            "triggers": [{
                "event": "PRE_BATTLE_SKILL", "chance": 1.0,
                "actions": [{"type": "state", "state_id": "insight",
                             "target": "SELF", "duration": 2}],
            }],
        }
        config = parse_config({
            "max_rounds": 1, "seed": 3,
            "skill_library": {"static_passive": passive, "marker": marker},
            "special_states": _SPECIAL,
            "teams": [
                {"generals": [
                    _general("甲", speed=100, inherent_skill="static_passive"),
                    _general("乙", "DEPUTY_1", speed=300, inherent_skill="marker"),
                ]},
                {"generals": [_general("敌", speed=10, attack=1)]},
            ],
        })
        battle = build_battle(config, seed=3)
        applied = []
        notes = []
        battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED,
            lambda e: applied.append((e.payload.get("state_id"), e.target_id)),
        )
        battle.context.event_bus.subscribe(
            EventType.BATTLE_NOTE,
            lambda e: notes.append(e.payload.get("message")),
        )
        battle.run()
        # 静态被动的解析在引擎 resolve 循环内、PRE_BATTLE_SKILL 触发器在
        # processors 阶段（循环后）派发——甲(100) 的静态先于乙(300) 的
        # 触发器，与旧路径一致（快照金样已证无回归）。
        self.assertEqual(applied, [("sure_hit", "A1"), ("insight", "A2")])
        self.assertIn("甲 发动了【static_passive】", notes)

    def test_pre_battle_gate_applies_activation_scaling(self) -> None:
        # 发动率的 scaling / cap / floor 在闸门内按持有者实时属性改写。
        passive = {
            "id": "scaled_passive", "type": "PASSIVE", "target": "SELF",
            "activation_chance": 0.4,
            "activation_chance_scaling": {
                "attribute": "INTELLIGENCE", "a": 0, "b": 500, "c": 1,
            },
            "activation_chance_cap": 0.7,
            "apply_states": [{"state_id": "sure_hit", "duration": 2}],
        }
        config = parse_config({
            "max_rounds": 1, "seed": 3,
            "skill_library": {"scaled_passive": passive},
            "special_states": _SPECIAL,
            "teams": [
                {"generals": [_general("甲", speed=100, intelligence=1000,
                                       inherent_skill="scaled_passive")]},
                {"generals": [_general("敌", speed=10, attack=1)]},
            ],
        })
        battle = build_battle(config, seed=3)
        rolled = []
        original = battle.context.random.chance
        battle.context.random.chance = lambda p: (rolled.append(float(p)), True)[1]
        battle.run()
        self.assertIn(0.7, rolled, "智力 1000 → 0.4×2 = 0.8 封顶 0.7")

    def test_final_rate_in_damage_action_multiplies_final(self) -> None:
        entry = {
            "id": "probe", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SINGLE_DETERMINISTIC_ENEMY",
            "triggers": [{
                "event": "ACTIVE_SKILL_AFTER", "chance": 1.0,
                "actions": [{
                    "type": "damage", "target": "TRIGGER_TARGET",
                    "damage_type": "WEAPON", "coefficient": 1.0,
                    "final_rate": 0.5,
                }],
            }],
        }
        battle = self._battle(entry, rounds=1)
        battle.run()
        hits = [
            e for e in battle.context.event_bus.history
            if e.event_type.name == "DAMAGE_DEALT"
            and e.payload.get("source_skill_id") == "probe"
        ]
        self.assertTrue(hits)
        damage = hits[0].payload.get("damage") or 0
        self.assertGreater(damage, 0)
        self.assertLess(damage, 350, "final_rate 0.5 应把最终伤害砍半（约 150）")


if __name__ == "__main__":
    unittest.main()
