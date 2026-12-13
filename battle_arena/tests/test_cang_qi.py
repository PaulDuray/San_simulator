# -*- coding:utf-8 -*-
"""藏器待时完整实现：藏器（普攻降伤）→ 第 3 回合行动开始转化为择时。

- 藏器：受到普通攻击伤害降低 20%（受统率、施加时冻结；仅普攻来源生效）；
- 转化：持有者第 3 回合行动开始时移除藏器并施加择时（效果按当前属性重新冻结）；
- 择时：自带主动战法发动率 +8%（受武力、施加时冻结）+
  造成伤害时 30%（受武力、判定时实时）附带 20% 破阵（按次掷骰）。
"""

from __future__ import annotations

import json
import unittest

from battle_arena import build_battle
from battle_arena.config import StateSpec, parse_config
from battle_arena.activation_rules import effective_activation_chance
from battle_arena.custom_skills import build_apply_state_effect
from sgs_v2.battle_core.damage_system import DamageRequest
from sgs_v2.battle_core.enums import DamageSourceType, DamageType
from sgs_v2.battle_core.events import EventType
from sgs_v2.battle_core.skill_runtime import SkillSlot
from sgs_v2.battle_core.skill_definition import SkillType

DATA_SKILLS = r"F:\game\san simulator\battle_arena\data\skills.json"


def _general(name, *, troops=100000, position="COMMANDER",
             speed=100, inherent=None, skills=None, attack=300,
             defense=300):
    general = {
        "name": name,
        "position": position,
        "troops": troops,
        "attack": attack,
        "defense": defense,
        "speed": speed,
        "intelligence": 200,
        "star": 3,
        "advancement": 0,
    }
    if inherent:
        general["inherent_skill"] = inherent
    if skills:
        general["carried_skills"] = skills
    return general


def _collect(battle, event_type):
    events: list = []
    battle.context.event_bus.subscribe(event_type, events.append)
    return events


def _unit_id(battle, name):
    return next(
        u.unit_id for u in battle.context.units.values() if u.name == name
    )


def _apply_directly(battle, state_id, owner_id, source_id):
    # 模拟 _execute_state 的真实施加路径：按施加者属性冻结内联缩放幅度。
    from battle_arena.special_states import (
        get_special_state_def,
        special_state_scaling_attributes,
    )

    spec = StateSpec(state_id=state_id, expires_round=99,
                     stack_mode="refresh", removable=False)
    defn = get_special_state_def(state_id)
    attribute_values = None
    if defn is not None:
        attrs = special_state_scaling_attributes(defn)
        if attrs:
            holder = battle.context.units[owner_id]
            attribute_values = {
                attr: float(getattr(holder, attr.lower(), 0.0) or 0.0)
                for attr in attrs
            }
    effect = build_apply_state_effect(
        spec, owner_id=owner_id, source_id=source_id, source_skill_id="probe",
        attribute_values=attribute_values,
    )
    return battle.systems.effect_executor.execute(battle.context, effect)


def _load_doc():
    with open(DATA_SKILLS, encoding="utf-8") as fh:
        return json.load(fh)


