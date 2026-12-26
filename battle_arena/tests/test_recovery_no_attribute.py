# -*- coding:utf-8 -*-
"""回复规则：attribute 可省略（v5.35 任务包 P4，契约 C8）。

用户口径（v5.35 计划 §1 逐字）：「不受属性影响的回复直接回复就好（比如
百战无怯的“恢复一定兵力（恢复率200%）”，括号中只声明了回复率但没说受
什么属性影响，那么就直接回复不计算属性），因为治疗公式是“最终回复=（
兵力回复+影响属性值）*回复系数*（1+进阶数量*0.02）”，没有影响属性值时
直接用兵力回复计算就好。」

代码改动（本包）：
- ``config._parse_recovery_spec``：写了 ``heal_coefficient`` 不再强制
  ``attribute``；省略 / null / 显式 ``"NONE"`` 都 → ``attribute_name = None``；
- ``action_executor._execute_recovery``：去掉 ``or "INTELLIGENCE"`` 兜底，
  属性缺省时影响属性值取 0（引擎 treatment_formula 的 source_attribute
  缺省就是 0）。

状态通道（first_aid / recuperation）的 ``attribute`` 本就可省
（``FirstAidStateParams.treatment_attribute`` 缺省 None，引擎
``_treatment_attribute_value`` 对 None 返回 0.0）——本文件一并锁定。

覆盖：
- 解析层：省略 / null / "NONE"（大小写不敏感）三种写法都得到
  ``attribute is None``；显式写属性（含别名 INT）行为不变；非法属性仍报错；
- 动作层：recovery 动作省略 attribute → 回复量 = CEIL(兵力回复 × 回复系数)，
  与施法者智力无关（智力 100 vs 800 回复量相同）；显式写 attribute 时
  回复量 = CEIL((兵力回复 + 智力) × 回复系数)（旧行为不变）；
- 状态层：first_aid 省略 attribute → 每次受击治疗 = CEIL(兵力回复 × 治疗率)
  （影响属性值 0）；显式 attribute 时含智力项（旧行为不变）。

测试只读随库数据文件作为参照，战斗配置全部内联，不读写用户数据。
"""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena.config import (  # noqa: E402
    ConfigError,
    _parse_recovery_spec,
    parse_config,
)
from battle_arena.builder import build_battle  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402
from sgs_v2.battle_core.treatment_formula import (  # noqa: E402
    TreatmentFormulaSystem,
)

SEED = 20261226

_FORMULA = TreatmentFormulaSystem()


def _troop_recovery(troops: int) -> int:
    return _FORMULA.troop_recovery(troops)


# ---------------------------------------------------------------------------
# 解析层
# ---------------------------------------------------------------------------

class ParseRecoverySpecTests(unittest.TestCase):
    """heal_coefficient 与 attribute 的组合写法。"""

    def test_omitted_attribute_parses_as_none(self) -> None:
        spec = _parse_recovery_spec({"heal_coefficient": 2.0}, "$.probe")
        self.assertIsNotNone(spec.heal_coefficient)
        self.assertEqual(spec.heal_coefficient, 2.0)
        self.assertIsNone(spec.attribute)

    def test_null_attribute_parses_as_none(self) -> None:
        spec = _parse_recovery_spec(
            {"heal_coefficient": 1.0, "attribute": None}, "$.probe"
        )
        self.assertIsNone(spec.attribute)

    def test_explicit_none_string_parses_as_none(self) -> None:
        for raw in ("NONE", "none", "None"):
            with self.subTest(attribute=raw):
                spec = _parse_recovery_spec(
                    {"heal_coefficient": 1.0, "attribute": raw}, "$.probe"
                )
                self.assertIsNone(spec.attribute)

    def test_explicit_attribute_unchanged(self) -> None:
        spec = _parse_recovery_spec(
            {"heal_coefficient": 1.0, "attribute": "INTELLIGENCE"}, "$.probe"
        )
        self.assertEqual(spec.attribute, "INTELLIGENCE")
        alias = _parse_recovery_spec(
            {"heal_coefficient": 1.0, "attribute": "INT"}, "$.probe"
        )
        self.assertEqual(alias.attribute, "INTELLIGENCE")

    def test_invalid_attribute_still_rejected(self) -> None:
        with self.assertRaises(ConfigError):
            _parse_recovery_spec(
                {"heal_coefficient": 1.0, "attribute": "FOO"}, "$.probe"
            )

    def test_fixed_amount_reentry_unchanged(self) -> None:
        spec = _parse_recovery_spec({"amount": 500}, "$.probe")
        self.assertIsNone(spec.heal_coefficient)
        self.assertIsNone(spec.attribute)
        self.assertEqual(spec.amount, 500)


# ---------------------------------------------------------------------------
# 动作层：recovery 动作（内联战斗）
# ---------------------------------------------------------------------------

