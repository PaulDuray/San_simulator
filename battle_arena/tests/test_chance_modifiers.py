# -*- coding:utf-8 -*-
"""概率类字段统一写法（v4.61）：``X_scaling`` / ``X_cap`` / ``X_floor``。

用户口径（2026-11-28）：所有 chance 类字段都应支持 scaling / cap / floor。
最终概率 = clamp(min(cap, max(floor, X × Σ倍率 + 加成)), 0, 1)，缩放读
执行者实时属性；倍率数组相加（与触发器 chance_scaling 同口径）。

断言策略：执行层用"记录掷骰概率"的方式断言**算出来的概率值**（不依赖
随机结果），配置层直接断言解析出的 spec 字段；全部使用内联战法库，不
依赖真实数据。
"""

from __future__ import annotations

import inspect
import unittest
from types import SimpleNamespace

from battle_arena import action_executor as executor_module
from battle_arena import builder as builder_module
from battle_arena import state_chance
from battle_arena.activation_rules import effective_activation_chance
from battle_arena.builder import build_battle
from battle_arena.chance import chance_factor_sum, resolve_chance, unit_chance
from battle_arena.config import (
    AttributeScaling,
    ConfigError,
    _parse_action,
    parse_config,
)
from sgs_v2.battle_core.effects import ApplyStateEffect
from sgs_v2.battle_core.events import EventType
from sgs_v2.battle_core.stage11_state_runtime import Stage11StateRuntime
from tests.test_yanxing_priority import _general

# 统率缩放：倍率 = 统率 / 200（HALF）、统率 / 400（QUARTER）。内联武将的
# 实际统率由构建流程决定（含星级等加成），期望值一律用战斗内实测值计算。
HALF = {"attribute": "DEFENSE", "a": 0, "b": 200, "c": 1}
QUARTER = {"attribute": "DEFENSE", "a": 0, "b": 400, "c": 1}
# 倍率 = 智力 / 200（INT_HALF，金囊探针用）。
INT_HALF = {"attribute": "INTELLIGENCE", "a": 0, "b": 200, "c": 1}


def _actor_defense(battle) -> float:
    """执行者甲（A1）的实时统率。"""
    from battle_arena.scaling import unit_attribute_value

    return unit_attribute_value(
        battle.context, battle.context.units["A1"], "DEFENSE"
    )


def _actor_intelligence(battle) -> float:
    """执行者甲（A1）的实时智力。"""
    from battle_arena.scaling import unit_attribute_value

    return unit_attribute_value(
        battle.context, battle.context.units["A1"], "INTELLIGENCE"
    )


def _factors(battle, *scalings) -> list[float]:
    """按实测统率把缩放规格换算成期望概率的乘数（base=0.5 时直接用）。"""
    d = _actor_defense(battle)
    out = []
    for scaling in scalings:
        ratio = (d + scaling["a"]) / scaling["b"] * scaling["c"]
        out.append(0.5 * ratio)
    return out


def _probe(actions, *, trigger=None, event="ROUND_START", skill_type="PASSIVE"):
    entry = {"event": event, "chance": 1.0, "actions": actions}
    if trigger:
        entry.update(trigger)
    return {
        "id": "probe", "name": "探针", "type": skill_type, "target": "SELF",
        "triggers": [entry],
    }


def _run(actions, *, trigger=None, event="ROUND_START", skill_type="PASSIVE",
         library_extra=None, ally=None, enemy_skills=(), max_rounds=1, seed=1,
         defense=100):
    library = {"probe": _probe(actions, trigger=trigger, event=event,
                               skill_type=skill_type)}
    library.update(library_extra or {})
    team_a = [_general("甲", speed=300, skills=["probe"], defense=defense)]
    if ally is not None:
        team_a.append(ally)
    config = parse_config({
        "max_rounds": max_rounds,
        "seed": seed,
        "skill_library": library,
        "teams": [
            {"generals": team_a},
            {"generals": [_general("乙", speed=10, skills=list(enemy_skills))]},
        ],
    })
    battle = build_battle(config, seed=seed)
    return battle


def _recording(battle):
    """包装随机源：记录每次 chance() 收到的概率值（掷骰照常进行）。"""
    seen: list[float] = []
    random = battle.context.random
    original = random.chance

    def chance(probability):
        seen.append(float(probability))
        return original(probability)

    random.chance = chance
    return seen


def _rolled(seen, expected) -> bool:
    return any(abs(value - expected) < 1e-9 for value in seen)


def _applied(battle, state_id: str) -> list[str]:
    owners: list[str] = []
    battle.context.event_bus.subscribe(
        EventType.STATE_APPLIED,
        lambda e: owners.append(e.target_id)
        if (e.payload or {}).get("state_id") == state_id else None,
    )
    battle.run()
    return owners


