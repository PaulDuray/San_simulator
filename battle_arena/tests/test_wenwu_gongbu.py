# -*- coding:utf-8 -*-
"""文武双全（满层授予）与功不唐捐（槽位过滤伤害提升 / 抗清除掷骰）回归。

- 文武双全：兵刃/谋略伤害叠武力/智力（max 5 层），武力满 5 层一次性获得
  倒戈 10%、智力满 5 层一次性获得攻心 10%（stack_group 层数条件）；
- 功不唐捐：gong_bu_boost（damage_dealt_up，skill_type=ACTIVE +
  skill_slot=INHERENT）只放大自带主动战法伤害；removable_roll 掷骰成功
  → 负面状态实例 removable=False，失败不更改，原本 false 的不判定；
  被伪报压制时规则不生效；
- 负值属性修饰归入减益分类（state_side 按符号判定，可被净化）。
"""

from __future__ import annotations

import json
import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config
from battle_arena.data_store import load_data_libraries
from battle_arena.active_skills import apply_cleanse_effects
from battle_arena.config import DispelSpec, parse_state_spec
from battle_arena.damage_rules import ArenaDamageRuleProvider
from battle_arena.removability import state_side
from sgs_v2.battle_core.damage_system import DamageRequest, DamageType, DamageSourceType
from sgs_v2.battle_core.state_modifiers import AttributeBonusParams
from sgs_v2.battle_core.state_instance import StateInstance


def _wenwu_skill() -> dict:
    return json.loads(json.dumps(load_data_libraries().skills["wen_wu_shuang_quan"]))


def _gongbu_skill(*, chance: float | None = None) -> dict:
    skill = json.loads(
        json.dumps(load_data_libraries().skills["gong_bu_tang_juan"])
    )
    if chance is not None:
        skill["removable_roll"]["chance"] = chance
    return skill


# 自带谋略主动战法（每次行动发动，无冷却），供文武智力叠层与槽位过滤验证。
_STRATEGY_ACTIVE_SKILL = {
    "id": "probe_strategy_active",
    "name": "谋略探针",
    "type": "ACTIVE",
    "activation_chance": 1.0,
    "target": "SINGLE_RANDOM_ENEMY",
    "actions": [
        {
            "type": "damage",
            "damage_type": "STRATEGY",
            "coefficient": 0.1,
        }
    ],
}

# 携带谋略主动战法：同样造成谋略伤害，但不自带槽（验证 INHERENT 过滤）。
_CARRIED_STRATEGY_SKILL = {
    "id": "probe_carried_strategy",
    "name": "携带谋略探针",
    "type": "ACTIVE",
    "activation_chance": 1.0,
    "target": "SINGLE_RANDOM_ENEMY",
    "actions": [
        {
            "type": "damage",
            "damage_type": "STRATEGY",
            "coefficient": 0.1,
        }
    ],
}

# 施加负面状态（weakness）的指挥战法：供伪报压制（COMMAND 类型会被
# 伪报压制）与 removable_roll 验证。
_DEBUFF_COMMAND_SKILL = {
    "id": "probe_debuff_command",
    "name": "指挥减益探针",
    "type": "COMMAND",
    "target": "SELF",
    "triggers": [
        {
            "event": "NORMAL_ATTACK_AFTER",
            "chance": 1.0,
            "conditions": {"subject_side": "TEAM"},
            "actions": [
                {
                    "type": "state",
                    "target": "FIXED_ALL_ENEMIES",
                    "state_id": "weakness",
                    "duration": 9,
                    "removable": True,
                }
            ],
        }
    ],
}

# 施加负面状态（weakness）的主动战法，供 removable_roll 验证。
# duration=1：第 2 回合为全新施加（refresh 路径不经过掷骰钩子）。
_DEBUFF_ACTIVE_SKILL = {
    "id": "probe_debuff_active",
    "name": "减益探针",
    "type": "ACTIVE",
    "activation_chance": 1.0,
    "target": "SINGLE_RANDOM_ENEMY",
    "actions": [
        {
            "type": "state",
            "state_id": "weakness",
            "duration": 1,
            "removable": True,
        }
    ],
}

# 施加增益（critical）的主动战法：验证 buff 不参与 removable_roll。
_BUFF_ACTIVE_SKILL = {
    "id": "probe_buff_active",
    "name": "增益探针",
    "type": "ACTIVE",
    "activation_chance": 1.0,
    "target": "SELF",
    "actions": [
        {
            "type": "state",
            "state_id": "critical",
            "duration": 2,
            "removable": True,
        }
    ],
}


