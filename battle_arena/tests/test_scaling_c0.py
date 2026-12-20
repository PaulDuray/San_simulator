# -*- coding: utf-8 -*-
"""scaling c=0 语义（任务包 1，2026-12-20 用户裁决）。

裁决：``c=0`` 时 scaling 不生效——不缩放直接读原始值（该项倍率按恒等
1.0 处理，与 0.0 语义完全不同，multiply 组里尤其如此）；其余情况按原
规则（倍率 = ``((属性 + a) / b) × c``，下限 0）。解析层放行 ``c=0``
（此前 ``__post_init__`` / ``_parse_scaling_factor`` 双双拒绝，导致用户
手改的姜维 data 条目全量测试红）。

覆盖四条求值漏斗 + 数据入口：
- ``scaling.scaling_group_value``：单 factor / add 组 / multiply 组 /
  鸭子类型，c=0 项一律按 1.0 合成；
- ``special_states.inline_scaling_factor``：特殊状态 rate 冻结（施加时）；
- ``sgs_v2...stage11_state_runtime.Stage11StateRuntime._pierce_chance``：
  破阵按次概率（判定时实时，不再把 0 强转成 1 后参与缩放）；
- ``data/skills.json`` 姜维「义胆雄心」真实条目：能被 load_catalog 加载，
  主将 / 非主将各跑通一场真实战斗。
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import build_battle  # noqa: E402
from battle_arena.config import (  # noqa: E402
    AttributeScaling,
    ScalingGroup,
    parse_attribute_scaling,
    parse_config,
)
from battle_arena.report import render_report  # noqa: E402
from battle_arena.scaling import scaling_group_value  # noqa: E402
from battle_arena.special_states import inline_scaling_factor  # noqa: E402
from battle_arena.web_data import build_battle_config, load_catalog  # noqa: E402
from sgs_v2.battle_core.stage11_state_runtime import (  # noqa: E402
    Stage11StateRuntime,
)

SKILL_ID = "yi_dan_xiong_xin"

# 探针共同口径：智力 2400、b=10000 → c=1 时倍率 0.24。
_INTEL = 2400.0
_B = 10000.0
_BASE_CHANCE = 0.5
_SCALED_CHANCE = _BASE_CHANCE * _INTEL / _B      # 0.12
_BASE_RATE = 0.3
_SCALED_RATE = _BASE_RATE * _INTEL / _B          # 0.072


def _c0_scaling(c: float) -> dict:
    return {"attribute": "INTELLIGENCE", "a": 0, "b": _B, "c": c}


def _g(name, position="COMMANDER", **extra):
    base = {"name": name, "position": position, "troops": 20000,
            "attack": 150, "defense": 200, "speed": 100,
            "intelligence": _INTEL, "troop_type": "SPEAR"}
    base.update(extra)
    return base


def _probe_skill(c: float) -> dict:
    """探针被动：chance_scaling 与 rate_scaling 同带 c。

    命中时对自身施加 arena_outgoing_up（幅度 0.3）。
    """

    return {
        "name": "c0探针", "type": "PASSIVE", "target": "SELF",
        "triggers": [{
            "event": "ACTION_START_SKILLS", "chance": _BASE_CHANCE,
            "chance_scaling": _c0_scaling(c),
            "actions": [{
                "type": "state", "state_id": "arena_outgoing_up",
                "target": "SELF", "rate": _BASE_RATE,
                "rate_scaling": _c0_scaling(c),
                "duration": 1, "removable": True,
            }],
        }],
    }


def _probe_config_raw(c: float) -> dict:
    return {
        "max_rounds": 1, "seed": 5,
        "skill_library": {"c0_probe": _probe_skill(c)},
        "teams": [
            {"generals": [_g("甲", inherent_skill="c0_probe")]},
            {"generals": [_g("乙", speed=60)]},
        ],
    }


def _probe_battle(c: float):
    return build_battle(parse_config(_probe_config_raw(c)), seed=5)


def _applied_params(battle, state_id: str) -> list[dict]:
    return [
        event.payload
        for event in battle.context.event_bus.history
        if event.event_type.name == "STATE_APPLIED"
        and (event.payload or {}).get("state_id") == state_id
    ]


class ScalingGroupValueUnitTests(unittest.TestCase):
    """c=0 的 factor 在求值入口一律按恒等 1.0 合成。"""

    VALUE = 3000.0

    @staticmethod
    def _value_of(unit, attribute) -> float:
        return 3000.0

    def test_single_c0_is_identity(self) -> None:
        s = AttributeScaling(attribute="INTELLIGENCE", a=0, b=1, c=0)
        self.assertEqual(
            scaling_group_value(None, None, s, value_of=self._value_of),
            1.0,
        )

    def test_single_c0_with_default_value_of(self) -> None:
        # 缺省取值口径（实时属性）下同样恒等；c=0 不读属性也不缩放。
        unit = SimpleNamespace(intelligence=self.VALUE)
        s = AttributeScaling(attribute="INTELLIGENCE", a=0, b=1, c=0)
        self.assertEqual(scaling_group_value(None, unit, s), 1.0)

    def test_add_group_c0_disabled_contributes_one(self) -> None:
        disabled = AttributeScaling(attribute="INTELLIGENCE", a=0, b=1, c=0)
        active = AttributeScaling(attribute="INTELLIGENCE", a=0, b=1000, c=1)
        group = ScalingGroup(factors=(disabled, active), combine="add")
        # disabled 项贡献 1（而非 0）→ 组值 = 1 + 3 = 4。
        self.assertAlmostEqual(
            scaling_group_value(None, None, group, value_of=self._value_of),
            4.0,
        )

    def test_multiply_group_c0_disabled_is_not_zero(self) -> None:
        disabled = AttributeScaling(attribute="INTELLIGENCE", a=0, b=1, c=0)
        active = AttributeScaling(attribute="INTELLIGENCE", a=0, b=1000, c=1)
        group = ScalingGroup(factors=(disabled, active), combine="multiply")
        # multiply 组里 disabled = 1.0（≠ 0.0）→ 组值 = 活跃项 3.0。
        self.assertAlmostEqual(
            scaling_group_value(None, None, group, value_of=self._value_of),
            3.0,
        )

    def test_bare_tuple_with_c0(self) -> None:
        disabled = AttributeScaling(attribute="INTELLIGENCE", a=0, b=1, c=0)
        self.assertAlmostEqual(
            scaling_group_value(None, None, (disabled,), value_of=self._value_of),
            1.0,
        )

    def test_duck_typed_factor_c0(self) -> None:
        class DuckFactor:
            attribute = "INTELLIGENCE"

            def __init__(self, c: float) -> None:
                self.c = c

            def factor(self, value: float) -> float:
                return value

        self.assertEqual(
            scaling_group_value(
                None, None, DuckFactor(c=0), value_of=self._value_of
            ),
            1.0,
        )
        self.assertAlmostEqual(
            scaling_group_value(
                None, None, DuckFactor(c=1), value_of=self._value_of
            ),
            self.VALUE,
        )

    def test_factor_math_itself_unchanged(self) -> None:
        # factor() 公式保持 ((属性 + a) / b) × c 原样；「c=0 = 不生效」的
        # 语义只在求值入口（scaling_group_value / 内联路径）解释。
        s = AttributeScaling(attribute="INTELLIGENCE", a=0, b=50, c=0)
        self.assertEqual(s.factor(100), 0.0)


class ParseTests(unittest.TestCase):
    """解析层放行 c=0。"""

    def test_parse_scaling_factor_allows_c0(self) -> None:
        s = parse_attribute_scaling(
            {"attribute": "INTELLIGENCE", "a": 0, "b": 50, "c": 0},
            "$.scaling",
        )
        self.assertIsInstance(s, AttributeScaling)
        self.assertEqual(s.c, 0.0)

    def test_parse_scaling_group_allows_c0_factor(self) -> None:
        group = parse_attribute_scaling(
            {"combine": "multiply", "factors": [
                {"attribute": "INTELLIGENCE", "a": 0, "b": 50, "c": 0},
                {"attribute": "ATTACK", "a": 0, "b": 50, "c": 1},
            ]},
            "$.scaling",
        )
        self.assertIsInstance(group, ScalingGroup)
        self.assertEqual(group.factors[0].c, 0.0)

    def test_probe_config_with_c0_scaling_loads(self) -> None:
        # 行为探针的完整配置（chance_scaling / rate_scaling 均带 c:0）
        # 能被 parse_config 加载——姜维 data 条目此前的死因。
        config = parse_config(_probe_config_raw(c=0))
        self.assertIsNotNone(config)


class InlineScalingTests(unittest.TestCase):
    """不走 scaling.py 的两条内联路径：c=0 → 倍率 1.0。"""

    def test_inline_scaling_factor_c0_returns_one(self) -> None:
        self.assertIsNone(inline_scaling_factor(None, 0, _B, 1, {}))
        self.assertEqual(
            inline_scaling_factor(
                "INTELLIGENCE", 0, _B, 0, {"INTELLIGENCE": _INTEL}
            ),
            1.0,
        )
        self.assertAlmostEqual(
            inline_scaling_factor(
                "INTELLIGENCE", 0, _B, 1, {"INTELLIGENCE": _INTEL}
            ),
            _INTEL / _B,
        )

    def test_pierce_chance_c0_no_scaling(self) -> None:
        def effect(c: float | None) -> SimpleNamespace:
            fields = {
                "chance": _BASE_CHANCE,
                "chance_scaling_attribute": "ATTACK",
                "chance_scaling_a": 0,
                "chance_scaling_b": _B,
                "chance_floor": None,
                "chance_cap": None,
            }
            if c is not None:
                fields["chance_scaling_c"] = c
            return SimpleNamespace(**fields)

        context = SimpleNamespace(
            units={"u1": SimpleNamespace(attack=_INTEL)}, metadata={},
        )
        # c=0：不缩放直接读原值（不再把 0 强转成 1 后参与缩放）。
        self.assertAlmostEqual(
            Stage11StateRuntime._pierce_chance(context, "u1", effect(0)),
            _BASE_CHANCE,
            places=9,
        )
        # 对照 c=1：0.5 × 2400/10000 = 0.12。
        self.assertAlmostEqual(
            Stage11StateRuntime._pierce_chance(context, "u1", effect(1)),
            _SCALED_CHANCE,
            places=9,
        )
        # c 字段缺省（鸭子类型）：按 1 处理，行为不变。
        self.assertAlmostEqual(
            Stage11StateRuntime._pierce_chance(context, "u1", effect(None)),
            _SCALED_CHANCE,
            places=9,
        )


class ProbeBehaviorTests(unittest.TestCase):
    """真实战斗：c=0 探针概率恒 0.5、幅度恒 0.3；c=1 对照随属性缩放。"""

    @staticmethod
    def _run_forced(c: float):
        """跑一场探针战斗；掷骰全部记录并强制成功（观察掷骰值本身）。"""

        battle = _probe_battle(c=c)
        rolls: list[float] = []
        battle.context.random.chance = (
            lambda p: rolls.append(float(p)) or True
        )
        battle.run()
        return battle, rolls

    def test_chance_roll_constant_with_c0(self) -> None:
        _, rolls = self._run_forced(c=0)
        self.assertTrue(rolls, "探针应掷骰")
        self.assertTrue(
            any(abs(value - _BASE_CHANCE) < 1e-9 for value in rolls),
            f"c=0 掷骰值应恒为基准 {_BASE_CHANCE}：{rolls}",
        )
        self.assertFalse(
            any(abs(value - _SCALED_CHANCE) < 1e-6 for value in rolls),
            f"c=0 不得出现缩放值 {_SCALED_CHANCE}：{rolls}",
        )

    def test_chance_roll_scales_with_c1_control(self) -> None:
        _, rolls = self._run_forced(c=1)
        self.assertTrue(
            any(abs(value - _SCALED_CHANCE) < 1e-6 for value in rolls),
            f"c=1 对照应出现缩放值 {_SCALED_CHANCE}：{rolls}",
        )

    def test_rate_constant_with_c0_and_c1_control(self) -> None:
        battle, rolls = self._run_forced(c=0)
        self.assertTrue(
            any(abs(value - _BASE_CHANCE) < 1e-9 for value in rolls),
            f"c=0 掷骰值应恒为基准 {_BASE_CHANCE}：{rolls}",
        )
        payloads = _applied_params(battle, "arena_outgoing_up")
        self.assertTrue(payloads, "探针应施加 arena_outgoing_up")
        for payload in payloads:
            self.assertAlmostEqual(
                float(payload["runtime_params"]["rate"]), _BASE_RATE,
                places=9, msg="c=0 幅度应恒为 0.3",
            )
        battle1, _ = self._run_forced(c=1)
        payloads1 = _applied_params(battle1, "arena_outgoing_up")
        self.assertTrue(payloads1)
        for payload in payloads1:
            self.assertAlmostEqual(
                float(payload["runtime_params"]["rate"]), _SCALED_RATE,
                places=9, msg=f"c=1 对照幅度应缩放为 {_SCALED_RATE}",
            )


class SpecialStateInlineTests(unittest.TestCase):
    """特殊状态内联 rate_scaling_* 的 c=0：施加时冻结幅度恒等。"""

    @staticmethod
    def _special_states(c: float) -> dict:
        return {
            "c0_probe_up": {
                "name": "c0探针增伤", "side": "buff",
                "effects": [{
                    "kind": "damage_dealt_up", "rate": _BASE_RATE,
                    "damage_type": "WEAPON",
                    "rate_scaling_attribute": "INTELLIGENCE",
                    "rate_scaling_a": 0,
                    "rate_scaling_b": _B,
                    "rate_scaling_c": c,
                }],
            },
        }

    def _battle(self, c: float):
        skill = {
            "name": "特殊状态探针", "type": "PASSIVE", "target": "SELF",
            "triggers": [{
                "event": "PRE_BATTLE_SKILL", "chance": 1.0,
                "actions": [{
                    "type": "state", "state_id": "c0_probe_up",
                    "target": "SELF",
                }],
            }],
        }
        config = parse_config({
            "max_rounds": 1, "seed": 5,
            "special_states": self._special_states(c),
            "skill_library": {"c0_probe": skill},
            "teams": [
                {"generals": [_g("甲", inherent_skill="c0_probe")]},
                {"generals": [_g("乙", speed=60)]},
            ],
        })
        return build_battle(config, seed=5)

    def test_rate_frozen_constant_with_c0(self) -> None:
        battle = self._battle(c=0)
        battle.run()
        payloads = _applied_params(battle, "c0_probe_up")
        self.assertTrue(payloads)
        effects = payloads[0]["runtime_params"]["special_effects"]
        self.assertAlmostEqual(float(effects[0]["rate"]), _BASE_RATE, places=9)

    def test_rate_frozen_scales_with_c1_control(self) -> None:
        battle = self._battle(c=1)
        battle.run()
        payloads = _applied_params(battle, "c0_probe_up")
        self.assertTrue(payloads)
        effects = payloads[0]["runtime_params"]["special_effects"]
        self.assertAlmostEqual(
            float(effects[0]["rate"]), _SCALED_RATE, places=9,
        )


class JiangWeiYiDanXiongXinTests(unittest.TestCase):
    """姜维「义胆雄心」真实条目（用户手改 c:0 样式）：加载 + 真实战斗。"""

    @classmethod
    def setUpClass(cls) -> None:
        # c:0 被解析层拒绝时这里直接 ConfigError——本包的前置修复点。
        cls.catalog = load_catalog(force=True)
        cls.raw_entry = json.loads(
            (ROOT / "data" / "skills.json").read_text(encoding="utf-8")
        )["skill_library"][SKILL_ID]

    def test_catalog_loads_yi_dan_xiong_xin(self) -> None:
        skill = self.catalog.skills_by_id[SKILL_ID]
        self.assertEqual(skill["name"], "义胆雄心")
        self.assertEqual(skill["type"], "PASSIVE")

    def test_data_entry_c0_shape(self) -> None:
        # 用户手改样式：两个触发器基线 scaling 均 c=0（不缩放）；
        # 偶数回合触发器主将 override 与基线 684 一致、只切 c=1。
        odd, even = self.raw_entry["triggers"]
        attack_scaling = odd["actions"][0]["actions"][1]["scaling"]
        intel_scaling = even["actions"][0]["actions"][1]["scaling"]
        self.assertEqual(
            (attack_scaling["attribute"], attack_scaling["a"],
             attack_scaling["b"], attack_scaling["c"]),
            ("ATTACK", 555, 555, 0),
        )
        self.assertEqual(
            (intel_scaling["attribute"], intel_scaling["a"],
             intel_scaling["b"], intel_scaling["c"]),
            ("INTELLIGENCE", 684, 684, 0),
        )
        override = (
            even["actions"][0]["branches"][0]["overrides"]["2"]["scaling"]
        )
        self.assertEqual(
            (override["attribute"], override["a"], override["b"],
             override["c"]),
            ("INTELLIGENCE", 684, 684, 1),
        )

    @staticmethod
    def _jiang_wei_selection() -> dict:
        return {"uid": "jiang_wei", "troops": 10000,
                "carried_skill_uids": []}

    def _battle(self, *, commander: bool):
        if commander:
            team_a = {"generals": [self._jiang_wei_selection()]}
        else:
            team_a = {"generals": [
                {"uid": "jia_xu", "troops": 10000,
                 "carried_skill_uids": []},
                self._jiang_wei_selection(),
            ]}
        request = {
            "seed": 11, "max_rounds": 2, "max_command_cost": 99,
            "teams": [
                team_a,
                {"generals": [self._jiang_wei_selection()]},
            ],
        }
        config, _ = build_battle_config(request, catalog=self.catalog)
        return build_battle(parse_config(config), seed=11)

    def test_commander_battle_runs_and_reports(self) -> None:
        battle = self._battle(commander=True)
        battle.run()
        text = render_report(battle.context, battle.scheduler.records)
        self.assertIn("义胆雄心", text)

    def test_deputy_battle_runs_and_reports(self) -> None:
        battle = self._battle(commander=False)
        battle.run()
        text = render_report(battle.context, battle.scheduler.records)
        self.assertIn("义胆雄心", text)


if __name__ == "__main__":
    unittest.main()