class ResolveChanceTests(unittest.TestCase):
    def test_order_scale_bonus_floor_cap_clamp(self) -> None:
        # unit_chance：读执行者属性 → 缩放 → 加成 → floor → cap → 截取。
        unit = SimpleNamespace(unit_id="A1", defense=100.0)
        context = SimpleNamespace(metadata={})
        scaling = AttributeScaling(attribute="DEFENSE", a=0, b=200, c=1)
        # 0.4 × 100/200 = 0.2；加成 +0.15 → 0.35；floor 0.3 / cap 0.5 不生效。
        value = unit_chance(context, unit, 0.4, scaling, 0.15,
                            floor=0.3, cap=0.5)
        self.assertAlmostEqual(value, 0.35)
        # floor 抬高：0.35 → 0.4。
        value = unit_chance(context, unit, 0.4, scaling, 0.15, floor=0.4)
        self.assertAlmostEqual(value, 0.4)
        # cap 压低：0.35 → 0.25。
        value = unit_chance(context, unit, 0.4, scaling, 0.15, cap=0.25)
        self.assertAlmostEqual(value, 0.25)
        # 先 floor 后 cap：两者都写时 cap 优先（解析期要求 floor ≤ cap）。
        value = unit_chance(context, unit, 0.0, None, floor=0.2, cap=0.5)
        self.assertAlmostEqual(value, 0.2)
        value = unit_chance(context, unit, 1.0, None, floor=0.2, cap=0.5)
        self.assertAlmostEqual(value, 0.5)

    def test_bonuses_added_in_order_before_bounds(self) -> None:
        self.assertAlmostEqual(resolve_chance(0.5, 1.0, 0.1, 0.2), 0.8)
        self.assertAlmostEqual(resolve_chance(0.5, 1.0, 0.1, 0.2, cap=0.7), 0.7)
        self.assertAlmostEqual(resolve_chance(0.5, 1.0, -0.2, floor=0.4), 0.4)
        # 最终仍截到 [0, 1]。
        self.assertEqual(resolve_chance(0.8, 1.0, 0.5), 1.0)
        self.assertEqual(resolve_chance(0.2, 1.0, -0.5), 0.0)

    def test_resolve_chance_without_modifiers_is_identity(self) -> None:
        # 未配置新键时结果与裸数值逐位一致（含 0 / 1 边界）。
        for raw in (0.0, 0.1, 0.35, 0.5, 0.95, 1.0):
            self.assertEqual(resolve_chance(raw), raw)

    def test_factor_sum_supports_object_array_and_none(self) -> None:
        context = SimpleNamespace()
        unit = SimpleNamespace(unit_id="A1")

        def value_of(unit_, attribute_):
            return 100.0

        single = SimpleNamespace(attribute="DEFENSE", factor=lambda v: v / 200.0)
        self.assertAlmostEqual(
            chance_factor_sum(context, unit, single, value_of=value_of), 0.5
        )
        # 数组：倍率相加 0.5 + 0.25 = 0.75。
        other = SimpleNamespace(attribute="SPEED", factor=lambda v: v / 400.0)
        self.assertAlmostEqual(
            chance_factor_sum(context, unit, (single, other), value_of=value_of), 0.75
        )
        self.assertEqual(chance_factor_sum(context, unit, None, value_of=value_of), 1.0)
        self.assertEqual(chance_factor_sum(context, unit, (), value_of=value_of), 1.0)


