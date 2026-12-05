# -*- coding:utf-8 -*-
"""通用特殊状态框架：注册 / 数值原语 / control 原语 / rate_kind / 分类。

- ``damage_taken_up`` / ``damage_dealt_up``：与 arena 增减伤同池线性叠加，按伤害类型匹配；
- ``attribute_up``（ALL / 单属性）：属性修正线性叠加；
- ``action_start_damage``：持有者行动开始按层求和结算一次伤害并移除实例；
- ``control``（DISARM / STUN / HEALING_BAN / SILENCE）：生效即禁用；
- ``rate_kind``：动作 rate 只覆盖指定 kind 的效果。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import StateSpec, parse_config
from battle_arena.custom_skills import _state_params
from battle_arena.special_states import (
    SpecialStateDef,
    SpecialStateEffect,
    register_special_state_def,
)
from battle_arena.removability import state_side
from sgs_v2.battle_core.events import EventType

CONTROL_TEST_STATES = {
    "test_disarm_st": {
        "name": "测试缴械",
        "side": "debuff",
        "effects": [{"kind": "control", "control_type": "DISARM"}],
    },
    "test_stun_st": {
        "name": "测试震慑",
        "side": "debuff",
        "effects": [{"kind": "control", "control_type": "STUN"}],
    },
    "test_heal_ban_st": {
        "name": "测试禁疗",
        "side": "debuff",
        "effects": [{"kind": "control", "control_type": "HEALING_BAN"}],
    },
    "test_silence_st": {
        "name": "测试技穷",
        "side": "debuff",
        "effects": [{"kind": "control", "control_type": "SILENCE"}],
    },
}


def _general(name, *, troops=100000, position="COMMANDER",
             speed=100, inherent=None, skills=None, attack=200,
             intelligence=200):
    general = {
        "name": name,
        "position": position,
        "troops": troops,
        "attack": attack,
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


def _collect(battle, event_type):
    events: list = []
    battle.context.event_bus.subscribe(event_type, events.append)
    return events


def _unit_id(battle, name):
    return next(
        u.unit_id for u in battle.context.units.values() if u.name == name
    )


class ChangYanDamageTakenTests(unittest.TestCase):
    """长焰：每层受到谋略伤害 +4%，线性叠加，兵刃不受影响。

    直接施加实例并调用伤害规则提供器断言贡献值（伤害公式含随机浮动，
    端到端比值断言会被噪声污染）。
    """

    def _battle_with_layers(self, layers):
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [_general("甲", speed=300)]},
                {"generals": [_general("敌1", speed=90)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        from battle_arena.custom_skills import build_apply_state_effect

        spec = StateSpec(
            state_id="chang_yan",
            expires_round=99,
            stack_mode="instance",
            max_stacks=50,
            removable=True,
        )
        holder = _unit_id(battle, "敌1")
        source = _unit_id(battle, "甲")
        for _ in range(layers):
            effect = build_apply_state_effect(
                spec, owner_id=holder, source_id=source,
                source_skill_id="probe",
            )
            battle.systems.effect_executor.execute(battle.context, effect)
        return battle, holder, source

    def _incoming_operands(self, battle, holder, source, damage_type):
        from sgs_v2.battle_core.damage_system import DamageRequest
        from sgs_v2.battle_core.enums import DamageSourceType

        request = DamageRequest(
            source_id=source,
            target_id=holder,
            damage_type=damage_type,
            source_type=DamageSourceType.SKILL,
        )
        collection = battle.systems.damage_rule_provider.collect(
            battle.context, request
        )
        return [
            float(item.operand)
            for item in collection.modifier_contributions
            if "special_taken" in (item.order_key or "")
        ]

    def test_strategy_scales_linearly_weapon_unaffected(self) -> None:
        from sgs_v2.battle_core.enums import DamageType

        battle, holder, source = self._battle_with_layers(layers=2)
        strategy_operands = self._incoming_operands(
            battle, holder, source, DamageType.STRATEGY
        )
        self.assertEqual(
            sorted(strategy_operands), [1.04, 1.04],
            "两层长焰 → 两条 1.04 的 INCOMING_INCREASE 贡献（线性叠加）",
        )
        weapon_operands = self._incoming_operands(
            battle, holder, source, DamageType.WEAPON
        )
        self.assertEqual(
            weapon_operands, [],
            "长焰只对谋略伤害生效，不产生兵刃贡献",
        )


class LongDanAttributeTests(unittest.TestCase):
    """龙胆：每层全属性 +7%（ALL 原语 → 属性修正线性叠加）。"""

    def test_attribute_up_all(self) -> None:
        from battle_arena.custom_skills import build_apply_state_effect

        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [
                    _general("甲", speed=300, attack=1000),
                ]},
                {"generals": [_general("敌1", speed=90)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        spec = StateSpec(
            state_id="long_dan",
            expires_round=99,
            stack_mode="instance",
            max_stacks=7,
            removable=False,
        )
        holder = _unit_id(battle, "甲")
        source = _unit_id(battle, "敌1")
        for _ in range(2):
            effect = build_apply_state_effect(
                spec, owner_id=holder, source_id=source,
                source_skill_id="probe",
            )
            battle.systems.effect_executor.execute(battle.context, effect)
        unit = battle.context.units[holder]
        attribute_system = battle.systems.attribute_system
        for attribute, base in (
            ("attack", 1000), ("defense", 100), ("speed", 300),
            ("intelligence", 200),
        ):
            value = attribute_system.get_attribute(
                battle.context, unit, attribute
            )
            self.assertAlmostEqual(
                value, base * 1.14, delta=1.0,
                msg=f"两层龙胆应使 {attribute} ×1.14",
            )


class HuChenSettleTests(unittest.TestCase):
    """虎嗔：行动开始按（未结算）层求和结算一次兵刃（v4.79 keep：不移除）。"""

    def test_settle_sums_layers_and_keeps(self) -> None:
        pregrant = {
            "id": "hc_pre", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "BATTLE_START", "chance": 1.0, "actions": [
                    {"type": "repeat", "min": 2, "max": 2, "actions": [
                        {"type": "state", "state_id": "hu_chen",
                         "target": "SELF", "duration": 99,
                         "stack_mode": "instance", "max_stacks": 3,
                         "removable": True},
                    ]},
                ]},
            ],
        }
        config = {
            "max_rounds": 2,
            "teams": [
                {"generals": [_general("甲", speed=300)]},
                {"generals": [
                    _general("敌1", speed=90, troops=1000000,
                             inherent=pregrant),
                ]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        dealt = _collect(battle, EventType.DAMAGE_DEALT)
        removed = _collect(battle, EventType.STATE_REMOVED)
        battle.run()
        holder = _unit_id(battle, "敌1")
        settles = [
            event for event in dealt
            if event.target_id == holder
            and event.payload.get("source_state_id") == "hu_chen"
        ]
        self.assertEqual(len(settles), 1, "两层虎嗔应合并结算一次")
        self.assertAlmostEqual(
            float(settles[0].payload.get("coefficient")), 0.4, delta=0.001,
            msg="两层虎嗔结算系数 = 2 × 20%（payload 为请求伤害率；"
                "持有者身上的伤害率加成另计，见 test_hu_chen_v479）",
        )
        # v4.79 keep 模式：结算后不移除（只打已结算标记），下一行动不再结算。
        hu_chen_removed = [
            event for event in removed
            if event.target_id == holder
            and event.payload.get("state_id") == "hu_chen"
        ]
        self.assertEqual(hu_chen_removed, [], "keep 模式结算后虎嗔不应被移除")

    def test_rate_kind_only_overrides_target_effect(self) -> None:
        """rate_kind：动作 rate 只覆盖指定 kind（受伤增加保持定义值）。"""

        register_special_state_def(
            SpecialStateDef(
                state_id="test_multi_st",
                name="测试多效果",
                effects=(
                    SpecialStateEffect(
                        kind="action_start_damage",
                        coefficient=0.20,
                    ),
                    SpecialStateEffect(kind="damage_taken_up", rate=0.3),
                ),
                side="debuff",
            )
        )
        spec = StateSpec(
            state_id="test_multi_st",
            expires_round=99,
            rate=0.2,
            rate_kind="action_start_damage",
        )
        params = _state_params(spec, "probe")
        effects = {
            effect.kind: (effect.coefficient if effect.kind == "action_start_damage" else effect.rate)
            for effect in params.special_effects
        }
        self.assertAlmostEqual(effects["action_start_damage"], 0.2)
        self.assertAlmostEqual(
            effects["damage_taken_up"], 0.3,
            msg="rate_kind 指向 action_start_damage 时受伤增加保持定义值",
        )
        # 无 rate_kind 时覆盖全部带 rate 的效果。
        params_all = _state_params(
            replace_rate_none(spec), "probe"
        )
        effects_all = {
            effect.kind: effect.rate
            for effect in params_all.special_effects
        }
        self.assertAlmostEqual(effects_all["damage_taken_up"], 0.2)


def replace_rate_none(spec):
    """返回 rate_kind 置空的同规格 StateSpec（测试辅助）。"""

    from dataclasses import replace

    return replace(spec, rate_kind=None)


class ControlPrimitiveTests(unittest.TestCase):
    """control 原语：生效即禁用（缴械/震慑/禁疗/技穷）。"""

    def _config(self, holder_inherent=None, holder_skills=None):
        return {
            "max_rounds": 2,
            "teams": [
                {"generals": [_general("甲", speed=300)]},
                {"generals": [
                    _general("敌1", speed=90,
                             inherent=holder_inherent,
                             skills=holder_skills),
                ]},
            ],
            "special_states": dict(CONTROL_TEST_STATES),
        }

    def _apply_special(self, state_id):
        return {
            "id": f"apply_{state_id}", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "BATTLE_START", "chance": 1.0, "actions": [
                    {"type": "state", "state_id": state_id,
                     "target": "SELF", "duration": 99, "removable": False},
                ]},
            ],
        }

    def test_special_disarm_blocks_normal_attack(self) -> None:
        battle = build_battle(
            parse_config(self._config(holder_inherent=self._apply_special(
                "test_disarm_st"))),
            seed=5,
        )
        blocked = _collect(battle, EventType.ACTION_BLOCKED)
        attacks = _collect(battle, EventType.NORMAL_ATTACK)
        battle.run()
        holder = _unit_id(battle, "敌1")
        holder_attacks = [
            event for event in attacks if event.actor_id == holder
        ]
        self.assertEqual(
            holder_attacks, [], "特殊缴械生效期间不应发起普攻",
        )
        self.assertTrue(
            any(event.actor_id == holder for event in blocked),
            "应发布 ACTION_BLOCKED",
        )

    def test_special_stun_blocks_natural_action(self) -> None:
        skill = {
            "id": "enemy_active", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SINGLE_RANDOM_ENEMY",
            "damages": [{"damage_type": "WEAPON", "coefficient": 0.05}],
        }
        battle = build_battle(
            parse_config(self._config(
                holder_inherent=self._apply_special("test_stun_st"),
                holder_skills=[skill],
            )),
            seed=5,
        )
        attacks = _collect(battle, EventType.NORMAL_ATTACK)
        battle.run()
        holder = _unit_id(battle, "敌1")
        holder_attacks = [
            event for event in attacks if event.actor_id == holder
        ]
        self.assertEqual(holder_attacks, [], "特殊震慑生效期间不应行动")

    def test_special_healing_ban_blocks_recovery(self) -> None:
        healer = {
            "id": "heal_probe", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "ACTION_START_SKILLS", "chance": 1.0,
                 "actions": [
                     {"type": "recovery", "heal_coefficient": 0.5,
                      "attribute": "INTELLIGENCE", "target": "SELF"},
                 ]},
            ],
        }
        battle = build_battle(
            parse_config(self._config(
                holder_inherent=self._apply_special("test_heal_ban_st"),
                holder_skills=[healer],
            )),
            seed=5,
        )
        prevented = _collect(battle, EventType.RECOVERY_PREVENTED)
        battle.run()
        holder = _unit_id(battle, "敌1")
        self.assertTrue(
            any(event.target_id == holder for event in prevented),
            "特殊禁疗生效期间治疗应被阻止",
        )

    def test_special_silence_denies_active_cast(self) -> None:
        skill = {
            "id": "enemy_active", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SINGLE_RANDOM_ENEMY",
            "damages": [{"damage_type": "WEAPON", "coefficient": 0.05}],
        }
        battle = build_battle(
            parse_config(self._config(
                holder_inherent=self._apply_special("test_silence_st"),
                holder_skills=[skill],
            )),
            seed=5,
        )
        battle.run()
        holder = _unit_id(battle, "敌1")
        casts = [
            record for record in battle.scheduler.records
            if record.actor_id == holder and record.skill_id == "enemy_active"
        ]
        self.assertTrue(casts, "应存在释放记录")
        self.assertTrue(
            all(record.status != "ACTIVATED" for record in casts),
            "特殊技穷生效期间主动战法不应成功发动",
        )


class ClassificationTests(unittest.TestCase):
    """增益/减益分类以定义 side 为准。"""

    def test_sides_follow_definitions(self) -> None:
        self.assertEqual(state_side("chang_yan"), "debuff")
        self.assertEqual(state_side("hu_chen"), "debuff")
        self.assertEqual(state_side("long_dan"), "buff")
        register_special_state_def(
            SpecialStateDef(
                state_id="test_side_st",
                name="测试分类",
                effects=(
                    SpecialStateEffect(
                        kind="control", control_type="DISARM"
                    ),
                ),
                side="debuff",
            )
        )
        self.assertEqual(state_side("test_side_st"), "debuff")


if __name__ == "__main__":
    unittest.main()