# 阵型设计（保证回复量与任何伤害时序无关）：
# - 甲（速度 130）：治疗者，带受击触发的 recovery 动作（目标友军，
#   source_troops CASTER）——甲自身永不受击（乙被丙嘲讽），兵力恒 10000；
# - 丙（速度 90）：嘲讽探针——把乙的普攻全部引到丙身上（承受伤兵池）；
# - 乙（速度 120）：高攻普攻（attack 1500，每击约 3000+，足以覆盖治疗量）。
# 治疗量 = CEIL((兵力回复(10000) + 影响属性值) × 2.0)，影响属性值仅当
# 显式写 attribute 时非 0。
_HEAL_LIBRARY_BASE = {
    "probe_taunt": {
        "id": "probe_taunt",
        "name": "嘲讽探针",
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {
                "event": "PRE_BATTLE_SKILL",
                "chance": 1.0,
                "actions": [
                    {
                        "type": "state",
                        "state_id": "taunt",
                        "target": "FIXED_ALL_ENEMIES",
                        "duration": 99,
                        "removable": True,
                    }
                ],
            }
        ],
    },
}


def _heal_skill(attribute) -> dict:
    action = {
        "type": "recovery",
        "target": "SINGLE_RANDOM_ALLY",
        "source_troops": "CASTER",
        "heal_coefficient": 1.0,
    }
    if attribute is not None:
        action["attribute"] = attribute
    return {
        "id": "probe_heal_ally",
        "name": "受击治疗友军",
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {
                "event": "DAMAGE_RECEIVED",
                "chance": 1.0,
                "actions": [action],
            }
        ],
    }


def _battle(attribute, *, intelligence=100, rounds=2):
    library = dict(_HEAL_LIBRARY_BASE)
    # 治疗战法按写法注入（attribute 三态：省略 / null / "NONE" / 显式）。
    heal_skill = _heal_skill(attribute)
    library[heal_skill["id"]] = heal_skill
    healer = {
        "name": "甲",
        "position": "COMMANDER",
        "troops": 10000,
        "attack": 120,
        "defense": 200,
        "speed": 130,
        "intelligence": intelligence,
        "level": 50,
        "troop_type": "CAVALRY",
        "inherent_skill": "probe_heal_ally",
        "carried_skills": [],
    }
    tank = {
        "name": "丙",
        "position": "DEPUTY_1",
        "troops": 30000,
        "attack": 120,
        "defense": 200,
        "speed": 90,
        "intelligence": 100,
        "level": 50,
        "troop_type": "CAVALRY",
        "inherent_skill": "probe_taunt",
        "carried_skills": [],
    }
    attacker = {
        "name": "乙",
        "position": "COMMANDER",
        "troops": 10000,
        "attack": 2500,
        "defense": 200,
        "speed": 120,
        "intelligence": 100,
        "level": 50,
        "troop_type": "CAVALRY",
        "carried_skills": [],
    }
    config = parse_config(
        {
            "battle_id": "recovery-no-attribute-test",
            "max_rounds": rounds,
            "skill_library": library,
            "teams": [
                {"team_id": "A", "generals": [healer, tank]},
                {"team_id": "B", "generals": [attacker]},
            ],
        }
    )
    battle = build_battle(config, seed=SEED)
    heals: list[int] = []

    def on_recovered(event) -> None:
        payload = event.payload or {}
        if payload.get("source_skill_id") != "probe_heal_ally":
            return
        amount = int(payload.get("actual_recovery", 0) or 0)
        if amount > 0:
            heals.append(amount)

    battle.context.event_bus.subscribe(EventType.TROOPS_RECOVERED, on_recovered)
    return battle, heals


class RecoveryActionTests(unittest.TestCase):
    """recovery 动作：省略 / null / NONE 属性 → 纯兵力回复计算。"""

    # CEIL(兵力回复(10000) × 1.0)，影响属性值 = 0；两回合共 5 次触发
    # （首回合第一击时丙尚无伤兵池，回复 0 不出事件）。
    EXPECTED_NO_ATTRIBUTE = math.ceil(_troop_recovery(10000) * 1.0)
    HEAL_COUNT = 5

    def test_expected_amount_without_attribute(self) -> None:
        battle, heals = _battle(None)
        battle.run()
        self.assertEqual(heals, [self.EXPECTED_NO_ATTRIBUTE] * self.HEAL_COUNT)

    def test_amount_independent_of_intelligence(self) -> None:
        # 直接锁「不再兜底 INTELLIGENCE」：智力 100 与智力 800 的治疗量一致。
        battle_low, heals_low = _battle(None, intelligence=100)
        battle_low.run()
        battle_high, heals_high = _battle(None, intelligence=800)
        battle_high.run()
        self.assertEqual(
            heals_low, [self.EXPECTED_NO_ATTRIBUTE] * self.HEAL_COUNT
        )
        self.assertEqual(heals_low, heals_high)

    def test_null_and_none_same_as_omitted(self) -> None:
        for attribute in (None, "NONE"):
            with self.subTest(attribute=attribute):
                battle, heals = _battle(attribute)
                battle.run()
                self.assertEqual(heals, [self.EXPECTED_NO_ATTRIBUTE] * self.HEAL_COUNT)

    def test_explicit_attribute_keeps_intelligence(self) -> None:
        # 旧行为不变：显式写 attribute=INTELLIGENCE 时含智力项。
        battle_plain, heals_plain = _battle(None, intelligence=300)
        battle_plain.run()
        battle_int, heals_int = _battle("INTELLIGENCE", intelligence=300)
        battle_int.run()
        expected_int = math.ceil((_troop_recovery(10000) + 300) * 1.0)
        self.assertEqual(heals_plain, [self.EXPECTED_NO_ATTRIBUTE] * self.HEAL_COUNT)
        self.assertEqual(heals_int, [expected_int] * self.HEAL_COUNT)
        self.assertNotEqual(heals_plain, heals_int)