class ChanceFormulaRuntimeTests(unittest.TestCase):
    """执行层：各判定点算出的概率 = 缩放 → floor → cap。"""

    def test_state_apply_chance_scaling_cap_floor(self) -> None:
        base = {"type": "state", "state_id": "po_zhan",
                "target": "SINGLE_RANDOM_ENEMY", "duration": 3, "removable": True}
        # 单缩放：0.5 × 统率/200。
        battle = _run([dict(base, chance=0.5, chance_scaling=HALF)])
        seen = _recording(battle)
        expected = _factors(battle, HALF)[0]
        battle.run()
        self.assertTrue(_rolled(seen, expected), (expected, seen))
        # 数组缩放相加：0.5 × (统率/200 + 统率/400)。
        battle = _run([dict(base, chance=0.5,
                            chance_scaling=[HALF, QUARTER])])
        seen = _recording(battle)
        half, quarter = _factors(battle, HALF, QUARTER)
        battle.run()
        self.assertTrue(_rolled(seen, half + quarter), (half + quarter, seen))
        # cap：缩放值压到 cap。
        battle = _run([dict(base, chance=0.5, chance_scaling=HALF,
                            chance_cap=0.2)])
        seen = _recording(battle)
        scaled = _factors(battle, HALF)[0]
        battle.run()
        self.assertTrue(_rolled(seen, min(0.2, scaled)), seen)
        # floor：缩放值抬到 floor。
        battle = _run([dict(base, chance=0.5, chance_scaling=HALF,
                            chance_floor=0.3)])
        seen = _recording(battle)
        scaled = _factors(battle, HALF)[0]
        battle.run()
        self.assertTrue(_rolled(seen, max(0.3, scaled)), seen)
        # 先 floor 后 cap：floor > cap 在解析期报错；缩放值低于 floor 时被
        # 抬到 floor，再被 cap 截（结果落在 [floor, cap] 内）。
        battle = _run([dict(base, chance=0.5, chance_scaling=HALF,
                            chance_floor=0.31, chance_cap=0.32)])
        seen = _recording(battle)
        scaled = _factors(battle, HALF)[0]
        battle.run()
        self.assertTrue(_rolled(seen, min(0.32, max(0.31, scaled))), seen)

    def test_state_floor_zero_chance_always_applies(self) -> None:
        action = {"type": "state", "state_id": "po_zhan",
                  "target": "SINGLE_RANDOM_ENEMY", "duration": 3,
                  "removable": True, "chance": 0.0, "chance_floor": 1.0}
        battle = _run([action])
        self.assertEqual(_applied(battle, "po_zhan"), ["B1"])

    def test_state_cap_zero_chance_never_applies(self) -> None:
        action = {"type": "state", "state_id": "po_zhan",
                  "target": "SINGLE_RANDOM_ENEMY", "duration": 3,
                  "removable": True, "chance": 1.0, "chance_cap": 0.0}
        battle = _run([action])
        self.assertEqual(_applied(battle, "po_zhan"), [])

    def test_effect_chance_cap_applies_without_scaling(self) -> None:
        # v4.61 起：未配置缩放/加成时 effect_chance_cap 也生效（此前被忽略）。
        action = {"type": "state", "state_id": "po_zhan", "target": "SELF",
                  "duration": 3, "removable": True,
                  "effect_chance": 0.9, "effect_chance_cap": 0.2}
        battle = _run([action])
        registered: list[float] = []
        original = state_chance.register_instance_effect_chance

        def spy(context, instance_id, chance):
            if chance is not None:
                registered.append(float(chance))
            return original(context, instance_id, chance)

        state_chance.register_instance_effect_chance = spy
        try:
            battle.run()
        finally:
            state_chance.register_instance_effect_chance = original
        self.assertTrue(registered, "应登记状态生效概率")
        for value in registered:
            self.assertAlmostEqual(value, 0.2)

    def test_trigger_chance_floor(self) -> None:
        action = {"type": "state", "state_id": "po_zhan", "target": "SELF",
                  "duration": 3, "removable": True}
        battle = _run([action], trigger={"chance": 0.0, "chance_floor": 1.0})
        self.assertEqual(_applied(battle, "po_zhan"), ["A1"])

    def test_group_chance_all_scaling_cap(self) -> None:
        inner = {"type": "state", "state_id": "po_zhan", "target": "SELF",
                 "duration": 3, "removable": True}
        for extra, pick in (
            ({"chance_all": 0.5, "chance_scaling": HALF}, lambda v: v),
            ({"chance_all": 0.5, "chance_scaling": HALF, "chance_cap": 0.2},
             lambda v: min(0.2, v)),
            ({"chance_all": 0.5, "chance_scaling": HALF, "chance_floor": 0.3},
             lambda v: max(0.3, v)),
        ):
            battle = _run([{"type": "group", "target": "SELF",
                            "actions": [inner], **extra}])
            seen = _recording(battle)
            expected = pick(_factors(battle, HALF)[0])
            battle.run()
            self.assertTrue(_rolled(seen, expected), (extra, expected, seen))

    def test_group_cap_zero_blocks_group(self) -> None:
        inner = {"type": "state", "state_id": "po_zhan", "target": "SELF",
                 "duration": 3, "removable": True}
        battle = _run([{"type": "group", "target": "SELF", "actions": [inner],
                        "chance_all": 1.0, "chance_cap": 0.0}])
        self.assertEqual(_applied(battle, "po_zhan"), [])

    def test_repeat_chance_all_and_iteration_chance(self) -> None:
        inner = {"type": "attribute", "target": "SELF", "attribute": "DEFENSE",
                 "amount": 1, "duration": 1}
        battle = _run([{"type": "repeat", "min": 3, "max": 3, "actions": [inner],
                        "chance_all": 0.5, "chance_scaling": HALF,
                        "iteration_chance": 0.8, "iteration_chance_cap": 0.1}])
        seen = _recording(battle)
        scaled = _factors(battle, HALF)[0]
        battle.run()
        self.assertTrue(_rolled(seen, scaled), (scaled, seen))
        self.assertTrue(_rolled(seen, 0.1), seen)

    def test_repeat_per_dot_type_chance_all(self) -> None:
        inner = {"type": "attribute", "target": "SELF", "attribute": "DEFENSE",
                 "amount": 1, "duration": 1}
        battle = _run([{"type": "repeat_per_dot_type", "actions": [inner],
                        "chance_all": 0.5, "chance_scaling": HALF,
                        "chance_cap": 0.2}])
        seen = _recording(battle)
        scaled = _factors(battle, HALF)[0]
        battle.run()
        self.assertTrue(_rolled(seen, min(0.2, scaled)), seen)

    def test_conditional_branch_chance(self) -> None:
        inner = {"type": "state", "state_id": "po_zhan", "target": "SELF",
                 "duration": 3, "removable": True}
        action = {"type": "conditional", "iterate": "SELF", "branches": [
            {"conditions": {"owner_position": "COMMANDER"}, "chance": 0.5,
             "chance_scaling": HALF, "chance_cap": 0.2, "actions": [inner]},
        ]}
        battle = _run([action])
        seen = _recording(battle)
        scaled = _factors(battle, HALF)[0]
        battle.run()
        self.assertTrue(_rolled(seen, min(0.2, scaled)), (scaled, seen))

    def test_plain_chance_actions(self) -> None:
        """attribute / steal / normal_attack / heal_by_damage / cancel_active_skill。"""
        cases = {
            "attribute": {"type": "attribute", "target": "SELF",
                          "attribute": "DEFENSE", "amount": 10, "duration": 2},
            "steal": {"type": "steal", "target": "SINGLE_RANDOM_ENEMY",
                      "attributes": ["ATTACK"], "amount": 5, "duration": 2},
            "normal_attack": {"type": "normal_attack",
                              "target": "SINGLE_RANDOM_ENEMY"},
            "heal_by_damage": {"type": "heal_by_damage", "ratio": 0.5},
            "cancel_active_skill": {"type": "cancel_active_skill"},
        }
        for kind, base in cases.items():
            for extra, pick in (
                ({"chance": 0.5, "chance_scaling": HALF}, lambda v: v),
                ({"chance": 0.5, "chance_scaling": HALF, "chance_cap": 0.2},
                 lambda v: min(0.2, v)),
                ({"chance": 0.5, "chance_scaling": HALF, "chance_floor": 0.3},
                 lambda v: max(0.3, v)),
            ):
                battle = _run([dict(base, **extra)])
                seen = _recording(battle)
                expected = pick(_factors(battle, HALF)[0])
                battle.run()
                self.assertTrue(_rolled(seen, expected), (kind, extra, expected, seen))

    def test_settle_dot_chance(self) -> None:
        action = {"type": "settle_dot", "state_id": "burn",
                  "chance": 0.5, "chance_scaling": HALF, "chance_cap": 0.2}
        battle = _run([action])
        seen = _recording(battle)
        scaled = _factors(battle, HALF)[0]
        battle.run()
        self.assertTrue(_rolled(seen, min(0.2, scaled)), seen)