def _battle(*, max_rounds: int, team_a: list[dict], skill_library: dict, seed: int = 1):
    config = parse_config(
        {
            "max_rounds": max_rounds,
            "skill_library": skill_library,
            # 特殊状态定义段（gong_bu_boost 等）：数据段需随配置注册。
            "special_states": load_data_libraries().special_states,
            "teams": [{"generals": team_a}, {"generals": [_general("乙")]}],
        }
    )
    battle = build_battle(config, seed=seed)
    battle.run()
    return battle


def _general(name: str, **extra) -> dict:
    general = {
        "name": name,
        "position": "COMMANDER",
        "troops": 100000,
        "attack": 100,
        "defense": 100,
        "speed": 100,
        "intelligence": 100,
    }
    general.update(extra)
    return general


def _applied_states(battle, state_id: str) -> list[dict]:
    return [
        event.payload
        for event in battle.context.event_bus.history
        if event.event_type.name == "STATE_APPLIED"
        and event.payload.get("state_id") == state_id
    ]


class WenWuShuangQuanTests(unittest.TestCase):
    """满层授予：武力满 5 层 → 倒戈 10%，智力满 5 层 → 攻心 10%。"""

    def _battle_with_wenwu(self, *, skill: dict, rounds: int = 6):
        # 甲自带谋略主动战法 + 携带文武双全：每回合普攻（兵刃）+ 主动谋略。
        return _battle(
            max_rounds=rounds,
            team_a=[
                _general(
                    "甲",
                    speed=200,
                    inherent_skill=_STRATEGY_ACTIVE_SKILL,
                    carried_skills=["wen_wu_shuang_quan"],
                )
            ],
            skill_library={
                "wen_wu_shuang_quan": skill,
                "probe_strategy_active": _STRATEGY_ACTIVE_SKILL,
            },
        )

    def test_full_attack_stacks_grant_weapon_lifesteal_once(self) -> None:
        battle = self._battle_with_wenwu(skill=_wenwu_skill())
        weapon_grants = _applied_states(battle, "weapon_lifesteal")
        self.assertEqual(len(weapon_grants), 1)
        # run() 结束后状态被 BATTLE_END 清场，可移除性从 payload 断言。
        self.assertIs(weapon_grants[0].get("removable"), False)
        ratio = (weapon_grants[0].get("runtime_params") or {}).get("ratio") or {}
        self.assertEqual(
            (ratio.get("numerator"), ratio.get("denominator")), (1, 10)
        )
        attack_stacks = [
            payload
            for payload in _applied_states(battle, "runtime_attribute_bonus")
            if (payload.get("runtime_params") or {}).get("stack_group")
            == "wenwu_att"
        ]
        self.assertGreaterEqual(len(attack_stacks), 5)

    def test_full_intelligence_stacks_grant_strategy_lifesteal_once(self) -> None:
        battle = self._battle_with_wenwu(skill=_wenwu_skill())
        strategy_grants = _applied_states(battle, "strategy_lifesteal")
        self.assertEqual(len(strategy_grants), 1)
        self.assertIs(strategy_grants[0].get("removable"), False)
        ratio = (strategy_grants[0].get("runtime_params") or {}).get("ratio") or {}
        self.assertEqual(
            (ratio.get("numerator"), ratio.get("denominator")), (1, 10)
        )

    def test_lifesteal_instances_are_nonremovable(self) -> None:
        battle = self._battle_with_wenwu(skill=_wenwu_skill())
        for state_id in ("weapon_lifesteal", "strategy_lifesteal"):
            grants = _applied_states(battle, state_id)
            self.assertEqual(len(grants), 1, state_id)
            self.assertIs(grants[0].get("removable"), False)