class CangQiReceivedDownTests(unittest.TestCase):
    """藏器：仅对普攻来源的伤害产生 INCOMING_REDUCTION 贡献。"""

    def test_normal_attack_only_reduction(self) -> None:
        doc = _load_doc()
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [_general("甲", speed=300)]},
                {"generals": [_general("敌1", speed=90)]},
            ],
            "skill_library": {},
            "special_states": doc["special_states"],
        }
        battle = build_battle(parse_config(config), seed=5)
        holder = _unit_id(battle, "敌1")
        source = _unit_id(battle, "甲")
        _apply_directly(battle, "cang_qi", holder, source)

        def collect(source_type):
            request = DamageRequest(
                source_id=source,
                target_id=holder,
                damage_type=DamageType.WEAPON,
                source_type=source_type,
            )
            collection = battle.systems.damage_rule_provider.collect(
                battle.context, request
            )
            return [
                float(item.operand)
                for item in collection.modifier_contributions
                if "special_taken_down" in (item.order_key or "")
            ]

        normal_operands = collect(DamageSourceType.NORMAL_ATTACK)
        skill_operands = collect(DamageSourceType.SKILL)
        self.assertEqual(len(normal_operands), 1, "普攻应有降伤贡献")
        # 20% × 统率缩放（库内真实系数 DEFENSE 293/293；v4.97 修正——
        # 旧期望值写的是早期占位 322/583，与真实数据不符）。
        expected_rate = 0.20 * ((300 + 293) / 293)
        self.assertAlmostEqual(
            normal_operands[0], 1.0 - expected_rate, delta=0.001,
            msg="降伤幅度 = 20% × 统率缩放（施加时冻结）",
        )
        self.assertEqual(
            skill_operands, [], "战法伤害不受藏器普攻降伤影响",
        )


class CangQiConversionTests(unittest.TestCase):
    """藏器在第 3 回合持有者行动开始时转化为择时。"""

    def _battle(self):
        doc = _load_doc()
        config = {
            "max_rounds": 3,
            "teams": [
                {"generals": [
                    _general("sp曹操", speed=300,
                             inherent="cang_qi_dai_shi"),
                ]},
                {"generals": [_general("敌1", speed=90)]},
            ],
            "skill_library": {
                "cang_qi_dai_shi": doc["skill_library"]["cang_qi_dai_shi"],
            },
            "special_states": doc["special_states"],
        }
        return build_battle(parse_config(config), seed=5)

    def test_converts_at_round3_action_start(self) -> None:
        battle = self._battle()
        applied = _collect(battle, EventType.STATE_APPLIED)
        removed = _collect(battle, EventType.STATE_REMOVED)
        battle.run()
        holder = _unit_id(battle, "sp曹操")
        ze_shi = [
            e for e in applied
            if e.target_id == holder
            and e.payload.get("state_id") == "ze_shi"
        ]
        cang_qi_removed = [
            e for e in removed
            if e.target_id == holder
            and e.payload.get("state_id") == "cang_qi"
        ]
        self.assertTrue(ze_shi, "第 3 回合行动开始应施加择时")
        self.assertTrue(cang_qi_removed, "转化后藏器应被移除")
        # 择时效果按转化时（第 3 回合）属性冻结：发动率 8% × 武力缩放。
        params = ze_shi[0].payload.get("runtime_params") or {}
        effects = params.get("special_effects") or []
        rates = [
            effect.get("rate")
            for effect in effects
            if effect.get("kind") == "activation_rate_up"
        ]
        self.assertEqual(len(rates), 1, "择时应有且仅有一条发动率效果")
        self.assertGreater(
            rates[0], 0.08, "发动率幅度应经武力缩放（真实系数 385/385 因子 > 1）"
        )

    def test_no_conversion_before_round3(self) -> None:
        battle = self._battle()
        applied = _collect(battle, EventType.STATE_APPLIED)
        # 只跑前两回合：手动推进不够精细，改用短战斗断言第 2 回合结束时
        # 尚无择时。
        battle.context.current_round = 1
        # 直接用转化钩子单测：round 1/2 不转化。
        holder = _unit_id(battle, "sp曹操")
        _apply_directly(battle, "cang_qi", holder, holder)
        trigger_system = battle.systems.skill_trigger_system
        actor = battle.context.units[holder]
        for round_no in (1, 2):
            battle.context.current_round = round_no
            trigger_system._convert_special_states(battle.context, actor)
            self.assertFalse(
                battle.context.states.find(owner_id=holder, state_id="ze_shi"),
                f"第 {round_no} 回合不应转化",
            )
        battle.context.current_round = 3
        trigger_system._convert_special_states(battle.context, actor)
        self.assertTrue(
            battle.context.states.find(owner_id=holder, state_id="ze_shi"),
            "第 3 回合行动开始应转化为择时",
        )
        self.assertFalse(
            battle.context.states.find(owner_id=holder, state_id="cang_qi"),
            "转化后藏器应被移除",
        )