class TransferChanceTests(unittest.TestCase):
    def _library(self, action):
        library = {
            # 阵法类型 + 行动开始时机（与雁行阵一致）：持有者身上的伪报
            # 只压制指挥/被动，不影响阵法。
            "probe": {
                "id": "probe", "name": "转移探针", "type": "FORMATION",
                "applicable_troop_types": ["BOW"], "target": "SELF",
                "triggers": [{"event": "ACTION_START_SKILLS", "chance": 1.0,
                              "actions": [action]}],
            },
            "debuff": {
                "id": "debuff", "name": "负面源", "type": "COMMAND",
                "target": "SELF",
                "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                              "actions": [{"type": "state", "state_id": "po_zhan",
                                           "target": "SELF", "duration": 9,
                                           "removable": True}]}],
            },
            "fr_source": {
                "id": "fr_source", "name": "伪报源", "type": "COMMAND",
                "target": "SELF",
                "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                              "actions": [{"type": "state", "state_id": "false_report",
                                           "target": "SELF", "expires_round": 9,
                                           "removable": True}]}],
            },
        }
        return library

    @staticmethod
    def _battle(library, *, seed=1, with_fr=False, commander_extra=()):
        """甲（主将，持 probe）+ 丙（副将，持 debuff）对 乙。"""
        config = parse_config({
            "max_rounds": 1, "seed": seed, "skill_library": library,
            "teams": [
                {"generals": [
                    _general("甲", speed=300, defense=100,
                             skills=["probe"] + (["fr_source"] if with_fr else [])
                             + list(commander_extra)),
                    _general("丙", speed=90, skills=["debuff"],
                             position="DEPUTY_1"),
                ]},
                {"generals": [_general("乙", speed=10)]},
            ],
        })
        return build_battle(config, seed=seed)

    @staticmethod
    def _moved(battle, state_id="false_report"):
        return [
            e.target_id or (e.payload or {}).get("owner_id")
            for e in battle.context.event_bus.history
            if e.event_type.name == "STATE_TRANSFERRED"
            and (e.payload or {}).get("state_id") == state_id
        ]

    def test_top_level_chance_scaling_cap(self) -> None:
        action = {"type": "transfer", "source": "FIXED_ALL_TEAM",
                  "target": "SINGLE_RANDOM_ENEMY", "side": "debuff",
                  "kinds": [1, 1], "duration": 1, "chance": 0.5,
                  "chance_scaling": HALF, "chance_cap": 0.2}
        battle = self._battle(self._library(action))
        seen = _recording(battle)
        scaled = _factors(battle, HALF)[0]
        battle.run()
        self.assertTrue(_rolled(seen, min(0.2, scaled)), seen)

    def test_step_cap_zero_disables_priority(self) -> None:
        # 倍率 0.5 → 0.5，cap 压到 0：优先判定恒失败 → 回落普通抽取
        # （kinds=[1,1] 时普通抽取不一定抽到伪报）。
        action = {"type": "transfer", "source": "FIXED_ALL_TEAM",
                  "target": "SINGLE_RANDOM_ENEMY", "side": "debuff",
                  "kinds": [1, 1], "duration": 1,
                  "priority": {"state_ids": ["false_report"], "steps": [
                      {"source": "TEAM_COMMANDER", "chance": 1.0,
                       "chance_scaling": HALF, "chance_cap": 0.0},
                      {"source": "FIXED_ALL_TEAM", "chance": 0.0},
                  ]}}
        library = self._library(action)
        moved_first = 0
        for seed in range(1, 25):
            battle = self._battle(library, seed=seed, with_fr=True)
            battle.run()
            moved = self._moved(battle)
            if moved and moved[0] == "A1":
                moved_first += 1
        self.assertLess(moved_first, 24, "cap=0 的优先判定不应 100% 命中")

    def test_step_floor_one_always_hits(self) -> None:
        action = {"type": "transfer", "source": "FIXED_ALL_TEAM",
                  "target": "SINGLE_RANDOM_ENEMY", "side": "debuff",
                  "kinds": [1, 1], "duration": 1,
                  "priority": {"state_ids": ["false_report"], "steps": [
                      {"source": "TEAM_COMMANDER", "chance": 0.0,
                       "chance_floor": 1.0},
                      {"source": "FIXED_ALL_TEAM", "chance": 0.0},
                  ]}}
        library = self._library(action)
        for seed in range(1, 8):
            battle = self._battle(library, seed=seed, with_fr=True)
            battle.run()
            self.assertEqual(self._moved(battle), ["A1"], f"seed {seed}")

    def test_transfer_expands_in_sorted_order(self) -> None:
        # v4.61 修复：抽取结果按 options 排序顺序展开（此前迭代 set，转移
        # 先后取决于进程级哈希种子）。把 sample 打成倒序返回，展开顺序
        # 仍应是排序后的 (state_id, 单位) 顺序。
        action = {"type": "transfer", "source": "FIXED_ALL_TEAM",
                  "target": "SINGLE_RANDOM_ENEMY", "side": "debuff",
                  "kinds": [3, 3], "duration": 1}
        library = self._library(action)
        battle = self._battle(library, with_fr=True)
        random = battle.context.random
        original_sample = random.sample
        random.sample = lambda population, k: list(original_sample(population, k))[::-1]
        battle.run()
        transferred = [
            (e.target_id or (e.payload or {}).get("owner_id"),
             (e.payload or {}).get("state_id"))
            for e in battle.context.event_bus.history
            if e.event_type.name == "STATE_TRANSFERRED"
        ]
        # 主将甲的伪报 + 副将丙的破绽，全部转出；顺序 = (state_id, 单位) 排序。
        self.assertEqual(transferred, [("A1", "false_report"), ("A2", "po_zhan")])