class RequirementBoostTests(unittest.TestCase):
    """arena_outgoing_up requirement=inherit_skill：只放大自带槽战法伤害。"""

    _BOOST_SKILL = {
        "id": "probe_requirement_boost",
        "name": "自带增伤探针",
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {
                "event": "PRE_BATTLE_SKILL",
                "chance": 1.0,
                "actions": [
                    {
                        "type": "state",
                        "target": "SELF",
                        "state_id": "arena_outgoing_up",
                        "rate": 0.2,
                        "requirement": "inherit_skill",
                        "duration": 99,
                        "removable": False,
                    }
                ],
            }
        ],
    }

    def _battle_with_two_skills(self):
        return _battle(
            max_rounds=1,
            team_a=[
                _general(
                    "甲",
                    inherent_skill=_STRATEGY_ACTIVE_SKILL,
                    carried_skills=["probe_carried_strategy"],
                )
            ],
            skill_library={
                "probe_strategy_active": _STRATEGY_ACTIVE_SKILL,
                "probe_carried_strategy": _CARRIED_STRATEGY_SKILL,
            },
        )

    @staticmethod
    def _provider_with_battle(battle):
        from battle_arena.damage_rules import ArenaDamageRuleProvider

        provider = ArenaDamageRuleProvider()
        provider.bind(battle.systems)
        return provider

    def _outgoing_increases(self, battle, request):
        items = self._provider_with_battle(battle)._modifier_contributions(
            battle.context, request
        )
        from battle_arena.damage_rules import (
            DamageModifierKind,
            DamageModifierPhase,
        )

        return [
            item
            for item in items
            if item.phase is DamageModifierPhase.OUTGOING
            and item.kind is DamageModifierKind.OUTGOING_INCREASE
        ]

    def _applied_requirement_params(self, battle) -> list[dict]:
        payloads = [
            event.payload
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("state_id") == "arena_outgoing_up"
            and event.payload.get("source_skill_id") == "probe_requirement_boost"
        ]
        return payloads

    def test_boost_state_applied_with_requirement(self) -> None:
        battle = _battle(
            max_rounds=1,
            team_a=[_general("甲", carried_skills=["probe_requirement_boost"])],
            skill_library={
                "probe_requirement_boost": self._BOOST_SKILL,
            },
        )
        payloads = self._applied_requirement_params(battle)
        self.assertEqual(len(payloads), 1)
        params = payloads[0].get("runtime_params") or {}
        self.assertEqual(params.get("requirement"), "inherit_skill")
        self.assertAlmostEqual(params.get("rate"), 0.2, places=6)

    def test_inherent_skill_damage_is_boosted(self) -> None:
        battle = self._battle_with_two_skills()
        # 预外施加 requirement 增伤状态到甲身上。
        from battle_arena.custom_skills import build_apply_state_effect

        state_spec = parse_state_spec(
            self._BOOST_SKILL["triggers"][0]["actions"][0], "$.probe"
        )
        effect = build_apply_state_effect(
            state_spec, owner_id="A1", source_id="A1",
            source_skill_id="probe_requirement_boost",
        )
        battle.systems.effect_executor.execute(battle.context, effect)

        inherent_request = DamageRequest(
            source_id="A1",
            target_id="B1",
            damage_type=DamageType.STRATEGY,
            source_type=DamageSourceType.SKILL,
            source_skill_id="probe_strategy_active",
        )
        self.assertEqual(len(self._outgoing_increases(battle, inherent_request)), 1)

    def test_carried_and_normal_attack_damage_not_boosted(self) -> None:
        battle = self._battle_with_two_skills()
        from battle_arena.custom_skills import build_apply_state_effect

        state_spec = parse_state_spec(
            self._BOOST_SKILL["triggers"][0]["actions"][0], "$.probe"
        )
        effect = build_apply_state_effect(
            state_spec, owner_id="A1", source_id="A1",
            source_skill_id="probe_requirement_boost",
        )
        battle.systems.effect_executor.execute(battle.context, effect)

        carried_request = DamageRequest(
            source_id="A1",
            target_id="B1",
            damage_type=DamageType.STRATEGY,
            source_type=DamageSourceType.SKILL,
            source_skill_id="probe_carried_strategy",
        )
        self.assertEqual(len(self._outgoing_increases(battle, carried_request)), 0)
        normal_request = DamageRequest(
            source_id="A1",
            target_id="B1",
            damage_type=DamageType.WEAPON,
            source_type=DamageSourceType.NORMAL_ATTACK,
        )
        self.assertEqual(len(self._outgoing_increases(battle, normal_request)), 0)