class ZeShiActivationRateTests(unittest.TestCase):
    """择时：自带（INHERENT）主动战法发动率 +8%×武力缩放。"""

    def _battle(self):
        doc = _load_doc()
        active = {
            "id": "inherent_active", "type": "ACTIVE", "activation_chance": 0.5,
            "target": "SINGLE_RANDOM_ENEMY",
            "damages": [{"damage_type": "WEAPON", "coefficient": 0.05}],
        }
        carried_active = {
            "id": "carried_active", "type": "ACTIVE", "activation_chance": 0.5,
            "target": "SINGLE_RANDOM_ENEMY",
            "damages": [{"damage_type": "WEAPON", "coefficient": 0.05}],
        }
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [
                    _general("sp曹操", speed=300, inherent=active,
                             skills=[carried_active]),
                ]},
                {"generals": [_general("敌1", speed=90)]},
            ],
            "skill_library": {},
            "special_states": doc["special_states"],
        }
        return build_battle(parse_config(config), seed=5)

    def test_inherent_only_boost(self) -> None:
        battle = self._battle()
        holder = _unit_id(battle, "sp曹操")
        actor = battle.context.units[holder]
        _apply_directly(battle, "ze_shi", holder, holder)

        def rate_for(skill_id, slot):
            runtime = next(
                item for item in battle.context.skill_runtimes.values()
                if item.definition.skill_id == skill_id
                and item.owner_id == holder
            )
            return effective_activation_chance(
                battle.context, battle.systems, runtime
            )

        inherent_rate = rate_for("inherent_active", SkillSlot.INHERENT)
        carried_rate = rate_for("carried_active", SkillSlot.LEARNED_1)
        # 0.5 + max(0.18, 8% × 武力缩放)——v4.97 效果级 rate_floor 生效：
        # 择时 rate_floor=0.18，attack=300 时缩放值 0.08×((300+385)/385)≈0.142
        # 低于下限，被抬回 0.18（2026-12-13 用户裁决"四键修正为生效"）。
        expected = 0.5 + max(0.18, 0.08 * ((300 + 385) / 385))
        self.assertAlmostEqual(
            inherent_rate, expected, delta=0.001,
            msg="自带主动战法发动率应 +8%×武力缩放",
        )
        self.assertAlmostEqual(
            carried_rate, 0.5, delta=0.001,
            msg="携带战法不受择时发动率提升影响",
        )


class ZeShiPierceTests(unittest.TestCase):
    """择时破阵：按次掷骰（chance=1.0 程序化定义锁定幅度贡献）。"""

    def test_pierce_rate_contribution(self) -> None:
        from battle_arena.special_states import (
            SpecialStateDef,
            SpecialStateEffect,
            register_special_state_def,
        )

        register_special_state_def(
            SpecialStateDef(
                state_id="test_ze_shi_certain",
                name="测试择时必中",
                effects=(
                    SpecialStateEffect(
                        kind="pierce_on_damage", chance=1.0, rate=0.2
                    ),
                ),
                side="buff",
            )
        )
        doc = _load_doc()
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [_general("甲", speed=300)]},
                {"generals": [_general("敌1", speed=90)]},
            ],
            "skill_library": {},
            "special_states": doc["special_states"],
        }
        battle = build_battle(parse_config(config), seed=5)
        holder = _unit_id(battle, "甲")
        _apply_directly(battle, "test_ze_shi_certain", holder, holder)
        runtime = battle.systems.stage11_state_runtime
        pierce = runtime.defense_pierce_rate(battle.context, holder)
        self.assertAlmostEqual(
            pierce, 0.2, delta=0.001, msg="必中破阵应贡献 20% 无视防御"
        )
        # 未持有者无贡献。
        other = _unit_id(battle, "敌1")
        self.assertEqual(
            runtime.defense_pierce_rate(battle.context, other), 0.0
        )


if __name__ == "__main__":
    unittest.main()