class FirstAidStateTests(unittest.TestCase):
    """状态通道：first_aid 省略 attribute → 治疗量不含智力项。"""

    def _first_aid_battle(self, attribute, *, intelligence=100):
        action = {
            "type": "state",
            "state_id": "first_aid",
            "target": "SELF",
            "heal_coefficient": 0.3,
            "duration": 99,
        }
        if attribute is not None:
            action["attribute"] = attribute
        library = {
            "probe_first_aid": {
                "id": "probe_first_aid",
                "name": "急救探针",
                "type": "PASSIVE",
                "target": "SELF",
                "triggers": [
                    {
                        "event": "PRE_BATTLE_SKILL",
                        "chance": 1.0,
                        "actions": [action],
                    }
                ],
            },
            "probe_hit_small": {
                "id": "probe_hit_small",
                "name": "探针轻击",
                "type": "ACTIVE",
                "activation_chance": 1.0,
                "target": "FIXED_ALL_ENEMIES",
                "damage": {"type": "WEAPON", "coefficient": 2.0},
            },
        }
        holder = {
            "name": "甲",
            "position": "COMMANDER",
            "troops": 10000,
            "attack": 120,
            "defense": 200,
            "speed": 130,
            "intelligence": intelligence,
            "level": 50,
            "troop_type": "CAVALRY",
            "inherent_skill": "probe_first_aid",
            "carried_skills": [],
        }
        attacker = {
            "name": "乙",
            "position": "COMMANDER",
            "troops": 10000,
            "attack": 400,
            "defense": 200,
            "speed": 120,
            "intelligence": 100,
            "level": 50,
            "troop_type": "CAVALRY",
            "inherent_skill": "probe_hit_small",
            "carried_skills": [],
        }
        battle = build_battle(
            parse_config(
                {
                    "battle_id": "first-aid-no-attribute-test",
                    "max_rounds": 2,
                    "skill_library": library,
                    "teams": [
                        {"team_id": "A", "generals": [holder]},
                        {"team_id": "B", "generals": [attacker]},
                    ],
                }
            ),
            seed=SEED,
        )
        heals: list[int] = []

        def on_recovered(event) -> None:
            payload = event.payload or {}
            if payload.get("source_state_id") != "first_aid":
                return
            amount = int(payload.get("actual_recovery", 0) or 0)
            if amount > 0:
                heals.append(amount)

        battle.context.event_bus.subscribe(
            EventType.TROOPS_RECOVERED, on_recovered
        )
        return battle, heals

    def test_first_aid_without_attribute(self) -> None:
        # 战前施加时冻结兵力 10000：CEIL(兵力回复(10000) × 0.3)，智力项 0。
        expected = math.ceil(_troop_recovery(10000) * 0.3)
        battle, heals = self._first_aid_battle(None)
        battle.run()
        self.assertTrue(heals, "受击后急救应回血")
        for amount in heals:
            self.assertEqual(amount, expected)

    def test_first_aid_amount_independent_of_intelligence(self) -> None:
        expected = math.ceil(_troop_recovery(10000) * 0.3)
        battle_low, heals_low = self._first_aid_battle(None, intelligence=100)
        battle_low.run()
        battle_high, heals_high = self._first_aid_battle(
            None, intelligence=800
        )
        battle_high.run()
        self.assertTrue(heals_low)
        self.assertEqual(heals_low, heals_high)
        for amount in heals_low:
            self.assertEqual(amount, expected)

    def test_first_aid_with_attribute_keeps_intelligence(self) -> None:
        battle, heals = self._first_aid_battle("INTELLIGENCE", intelligence=200)
        battle.run()
        self.assertTrue(heals)
        expected = math.ceil((_troop_recovery(10000) + 200) * 0.3)
        self.assertEqual(heals[0], expected)


if __name__ == "__main__":
    unittest.main()