class MultiStateChanceTests(unittest.TestCase):
    def test_top_level_chance_is_honored(self) -> None:
        # v4.61 补齐：此前多候选状态动作顶层的 chance 解析后被丢弃。
        action = {"type": "state", "state_ids": ["po_zhan", "false_report"],
                  "apply_type": "sequential", "target": "SINGLE_RANDOM_ENEMY",
                  "duration": 3, "removable": True,
                  "chance": 0.5, "chance_scaling": HALF, "chance_cap": 0.2}
        battle = _run([action])
        seen = _recording(battle)
        battle.run()
        self.assertTrue(_rolled(seen, 0.2), seen)

    def test_candidates_do_not_roll_again(self) -> None:
        spec = _parse_action(
            {"type": "state", "state_ids": ["po_zhan", "false_report"],
             "apply_type": "sequential", "duration": 3, "removable": True,
             "chance": 0.5, "chance_scaling": HALF, "chance_cap": 0.2},
            "$.action",
        )
        self.assertEqual(spec.chance, 0.5)
        self.assertIsNotNone(spec.chance_scaling)
        self.assertEqual(spec.chance_cap, 0.2)
        for candidate in spec.state_candidates:
            self.assertEqual(candidate.chance, 1.0)
            self.assertIsNone(candidate.chance_scaling)
            self.assertIsNone(candidate.chance_cap)
            self.assertEqual(candidate.chance_bonus, ())


class NativePathChanceTests(unittest.TestCase):
    """引擎原生路径（apply_states）：cap / floor 不再被丢弃。"""

    def _battle(self, state: dict):
        skill = {"id": "cmd_probe", "name": "原生探针", "type": "COMMAND",
                 "target": "SELF", "apply_states": [state]}
        config = parse_config({
            "max_rounds": 1,
            "teams": [
                {"generals": [_general("军师", inherent_skill=skill,
                                       defense=100)]},
                {"generals": [_general("敌人")]},
            ],
        })
        return build_battle(config, seed=1)

    def test_apply_chance_cap_zero(self) -> None:
        battle = self._battle({"state_id": "insight", "duration": 5,
                               "removable": True, "chance": 1.0,
                               "chance_cap": 0.0})
        self.assertEqual(_applied(battle, "insight"), [])
        battle = self._battle({"state_id": "insight", "duration": 5,
                               "removable": True, "chance": 1.0})
        self.assertEqual(_applied(battle, "insight"), ["A1"])

    def test_effect_chance_cap_applies_to_native_params(self) -> None:
        battle = self._battle({"state_id": "evasion", "duration": 3,
                               "effect_chance": 0.9, "effect_chance_cap": 0.2})
        captured: list[float] = []
        executor = battle.systems.effect_executor
        original = executor.execute

        def spy(ctx, effect):
            if isinstance(effect, ApplyStateEffect) and effect.state_id == "evasion":
                captured.append(float(effect.runtime_params.probability))
            return original(ctx, effect)

        executor.execute = spy
        battle.run()
        self.assertEqual(len(captured), 1)
        self.assertAlmostEqual(captured[0], 0.2)


class JinNangChanceTests(unittest.TestCase):
    def _frozen(self, state: dict) -> tuple:
        config = parse_config({
            "max_rounds": 1,
            "teams": [
                {"generals": [_general(
                    "诸葛", inherent_skill={
                        "id": "jin_nang_probe", "name": "锦囊探针",
                        "type": "COMMAND", "target": "SELF",
                        "apply_states": [state]},
                    intelligence=100)]},
                {"generals": [_general("敌人")]},
            ],
        })
        battle = build_battle(config, seed=1)
        intelligence = _actor_intelligence(battle)
        captured: list = []
        executor = battle.systems.effect_executor
        original = executor.execute

        def spy(ctx, effect):
            if isinstance(effect, ApplyStateEffect) and effect.state_id == "jin_nang":
                captured.append(
                    (effect.runtime_params.odd_chance,
                     effect.runtime_params.even_chance)
                )
            return original(ctx, effect)

        executor.execute = spy
        battle.run()
        self.assertEqual(len(captured), 1, "战前应把锦囊施加给自身")
        return captured[0] + (intelligence,)

    def test_odd_even_inherit_state_chance_scaling(self) -> None:
        # v4.61 修复：原生路径的金囊奇偶判定概率沿用状态声明的 chance_scaling
        # （此前完全不缩放——锦囊妙计"奇数 32% / 偶数 75%（受智力影响）"
        # 一直按裸数值结算）。
        base = {"state_id": "jin_nang", "trigger_chance_odd": 0.3,
                "trigger_chance_even": 0.6, "duration": 9, "removable": True}
        odd, even, intelligence = self._frozen(dict(base, chance_scaling=INT_HALF))
        factor = intelligence / 200
        self.assertAlmostEqual(odd, 0.3 * factor, places=6)
        self.assertAlmostEqual(even, 0.6 * factor, places=6)
        # 未写缩放：裸数值原样冻结。
        odd, even, _ = self._frozen(dict(base))
        self.assertEqual((odd, even), (0.3, 0.6))
        # 自身写了 _scaling / _cap / _floor 时以自身为准（覆盖沿用）。
        odd, even, _ = self._frozen(dict(
            base, chance_scaling=INT_HALF,
            trigger_chance_odd_scaling=QUARTER, trigger_chance_odd_cap=0.05,
            trigger_chance_even_floor=0.9,
        ))
        self.assertAlmostEqual(odd, 0.05, places=6)
        self.assertAlmostEqual(even, 0.9, places=6)