class RemovableRollTests(unittest.TestCase):
    """功不唐捐抗清除：掷骰成功 → removable=False，失败不更改。"""

    def _battle_with_gongbu(self, *, chance: float, extra_skill: dict | None = None):
        library = {"gong_bu_tang_juan": _gongbu_skill(chance=chance)}
        general = _general(
            "甲",
            speed=200,
            carried_skills=["gong_bu_tang_juan"],
        )
        if extra_skill is not None:
            library[extra_skill["id"]] = extra_skill
            general["inherent_skill"] = extra_skill
        return _battle(
            max_rounds=2,
            team_a=[general],
            skill_library=library,
        )

    def test_success_makes_applied_debuff_nonremovable(self) -> None:
        # 数据 min_round=2：第 1 回合不掷骰（removable True），第 2 回合起
        # 掷骰成功 → False。
        battle = self._battle_with_gongbu(chance=1.0, extra_skill=_DEBUFF_ACTIVE_SKILL)
        applied = [
            (event.round_no, event.payload)
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("state_id") == "weakness"
        ]
        self.assertTrue(applied)
        first_round = [p for round_no, p in applied if round_no == 1]
        second_round = [p for round_no, p in applied if round_no == 2]
        self.assertTrue(first_round)
        self.assertTrue(second_round)
        for payload in first_round:
            self.assertIs(payload.get("removable"), True)
        for payload in second_round:
            if payload.get("target_id") == "B1":
                self.assertIs(payload.get("removable"), False)

    def test_failure_keeps_removable(self) -> None:
        battle = self._battle_with_gongbu(chance=0.0, extra_skill=_DEBUFF_ACTIVE_SKILL)
        applied = _applied_states(battle, "weakness")
        self.assertTrue(applied)
        self.assertIs(applied[0].get("removable"), True)

    def test_buffs_are_not_rolled(self) -> None:
        battle = self._battle_with_gongbu(chance=1.0, extra_skill=_BUFF_ACTIVE_SKILL)
        applied = _applied_states(battle, "critical")
        self.assertTrue(applied)
        self.assertIs(applied[0].get("removable"), True)

    def test_suppressed_provider_skips_roll(self) -> None:
        # 伪报只压制指挥/被动战法：改用 COMMAND 减益战法验证。
        battle = self._battle_with_gongbu(
            chance=1.0, extra_skill=_DEBUFF_COMMAND_SKILL
        )
        from sgs_v2.battle_core.provider_identity import SkillProviderRef
        from sgs_v2.battle_core.skill_runtime import SkillSlot
        from sgs_v2.battle_core.provider_validity import ProviderValidityStatus

        context = battle.context
        provider = SkillProviderRef("A1", SkillSlot.INHERENT, "probe_debuff_command")
        self.assertTrue(
            battle.systems.provider_validity_policy.evaluate_provider(
                context, provider
            ).valid
        )
        lifecycle = battle.systems.state_lifecycle_system
        lifecycle.apply(
            context,
            state_id="false_report",
            owner_id="A1",
            source_id="B1",
            removable=True,
        )
        self.assertIs(
            battle.systems.provider_validity_policy.evaluate_provider(
                context, provider
            ).status,
            ProviderValidityStatus.SUPPRESSED,
        )
        # 直接执行一次负面状态施加（模拟战法施加路径）。
        from battle_arena.custom_skills import build_apply_state_effect

        spec = _DEBUFF_COMMAND_SKILL["triggers"][0]["actions"][0]
        state_spec = parse_state_spec(spec, "$.probe")
        effect = build_apply_state_effect(
            state_spec,
            owner_id="B1",
            source_id="A1",
            source_skill_id="probe_debuff_command",
        )
        battle.systems.effect_executor.execute(context, effect)
        fresh = [
            item
            for item in context.states.find(owner_id="B1", state_id="weakness")
            if item.removable
        ]
        self.assertEqual(len(fresh), 1)


class AttributeSideClassificationTests(unittest.TestCase):
    """负值属性修饰归入减益分类。"""

    def test_negative_attribute_bonus_is_debuff(self) -> None:
        self.assertEqual(
            state_side(
                "runtime_attribute_bonus",
                AttributeBonusParams("attack", -0.1, mode="percent"),
            ),
            "debuff",
        )
        self.assertEqual(
            state_side(
                "runtime_attribute_bonus",
                AttributeBonusParams("attack", 30),
            ),
            "buff",
        )
        self.assertIsNone(
            state_side(
                "runtime_attribute_bonus",
                AttributeBonusParams("attack", 0),
            )
        )

    def test_negative_attribute_bonus_is_cleansable(self) -> None:
        battle = _battle(
            max_rounds=1,
            team_a=[_general("甲", speed=200)],
            skill_library={},
        )
        context = battle.context
        instance = StateInstance(
            instance_id="probe_neg",
            state_id="runtime_attribute_bonus",
            owner_id="A1",
            source_id="B1",
            source_skill_id="probe_debuff",
            applied_round=1,
            applied_phase="ROUND_START",
            source_skill_type="ACTIVE",
            runtime_params=AttributeBonusParams("attack", -0.1, mode="percent"),
            removable=True,
        )
        context.states.add(instance)
        removed = apply_cleanse_effects(
            context,
            battle.systems,
            ["A1"],
            cleanse=DispelSpec(),
            dispeller_skill_type="ACTIVE",
        )
        self.assertIn("probe_neg", removed)


if __name__ == "__main__":
    unittest.main()
