# -*- coding:utf-8 -*-
"""多属性 scaling 的相加 / 相乘模式（v4.72，2026-11-30 用户口径）。

JSON 三种等价写法（``parse_attribute_scaling`` 统一解析，所有 scaling 字段通用）：

- 单对象 ``{"attribute","a","b","c"}`` → ``AttributeScaling``；
- 裸数组 ``[{...}, {...}]`` → ``ScalingGroup(combine="add")``（缺省相加，
  与 v4.61 起概率类数组的既有行为一致）；
- ``{"combine": "add"|"multiply", "factors": [{...}, {...}]}`` → 显式组合
  （``combine`` 省略时缺省 ``add``）。

口径（用户逐条确认）：每个 factor 仍是 ``((属性 + a) / b) × c``；差值类属性
保持 ``max(0, 自 − 敌)`` 特判；现有数组保持缺省相加；所有 scaling 字段都
支持；公式保持 ``原值 × 倍率 + 加成`` 再夹 cap / floor。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import (
    AttributeScaling,
    ConfigError,
    ScalingGroup,
    parse_attribute_scaling,
    parse_config,
)
from battle_arena.scaling import scaling_group_value
from sgs_v2.battle_core.events import EventType

INT_ = {"attribute": "INTELLIGENCE", "a": 0, "b": 200, "c": 1}      # 智力 200 → 1.0
DEF_ = {"attribute": "DEFENSE", "a": 100, "b": 300, "c": 1}         # 统率 200 → 1.0


def _general(name, *, intelligence=200, defense=200, speed=100, skills=None):
    general = {
        "name": name, "position": "COMMANDER", "troops": 10000,
        "attack": 100, "defense": defense, "speed": speed,
        "intelligence": intelligence,
    }
    if skills:
        general["carried_skills"] = list(skills)
    return general


def _battle(team_a, team_b, library=None):
    config = parse_config({
        "max_rounds": 1, "seed": 1, "skill_library": library or {},
        "teams": [{"generals": team_a}, {"generals": team_b}],
    })
    return build_battle(config, seed=1)


def _unit(battle, unit_id):
    return battle.context.get_unit(unit_id)


class ParserTests(unittest.TestCase):
    def test_three_forms_and_defaults(self) -> None:
        single = parse_attribute_scaling(INT_, "p")
        self.assertIsInstance(single, AttributeScaling)

        array = parse_attribute_scaling([INT_, DEF_], "p")
        self.assertIsInstance(array, ScalingGroup)
        self.assertEqual(array.combine, "add", "裸数组缺省相加")
        self.assertEqual(len(array.factors), 2)

        default = parse_attribute_scaling({"factors": [INT_, DEF_]}, "p")
        self.assertEqual(default.combine, "add", "combine 省略时缺省 add")

        multiply = parse_attribute_scaling(
            {"combine": "multiply", "factors": [INT_, DEF_]}, "p"
        )
        self.assertEqual(multiply.combine, "multiply")
        self.assertEqual(
            multiply.factors, (AttributeScaling("INTELLIGENCE", 0, 200, 1),
                               AttributeScaling("DEFENSE", 100, 300, 1))
        )

    def test_single_element_array_and_group_are_equivalent_to_single(self) -> None:
        for form in ([INT_], {"factors": [INT_]},
                     {"combine": "multiply", "factors": [INT_]}):
            with self.subTest(form=form):
                group = parse_attribute_scaling(form, "p")
                self.assertAlmostEqual(group.combine_factors([0.7]), 0.7)

    def test_idempotent_reparse(self) -> None:
        for parsed in (AttributeScaling("INTELLIGENCE", 0, 200, 1),
                       ScalingGroup(factors=(AttributeScaling("DEFENSE", 0, 200, 1),),
                                    combine="multiply")):
            with self.subTest(parsed=parsed):
                self.assertIs(parse_attribute_scaling(parsed, "p"), parsed)

    def test_rejections(self) -> None:
        cases = {
            "combine 非法": {"combine": "product", "factors": [INT_]},
            "factors 缺失": {"combine": "add"},
            "factors 为空": {"factors": []},
            "factors 非数组": {"factors": INT_},
            "裸数组为空": [],
            "组键与 factor 键混写": {"combine": "add", "factors": [INT_], "attribute": "SPEED"},
            "factor 内写 combine": {"attribute": "SPEED", "a": 0, "b": 1, "c": 1, "combine": "multiply"},
            "factor 内写 factors": {"attribute": "SPEED", "a": 0, "b": 1, "c": 1, "factors": [INT_]},
            "factors 内嵌套组": {"combine": "multiply", "factors": [{"factors": [INT_]}]},
            "factor 缺 a/b": {"factors": [{"attribute": "SPEED"}]},
            "factor b<=0": {"factors": [{"attribute": "SPEED", "a": 0, "b": 0, "c": 1}]},
        }
        for label, raw in cases.items():
            with self.subTest(case=label):
                with self.assertRaises(ConfigError):
                    parse_attribute_scaling(raw, "p")

    def test_group_rejects_bad_construction(self) -> None:
        with self.assertRaises(ValueError):
            ScalingGroup(factors=(AttributeScaling("SPEED", 0, 1, 1),), combine="x")
        with self.assertRaises(ValueError):
            ScalingGroup(factors=())


class EvaluateTests(unittest.TestCase):
    def test_add_and_multiply_values(self) -> None:
        battle = _battle([_general("甲")], [_general("乙")])
        jia = _unit(battle, "A1")
        add = parse_attribute_scaling([INT_, DEF_], "p")
        mul = parse_attribute_scaling({"combine": "multiply", "factors": [INT_, DEF_]}, "p")
        # 智力 200 → 1.0；统率 200 → (200+100)/300 = 1.0
        self.assertAlmostEqual(scaling_group_value(battle.context, jia, add), 2.0)
        self.assertAlmostEqual(scaling_group_value(battle.context, jia, mul), 1.0)
        # 换一组让两个 factor 不为 1：智力 100 → 0.5；统率 100 → 2/3。
        # v4.87 push 模型：直接改面板字段不触发存储重算（真实路径战斗期
        # 面板不变、属性变化走状态钩子）——测试改完字段手动重算。
        from battle_arena import attribute_store

        jia.defense = 100.0
        jia.intelligence = 100.0
        attribute_store.recompute_all(battle.context)
        self.assertAlmostEqual(scaling_group_value(battle.context, jia, add), 0.5 + 2 / 3)
        self.assertAlmostEqual(scaling_group_value(battle.context, jia, mul), 0.5 * 2 / 3)

    def test_none_and_tuple_inputs(self) -> None:
        battle = _battle([_general("甲")], [_general("乙")])
        jia = _unit(battle, "A1")
        self.assertEqual(scaling_group_value(battle.context, jia, None), 1.0)
        self.assertEqual(scaling_group_value(battle.context, jia, ()), 1.0)
        tup = (AttributeScaling("INTELLIGENCE", 0, 200, 1),
               AttributeScaling("DEFENSE", 100, 300, 1))
        self.assertAlmostEqual(scaling_group_value(battle.context, jia, tup), 2.0,
                               "裸 tuple 视为相加（兼容直接构造的调用）")

    def test_difference_factor_clamps_to_zero_and_kills_product(self) -> None:
        battle = _battle([_general("甲", speed=100)], [_general("乙", speed=400)])
        jia = _unit(battle, "A1")
        yi = _unit(battle, "B1")
        diff = parse_attribute_scaling(
            {"combine": "multiply", "factors": [
                {"attribute": "SPEED_DIFFERENCE", "a": 0, "b": 100, "c": 1},
                {"attribute": "INTELLIGENCE", "a": 0, "b": 200, "c": 1},
            ]}, "p"
        )

        def value_of(unit_, attribute_):
            if attribute_ == "SPEED_DIFFERENCE":
                return max(0.0, jia.speed - yi.speed)    # 100 − 400 → 0（用户口径：保持特判）
            return float(jia.intelligence)

        self.assertEqual(scaling_group_value(battle.context, jia, diff, value_of=value_of), 0.0,
                         "差值因子下限 0，相乘时整个乘积归零")


def _capture_state_rates(battle, state_id, skill_id):
    """在 STATE_APPLIED 回调里读在场实例的 rate（战斗结束清场后查不到）。"""
    rates = []

    def on_applied(event) -> None:
        payload = event.payload or {}
        if payload.get("state_id") != state_id or payload.get("source_skill_id") != skill_id:
            return
        for instance in battle.context.states.find(
            owner_id=event.target_id, state_id=state_id
        ):
            rates.append(float(getattr(instance.runtime_params, "rate", 0.0)))
            break

    battle.context.event_bus.subscribe(EventType.STATE_APPLIED, on_applied)
    return rates


class NonProbabilityFieldTests(unittest.TestCase):
    """非概率类字段（伤害率 / rate / 属性动作 / 偷取 / heal_by_damage）也支持多属性。"""

    def _hit_coefficients(self, skill, *, general=None):
        battle = _battle([general or _general("甲", skills=[skill])],
                         [_general("乙", intelligence=50, defense=50)])
        coefficients = []
        battle.context.event_bus.subscribe(
            EventType.DAMAGE_DEALT,
            lambda e: coefficients.append(float((e.payload or {}).get("coefficient", 0)))
            if (e.payload or {}).get("source_skill_id") == skill["id"] else None,
        )
        battle.run()
        return [c for c in coefficients if c is not None]

    def test_damage_scaling_accepts_group_multiply(self) -> None:
        # 智力 200 → 1.0；统率 200 → 1.0；相乘 = 1.0；相加 = 2.0
        mul = self._hit_coefficients({
            "id": "mul", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SINGLE_DETERMINISTIC_ENEMY",
            "damage": {"type": "STRATEGY", "coefficient": 0.5,
                       "scaling": {"combine": "multiply", "factors": [INT_, DEF_]}},
        })
        self.assertTrue(mul)
        for coefficient in mul:
            self.assertAlmostEqual(coefficient, 0.5, places=9)

        add = self._hit_coefficients({
            "id": "add", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SINGLE_DETERMINISTIC_ENEMY",
            "damage": {"type": "STRATEGY", "coefficient": 0.5,
                       "scaling": [INT_, DEF_]},
        })
        self.assertTrue(add)
        for coefficient in add:
            self.assertAlmostEqual(coefficient, 1.0, places=9, msg="裸数组相加：0.5 × 2")

    def test_state_rate_scaling_group(self) -> None:
        # 统率 200 → 1.0；智力 200 → 1.0 → rate = 0.3 × (1.0 × 1.0) = 0.3
        skill = {
            "id": "rate_grp", "type": "COMMAND", "target": "SELF",
            "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
                {"type": "state", "state_id": "arena_incoming_down",
                 "target": "SELF", "rate": 0.3, "duration": 2, "removable": True,
                 "rate_scaling": {"combine": "multiply", "factors": [INT_, DEF_]}},
            ]}],
        }
        battle = _battle([_general("甲", skills=[skill])], [_general("乙")])
        rates = _capture_state_rates(battle, "arena_incoming_down", "rate_grp")
        battle.run()
        self.assertEqual(len(rates), 1)
        self.assertAlmostEqual(rates[0], 0.3, places=9)

    def test_attribute_action_scaling_group_add(self) -> None:
        # 基础值口径：武力基础 100，因子 (100+0)/100 = 1.0 ×2 → +10 × 2 = 20
        skill = {
            "id": "attr_grp", "type": "COMMAND", "target": "SELF",
            "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
                {"type": "attribute", "target": "SELF", "attribute": "attack",
                 "mode": "flat", "amount": 10, "duration": 2, "removable": True,
                 "scaling": [{"attribute": "ATTACK", "a": 0, "b": 100, "c": 1},
                             {"attribute": "DEFENSE", "a": 100, "b": 300, "c": 1}]},
            ]}],
        }
        battle = _battle([_general("甲", skills=[skill])], [_general("乙")])
        deltas = []
        battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED,
            lambda e: deltas.extend(
                float(c.get("delta", 0))
                for c in ((e.payload or {}).get("attribute_changes") or {}).get("changes", [])
            ) if (e.payload or {}).get("source_skill_id") == "attr_grp" else None,
        )
        battle.run()
        self.assertEqual(len(deltas), 1)
        self.assertAlmostEqual(deltas[0], 20.0, delta=0.05)


class FormulaOrderTests(unittest.TestCase):
    """公式保持「原值 × 倍率 + 加成」再夹 cap / floor（用户口径第 6 条）。"""

    def test_trigger_chance_bonus_after_scaling_then_cap(self) -> None:
        # 智力 200 → 1.0；统率 200 → 1.0；相加 = 2.0 → 0.4 × 2.0 = 0.8；
        # 加成（进阶 0）后 cap 0.6 → 0.6
        skill = {
            "id": "trig", "type": "PASSIVE", "target": "SELF",
            "triggers": [{
                "event": "ROUND_START", "chance": 0.4,
                "chance_scaling": {"factors": [INT_, DEF_]},
                "chance_cap": 0.6,
                "actions": [{"type": "state", "state_id": "insight", "target": "SELF",
                             "duration": 1}],
            }],
        }
        battle = _battle([_general("甲", skills=[skill])], [_general("乙")])
        rolls = []
        original = battle.context.random.chance
        battle.context.random.chance = lambda p: (rolls.append(float(p)), True)[1]
        battle.run()
        self.assertIn(0.6, rolls, "先缩放再 cap：0.4×2.0=0.8 → cap 0.6")

    def test_state_rate_bonus_after_scaling_then_cap(self) -> None:
        # 相乘 = 1.0 → rate 0.3；arena 增减伤的 rate_bonus（进阶 0）在缩放后加；cap 0.25
        skill = {
            "id": "rate_order", "type": "COMMAND", "target": "SELF",
            "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
                {"type": "state", "state_id": "arena_incoming_down",
                 "target": "SELF", "rate": 0.3, "rate_cap": 0.25,
                 "duration": 2, "removable": True,
                 "rate_scaling": {"combine": "multiply", "factors": [INT_, DEF_]},
                 "rate_bonus": [{"source": "COLLECTION", "amount": 0.5}]},
            ]}],
        }
        battle = _battle([_general("甲", skills=[skill])], [_general("乙")])
        rates = _capture_state_rates(battle, "arena_incoming_down", "rate_order")
        # 典藏未开启：bonus 贡献 0 → rate 0.3 → cap 0.25
        battle.run()
        self.assertEqual(len(rates), 1)
        self.assertAlmostEqual(rates[0], 0.25, places=9,
                               msg="缩放后加 bonus（0），再 rate_cap 截到 0.25")

    def test_trigger_path_matches_chance_factor_sum(self) -> None:
        # 触发器路径与 chance_factor_sum 对同一声明结果一致（含差值特判口径）。
        from battle_arena.chance import chance_factor_sum
        from battle_arena.scaling import effective_unit_attribute_value

        skill = {
            "id": "trig_eq", "type": "PASSIVE", "target": "SELF",
            "triggers": [{
                "event": "ROUND_START", "chance": 1.0,
                "chance_scaling": {"combine": "multiply", "factors": [
                    {"attribute": "SPEED_DIFFERENCE", "a": 100, "b": 100, "c": 1},
                    {"attribute": "INTELLIGENCE", "a": 0, "b": 200, "c": 1},
                ]},
                "actions": [{"type": "state", "state_id": "insight", "target": "SELF",
                             "duration": 1}],
            }],
        }
        battle = _battle([_general("甲", speed=150, skills=[skill])], [_general("乙", speed=50)])
        jia, yi = _unit(battle, "A1"), _unit(battle, "B1")
        rolls = []
        original = battle.context.random.chance
        # chance 1.0 不掷骰：改记录触发器系统实际算出的倍率。
        battle.context.random.chance = lambda p: (rolls.append(float(p)), original(p))[1]
        triggers = battle.systems.skill_trigger_system
        binding = next(b for b in triggers._bindings if b.skill_id == "trig_eq")
        system = getattr(battle.systems, "attribute_system", None)
        # 触发器差值口径：owner 实时 − event_actor 实时（ROUND_START 无 event_actor → 0）
        # 甲速度 150：SPEED_DIFFERENCE = 150 → (150+100)/100 = 2.5；智力 200 → 1.0；相乘 2.5
        expected = chance_factor_sum(
            battle.context, jia,
            parse_attribute_scaling(skill["triggers"][0]["chance_scaling"], "p"),
            value_of=lambda u, a: max(0.0, effective_unit_attribute_value(
                battle.context, jia, "SPEED", system))
            if a == "SPEED_DIFFERENCE" else float(jia.intelligence),
        )
        self.assertAlmostEqual(expected, 2.5)
        # 直接触发该绑定（ROUND_START 无 event_actor → 差值 = owner 实时值）。
        chance = triggers._chance(binding, jia)
        self.assertAlmostEqual(chance, min(1.0, 2.5), msg="触发器路径与 chance_factor_sum 同口径")
        self.assertEqual(rolls, [], "chance 1.0 不掷骰")


class PierceExceptionTests(unittest.TestCase):
    def test_pierce_rejects_multi_attribute(self) -> None:
        # 唯一例外：引擎侧破阵按次概率是手写公式（只读单属性拍平字段）——
        # special_states 段里 pierce_on_damage 原语的 chance_scaling 只收单对象。
        special_states = {
            "pierce_multi": {
                "name": "破阵多属性坏例", "side": "buff",
                "effects": [{
                    "kind": "pierce_on_damage", "chance": 0.4,
                    "rate": 0.5,
                    "chance_scaling": [INT_, DEF_],
                }],
            },
        }
        skill = {
            "id": "pierce_multi_skill", "type": "PASSIVE", "target": "SELF",
            "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
                {"type": "state", "state_id": "pierce_multi", "target": "SELF",
                 "duration": 2, "removable": True},
            ]}],
        }
        with self.assertRaisesRegex(ConfigError, "只支持单个属性缩放"):
            parse_config({
                "max_rounds": 1, "skill_library": {skill["id"]: skill},
                "special_states": special_states,
                "teams": [{"generals": [_general("甲", skills=[skill])]},
                          {"generals": [_general("乙")]}],
            })

    def test_pierce_single_attribute_still_accepted(self) -> None:
        special_states = {
            "pierce_single": {
                "name": "破阵单属性", "side": "buff",
                "effects": [{
                    "kind": "pierce_on_damage", "chance": 0.4,
                    "rate": 0.5,
                    "chance_scaling": dict(INT_),
                }],
            },
        }
        skill = {
            "id": "pierce_single_skill", "type": "PASSIVE", "target": "SELF",
            "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
                {"type": "state", "state_id": "pierce_single", "target": "SELF",
                 "duration": 2, "removable": True},
            ]}],
        }
        config = parse_config({
            "max_rounds": 1, "skill_library": {skill["id"]: skill},
            "special_states": special_states,
            "teams": [{"generals": [_general("甲", skills=[skill])]},
                      {"generals": [_general("乙")]}],
        })
        build_battle(config, seed=1)   # 不报错


if __name__ == "__main__":
    unittest.main()