class GuardDispelChanceTests(unittest.TestCase):
    def test_json_path_freezes_dispel_chance_scaling(self) -> None:
        # v4.71：guard 的净化概率缩放只读专用键 dispel_chance_scaling
        # （此前借用 output_scaling，该通道已废弃）。
        from tests.test_guard_redirect import _battle, _manchong_skill

        battle = _battle()
        captured: list = []
        executor = battle.systems.effect_executor
        original = executor.execute

        def spy(ctx, effect):
            if isinstance(effect, ApplyStateEffect) and effect.state_id == "guard":
                params = effect.runtime_params
                captured.append((params.dispel_chance, params.dispel_factor))
            return original(ctx, effect)

        executor.execute = spy
        battle.run()
        self.assertEqual(len(captured), 1)
        chance, factor = captured[0]
        # 0.55 × (200 + 1853) / 1853，智力 200（_manchong_skill 的施加者）。
        self.assertAlmostEqual(chance, 0.55 * 2053 / 1853, places=6)
        self.assertEqual(factor, 1.0)

    def test_guard_output_scaling_is_rejected(self) -> None:
        # v4.71：output_scaling 借用通道废弃——解析期直接报错并提示新键。
        from tests.test_guard_redirect import _battle, _manchong_skill

        skill = _manchong_skill()
        skill["triggers"][0]["actions"][0]["actions"][0]["output_scaling"] = {
            "attribute": "INTELLIGENCE", "a": 1853, "b": 1853, "c": 1,
        }
        with self.assertRaisesRegex(ConfigError, "dispel_chance_scaling"):
            _battle(manchong_skill=skill)


class ActivationChanceTests(unittest.TestCase):
    def _activation(self, battle) -> float:
        runtime = next(
            item for item in battle.context.skill_runtimes.values()
            if item.owner_id == "A1"
        )
        return effective_activation_chance(
            battle.context, battle.systems, runtime
        )

    def _battle(self, skill: dict):
        config = parse_config({
            "max_rounds": 1,
            "teams": [
                {"generals": [_general("甲", speed=100, inherent_skill=skill,
                                       defense=100)]},
                {"generals": [_general("乙", speed=10)]},
            ],
        })
        return build_battle(config, seed=1)

    def _activation(self, battle) -> float:
        runtime = next(
            item for item in battle.context.skill_runtimes.values()
            if item.owner_id == "A1"
        )
        return effective_activation_chance(
            battle.context, battle.systems, runtime
        )

    def _skill(self, **extra) -> dict:
        skill = {"id": "act_probe", "name": "主动探针", "type": "ACTIVE",
                 "activation_chance": 0.5, "damage": {"type": "WEAPON",
                                                      "coefficient": 1.0}}
        skill.update(extra)
        return skill

    def test_scaling_cap_floor(self) -> None:
        battle = self._battle(self._skill(activation_chance_scaling=HALF))
        scaled = _factors(battle, HALF)[0]
        self.assertAlmostEqual(self._activation(battle), scaled)
        battle = self._battle(self._skill(
            activation_chance_scaling=HALF, activation_chance_cap=0.2))
        self.assertAlmostEqual(self._activation(battle), min(0.2, scaled))
        battle = self._battle(self._skill(
            activation_chance_scaling=HALF, activation_chance_floor=0.35))
        self.assertAlmostEqual(self._activation(battle), max(0.35, scaled))
        # 数组缩放相加。
        battle = self._battle(self._skill(
            activation_chance_scaling=[HALF, QUARTER]))
        half, quarter = _factors(battle, HALF, QUARTER)
        self.assertAlmostEqual(self._activation(battle), half + quarter)
        # 未配置缩放时与裸数值一致。
        self.assertAlmostEqual(
            self._activation(self._battle(self._skill())), 0.5)

    def test_scaling_requires_activation_chance(self) -> None:
        with self.assertRaises(ConfigError):
            self._battle({"id": "act_probe", "name": "主动探针",
                          "type": "ACTIVE",
                          "activation_chance_scaling": HALF,
                          "damage": {"type": "WEAPON", "coefficient": 1.0}})


class PierceChanceTests(unittest.TestCase):
    def _effect(self, **extra):
        fields = {
            "kind": "pierce_on_damage", "rate": 0.2, "chance": 0.3,
            "chance_scaling_attribute": "ATTACK", "chance_scaling_a": 300,
            "chance_scaling_b": 300, "chance_scaling_c": 1,
        }
        fields.update(extra)
        return SimpleNamespace(**fields)

    def _context(self, attack, system=None):
        return SimpleNamespace(
            units={"A1": SimpleNamespace(attack=attack)},
            metadata={"arena_attribute_system": system} if system else {},
        )

    def test_scaling_uses_live_attribute(self) -> None:
        pierce = Stage11StateRuntime._pierce_chance
        # 未登记属性系统：回退基础值 300 → 0.3 × 600/300 = 0.6。
        self.assertAlmostEqual(pierce(self._context(300), "A1", self._effect()), 0.6)
        # 登记后读实时值：基础 300、修正后 600 → 0.3 × (600+300)/300 = 0.9。
        system = SimpleNamespace(
            get_attribute=lambda ctx, unit, name: 600.0
        )
        self.assertAlmostEqual(
            pierce(self._context(300, system), "A1", self._effect()), 0.9
        )

    def test_cap_and_floor(self) -> None:
        pierce = Stage11StateRuntime._pierce_chance
        self.assertAlmostEqual(
            pierce(self._context(900), "A1", self._effect(chance_cap=0.5)), 0.5
        )
        # 武力 0 → 0.3 × 300/300 = 0.3 → floor 抬到 0.4。
        self.assertAlmostEqual(
            pierce(self._context(0), "A1", self._effect(chance_floor=0.4)), 0.4
        )


class ConfigParseTests(unittest.TestCase):
    def test_actions_accept_modifiers(self) -> None:
        modifiers = {"chance": 0.5, "chance_scaling": HALF,
                     "chance_cap": 0.8, "chance_floor": 0.2}
        cases = {
            "attribute": {"type": "attribute", "target": "SELF",
                          "attribute": "DEFENSE", "amount": 10, "duration": 2},
            "steal": {"type": "steal", "target": "SINGLE_RANDOM_ENEMY",
                      "attributes": ["ATTACK"], "amount": 5, "duration": 2},
            "transfer": {"type": "transfer", "source": "FIXED_ALL_TEAM",
                         "target": "SINGLE_RANDOM_ENEMY", "side": "debuff"},
            "copy_state": {"type": "copy_state", "target": "SINGLE_RANDOM_ENEMY",
                           "duration": 2},
            "heal_by_damage": {"type": "heal_by_damage", "ratio": 0.5},
            "settle_dot": {"type": "settle_dot", "state_id": "burn"},
            "stack_layer_damage": {"type": "stack_layer_damage",
                                   "state_id": "po_zhan", "layers_min": 1,
                                   "coefficient": 1.0},
            "normal_attack": {"type": "normal_attack", "target": "SELF"},
            "cancel_active_skill": {"type": "cancel_active_skill"},
        }
        for kind, base in cases.items():
            parsed = _parse_action(dict(base, **modifiers), f"$.{kind}")
            # 属性动作按属性展开为元组。
            spec = parsed[0] if isinstance(parsed, tuple) else parsed
            self.assertEqual(spec.chance, 0.5, kind)
            self.assertIsNotNone(spec.chance_scaling, kind)
            self.assertEqual(spec.chance_cap, 0.8, kind)
            self.assertEqual(spec.chance_floor, 0.2, kind)

    def test_group_and_repeat_use_chance_all_with_bare_modifiers(self) -> None:
        inner = {"type": "attribute", "target": "SELF", "attribute": "DEFENSE",
                 "amount": 1, "duration": 1}
        modifiers = {"chance_all": 0.5, "chance_scaling": HALF,
                     "chance_cap": 0.8, "chance_floor": 0.2}
        group = _parse_action({"type": "group", "target": "SELF",
                               "actions": [inner], **modifiers}, "$.group")
        self.assertEqual((group.chance_all, group.chance_cap, group.chance_floor),
                         (0.5, 0.8, 0.2))
        repeat = _parse_action(
            {"type": "repeat", "min": 1, "max": 2, "actions": [inner],
             **modifiers, "iteration_chance": 0.6,
             "iteration_chance_scaling": QUARTER, "iteration_chance_cap": 0.3,
             "iteration_chance_floor": 0.1}, "$.repeat")
        self.assertEqual((repeat.chance_all, repeat.chance_cap, repeat.chance_floor),
                         (0.5, 0.8, 0.2))
        self.assertEqual(repeat.iteration_chance_cap, 0.3)
        self.assertEqual(repeat.iteration_chance_floor, 0.1)
        self.assertIsNotNone(repeat.iteration_chance_scaling)
        per_dot = _parse_action({"type": "repeat_per_dot_type",
                                 "actions": [inner], **modifiers}, "$.dot")
        self.assertEqual((per_dot.chance_cap, per_dot.chance_floor), (0.8, 0.2))

    def test_conditional_branch_accepts_modifiers(self) -> None:
        spec = _parse_action({"type": "conditional", "iterate": "SELF", "branches": [
            {"conditions": {"owner_position": "COMMANDER"}, "chance": 0.5,
             "chance_scaling": HALF, "chance_cap": 0.8, "chance_floor": 0.2,
             "actions": [{"type": "attribute", "target": "SELF",
                          "attribute": "DEFENSE", "amount": 1, "duration": 1}]},
        ]}, "$.cond")
        branch = spec.branches[0]
        self.assertEqual((branch.chance, branch.chance_cap, branch.chance_floor),
                         (0.5, 0.8, 0.2))
        self.assertIsNotNone(branch.chance_scaling)

    def test_transfer_step_and_state_native_params(self) -> None:
        transfer = _parse_action(
            {"type": "transfer", "source": "FIXED_ALL_TEAM",
             "target": "SINGLE_RANDOM_ENEMY", "side": "debuff",
             "priority": {"state_ids": ["false_report"], "steps": [
                 {"source": "TEAM_COMMANDER", "chance": 0.5,
                  "chance_scaling": HALF, "chance_cap": 0.8,
                  "chance_floor": 0.2}]}}, "$.transfer")
        step = transfer.priority.steps[0]
        self.assertEqual((step.chance, step.chance_cap, step.chance_floor),
                         (0.5, 0.8, 0.2))
        state = _parse_action(
            {"type": "state", "state_id": "jin_nang",
             "trigger_chance_odd": 0.4, "trigger_chance_odd_scaling": HALF,
             "trigger_chance_odd_cap": 0.7, "trigger_chance_odd_floor": 0.1,
             "trigger_chance_even": 0.3, "trigger_chance_even_cap": 0.6,
             "skip_prepare_chance": 0.35, "skip_prepare_chance_scaling": HALF,
             "skip_prepare_chance_floor": 0.2,
             "commander_skip_prepare_chance": 1.0,
             "commander_skip_prepare_chance_cap": 0.9}, "$.state")
        self.assertEqual(state.trigger_chance_odd_cap, 0.7)
        self.assertEqual(state.trigger_chance_odd_floor, 0.1)
        self.assertIsNotNone(state.trigger_chance_odd_scaling)
        self.assertEqual(state.trigger_chance_even_cap, 0.6)
        self.assertEqual(state.skip_prepare_chance_floor, 0.2)
        self.assertIsNotNone(state.skip_prepare_chance_scaling)
        self.assertEqual(state.commander_skip_prepare_chance_cap, 0.9)

    def test_skill_level_modifiers(self) -> None:
        config = parse_config({
            "max_rounds": 1,
            "skill_library": {
                "haste": {
                    "id": "haste", "name": "准备探针", "type": "ACTIVE",
                    "activation_chance": 1.0, "preparation": "REQUIRED",
                    "target": "SINGLE_RANDOM_ENEMY",
                    "damages": [{"damage_type": "WEAPON", "coefficient": 1.0}],
                    "prepare_hasten": {"chance": 0.5, "scaling": HALF,
                                       "cap": 0.6, "floor": 0.2},
                    "removable_roll": {"side": "debuff", "chance": 0.7,
                                       "chance_scaling": HALF,
                                       "chance_cap": 0.9},
                },
            },
            "teams": [
                {"generals": [_general("甲", skills=["haste"])]},
                {"generals": [_general("乙", speed=10)]},
            ],
        })
        slots = config.teams[0].generals[0].slot_skills()
        skill = next(spec for _, spec in slots if spec.skill_id == "haste")
        self.assertEqual(skill.prepare_hasten.cap, 0.6)
        self.assertEqual(skill.prepare_hasten.floor, 0.2)
        self.assertEqual(skill.removable_roll.cap, 0.9)
        self.assertIsNotNone(skill.removable_roll.scaling)

    def test_pierce_accepts_object_scaling_and_bounds(self) -> None:
        from battle_arena.config import _parse_special_state_effect

        effect = _parse_special_state_effect(
            {"kind": "pierce_on_damage", "rate": 0.2, "chance": 0.3,
             "chance_scaling": {"attribute": "ATTACK", "a": 300, "b": 300, "c": 1},
             "chance_cap": 0.8, "chance_floor": 0.1}, "$.effect")
        self.assertEqual(effect.chance_scaling_attribute, "ATTACK")
        self.assertEqual((effect.chance_scaling_a, effect.chance_scaling_b,
                          effect.chance_scaling_c), (300, 300, 1))
        self.assertEqual((effect.chance_cap, effect.chance_floor), (0.8, 0.1))
        # chance 类字段只对 pierce_on_damage 有意义：写在别的原语上报错。
        with self.assertRaises(ConfigError):
            _parse_special_state_effect(
                {"kind": "activation_rate_up", "rate": 0.1, "chance": 0.5,
                 "skill_type": "ACTIVE"}, "$.effect")

    def test_rejects_unknown_sibling_key(self) -> None:
        for action in (
            {"type": "attribute", "target": "SELF", "attribute": "DEFENSE",
             "amount": 10, "duration": 2, "chance": 0.5, "chance_ceil": 0.3},
            {"type": "state", "state_id": "po_zhan", "target": "SELF",
             "duration": 3, "removable": True, "chance": 0.5, "chance_all": 0.3},
            {"type": "group", "target": "SELF", "actions": [],
             "chance_all": 0.5, "chance_max": 0.3},
        ):
            with self.assertRaises(ConfigError) as ctx:
                _parse_action(action, "$.action")
            self.assertIn("未知键", str(ctx.exception))

    def test_rejects_floor_above_cap(self) -> None:
        with self.assertRaises(ConfigError) as ctx:
            _parse_action({"type": "state", "state_id": "po_zhan", "target": "SELF",
                           "duration": 3, "removable": True, "chance": 0.5,
                           "chance_floor": 0.6, "chance_cap": 0.4}, "$.state")
        self.assertIn("不能大于", str(ctx.exception))
        with self.assertRaises(ConfigError):
            _parse_action({"type": "state", "state_id": "po_zhan", "target": "SELF",
                           "duration": 3, "removable": True, "chance": 0.5,
                           "chance_cap": 1.5}, "$.state")

    def test_trigger_chance_floor_and_unknown_key(self) -> None:
        state = {"type": "state", "state_id": "po_zhan", "target": "SELF",
                 "duration": 3, "removable": True}
        probe = _probe([state])

        def config(**trigger):
            probe["triggers"][0].update(trigger)
            return {
                "max_rounds": 1,
                "skill_library": {"probe": probe},
                "teams": [
                    {"generals": [_general("甲", skills=["probe"])]},
                    {"generals": [_general("乙", speed=10)]},
                ],
            }

        parsed = parse_config(config(chance=0.2, chance_floor=0.3))
        slots = parsed.teams[0].generals[0].slot_skills()
        trigger = next(
            spec for _, spec in slots if spec.skill_id == "probe"
        ).triggers[0]
        self.assertEqual(trigger.chance_floor, 0.3)
        with self.assertRaises(ConfigError):
            parse_config(config(chance_ceil=0.3))


class NoBareChanceRollsTest(unittest.TestCase):
    def test_every_roll_uses_the_unified_resolver(self) -> None:
        # 回归护栏：任何判定点都不得再直接对裸 chance 掷骰。
        for module in (executor_module, builder_module):
            source = inspect.getsource(module)
            for pattern in (
                "random.chance(spec.chance)", "random.chance(spec.chance_all)",
                "random.chance(spec.iteration_chance)",
                "random.chance(branch.chance)", "random.chance(state.chance)",
            ):
                self.assertNotIn(pattern, source, module.__name__)


if __name__ == "__main__":
    unittest.main()
