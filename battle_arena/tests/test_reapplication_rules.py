# -*- coding:utf-8 -*-
"""状态重施规则（v4.62，2026-11-29 用户口径，依据《各种状态详细说明.md》）。

- 控制状态 / 不可叠加的功能状态：已持有（含失效中）时再施加一律无效
  （不延长、不换来源、不换参数，抵御不补次数）；
- 无效的施加不消耗施加概率掷骰、不过刚毅/洞察；
- 免疫按"同一份免疫名单"算同类，名单不同则并存；
- 战法描述特意声明（stack_mode / refreshable）时按声明覆盖默认规则；
- 属性状态：不同来源叠加、同来源刷新（同种 = 施加者 + 战法 + 属性 ×
  模式 × 方向 × stack_group）；新的先过刚毅/洞察，被挡则旧状态保留。

断言全部基于事件历史（战斗结束清场后查不到在场实例）。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import ConfigError, parse_config
from battle_arena.data_store import load_data_libraries


def _general(name, skills=(), pos="COMMANDER", speed=100):
    return {
        "name": name, "position": pos, "troops": 50000, "attack": 100,
        "defense": 100, "speed": speed, "intelligence": 100,
        "carried_skills": list(skills), "troop_type": "SPEAR",
        "aptitudes": {"SPEAR": "S"},
    }


def _skill(sid, actions, event="ROUND_START"):
    if isinstance(actions, dict):
        actions = [actions]
    return {
        "id": sid, "name": sid, "type": "PASSIVE", "target": "SELF",
        "triggers": [{"event": event, "chance": 1.0, "actions": actions}],
    }


def _state(state_id, target="SINGLE_RANDOM_ENEMY", duration=3, **extra):
    return {"type": "state", "state_id": state_id, "target": target,
            "duration": duration, "removable": True, **extra}


def _run(library, *, rounds=2, seed=1):
    config = parse_config({
        "max_rounds": rounds, "seed": seed, "skill_library": library,
        "teams": [
            {"generals": [_general("甲", ["a"], speed=300),
                          _general("乙", ["b"] if "b" in library else [],
                                   pos="DEPUTY_1", speed=200)]},
            {"generals": [_general("丙")]},
        ],
    })
    return build_battle(config, seed=seed)


def _events(battle, kind, state_id, target=None, reason=None):
    return [
        e for e in battle.context.event_bus.history
        if e.event_type.name == kind
        and (e.payload or {}).get("state_id") == state_id
        and (target is None or (e.target_id or (e.payload or {}).get("owner_id")) == target)
        and (reason is None or (e.payload or {}).get("reason") == reason)
    ]


class OnceStateTests(unittest.TestCase):
    """控制 / 功能状态：已持有则无效（不同来源、同来源一致）。"""

    def test_disarm_cross_source_rejected(self) -> None:
        battle = _run({"a": _skill("a", _state("disarm")),
                       "b": _skill("b", _state("disarm"))})
        battle.run()
        self.assertEqual(len(_events(battle, "STATE_APPLIED", "disarm")), 1)
        self.assertEqual(
            len(_events(battle, "STATE_APPLICATION_REJECTED", "disarm",
                        reason="REAPPLY_ALREADY_HELD")),
            3, "R1 乙 1 次 + R2 甲乙各 1 次",
        )
        self.assertEqual(
            len(_events(battle, "STATE_REFRESHED", "disarm")), 0,
            "不可刷新：不延长、不换来源",
        )

    def test_disarm_same_source_rejected(self) -> None:
        battle = _run({"a": _skill("a", _state("disarm"))})
        battle.run()
        self.assertEqual(len(_events(battle, "STATE_APPLIED", "disarm")), 1)
        self.assertEqual(
            len(_events(battle, "STATE_APPLICATION_REJECTED", "disarm",
                        reason="REAPPLY_ALREADY_HELD")), 1,
        )

    def test_suppressed_instance_still_counts_as_held(self) -> None:
        # 用户口径 2026-11-29：失效中（来源被伪报压制）的实例仍算已持有
        # ——查找实例不按有效性过滤。构造：R1 乙给丙缴械；R2 敌方伪报乙
        # （乙的实例失效、乙的触发器停发），甲（未被伪报）再施加缴械 →
        # 因丙身上仍有乙的（失效中）实例而判定无效。
        disarm_b = {"id": "b", "name": "b", "type": "PASSIVE", "target": "SELF",
                    "triggers": [{"event": "ROUND_START", "chance": 1.0, "actions": [
                        {"type": "state", "state_id": "disarm",
                         "target": "SINGLE_RANDOM_ENEMY", "duration": 9,
                         "removable": True}]}]}
        fr = {"id": "fr", "name": "伪报源", "type": "COMMAND", "target": "SELF",
              "triggers": [{"event": "ROUND_START", "chance": 1.0,
                            "conditions": {"min_round": 2}, "actions": [
                  {"type": "state", "state_id": "false_report",
                   "target": "SINGLE_RANDOM_ENEMY", "duration": 9,
                   "removable": True}]}]}
        a_delayed = {"id": "a", "name": "a", "type": "PASSIVE", "target": "SELF",
                     "triggers": [{"event": "ROUND_START", "chance": 1.0,
                                   "conditions": {"min_round": 2}, "actions": [
                         {"type": "state", "state_id": "disarm",
                          "target": "SINGLE_RANDOM_ENEMY", "duration": 9,
                          "removable": True}]}]}
        config = parse_config({
            "max_rounds": 2, "seed": 1,
            "skill_library": {"fr": fr, "a": a_delayed, "b": disarm_b},
            "teams": [
                {"generals": [_general("甲", ["a"], speed=300),
                              _general("乙", ["b"], pos="DEPUTY_1", speed=200)]},
                {"generals": [_general("丙", ["fr"])]},
            ],
        })
        battle = build_battle(config, seed=1)
        battle.run()
        self.assertEqual(len(_events(battle, "STATE_APPLIED", "disarm")), 1,
                         "R1 乙施加落地")
        self.assertGreaterEqual(
            len(_events(battle, "STATE_APPLICATION_REJECTED", "disarm",
                        reason="REAPPLY_ALREADY_HELD")), 1,
            "R2 甲的施加因乙的失效中实例而无效",
        )

    def test_barrier_not_refilled(self) -> None:
        # 抵御不补次数：两个来源各给主将 1 次抵御，已持有者的重复施加无效
        # （同一持有者至多 1 个抵御实例）。
        ally = {
            "id": "b", "name": "b", "type": "PASSIVE", "target": "SELF",
            "triggers": [{"event": "ROUND_START", "chance": 1.0, "actions": [
                {"type": "state", "state_id": "barrier",
                 "target": "SINGLE_RANDOM_ALLY", "duration": 3,
                 "removable": True}]}],
        }
        battle = _run({"a": _skill("a", _state("barrier", target="SELF")),
                       "b": ally})
        battle.run()
        per_owner: dict = {}
        for e in _events(battle, "STATE_APPLIED", "barrier"):
            per_owner[e.target_id] = per_owner.get(e.target_id, 0) + 1
        self.assertTrue(per_owner)
        self.assertTrue(all(n == 1 for n in per_owner.values()),
                        "同一持有者的第二次抵御施加无效")
        self.assertGreaterEqual(
            len(_events(battle, "STATE_APPLICATION_REJECTED", "barrier",
                        reason="REAPPLY_ALREADY_HELD")), 1,
        )

    def test_combo_not_refreshed(self) -> None:
        battle = _run({"a": _skill("a", _state("combo", target="SELF"))})
        battle.run()
        self.assertEqual(len(_events(battle, "STATE_REFRESHED", "combo")), 0)
        self.assertEqual(
            len(_events(battle, "STATE_APPLICATION_REJECTED", "combo",
                        reason="REAPPLY_ALREADY_HELD")), 1,
        )


class ImmunityTests(unittest.TestCase):
    @staticmethod
    def _immunity_skill(sid, immune):
        return {"id": sid, "name": sid, "type": "PASSIVE", "target": "SELF",
                "triggers": [{"event": "ROUND_START", "chance": 1.0, "actions": [
                    {"type": "state", "state_id": "immunity", "target": "SELF",
                     "duration": 9, "removable": False,
                     "immune_state": immune}]}]}

    def test_same_list_rejected(self) -> None:
        battle = _run({"a": self._immunity_skill("a", "burn")})
        battle.run()
        self.assertEqual(len(_events(battle, "STATE_APPLIED", "immunity")), 1)
        self.assertEqual(
            len(_events(battle, "STATE_APPLICATION_REJECTED", "immunity",
                        reason="REAPPLY_ALREADY_HELD")), 1,
            "同一份名单 → 同类 → 第二次无效",
        )

    def test_different_list_coexists(self) -> None:
        battle = _run({"a": self._immunity_skill("a", "burn"),
                       "b": self._immunity_skill("b", "stun")}, rounds=1)
        battle.run()
        self.assertEqual(len(_events(battle, "STATE_APPLIED", "immunity")), 2,
                         "名单不同 → 并存，各自拦截")
        self.assertEqual(
            len(_events(battle, "STATE_APPLICATION_REJECTED", "immunity")), 0,
        )


class DeclarationTests(unittest.TestCase):
    def test_evasion_undeclared_is_once(self) -> None:
        battle = _run({"a": _skill("a", _state("evasion", target="SELF",
                                               effect_chance=0.2))})
        battle.run()
        self.assertEqual(len(_events(battle, "STATE_APPLIED", "evasion")), 1)
        self.assertEqual(
            len(_events(battle, "STATE_APPLICATION_REJECTED", "evasion",
                        reason="REAPPLY_ALREADY_HELD")), 1,
        )

    def test_evasion_declared_instance_stacks(self) -> None:
        battle = _run({"a": _skill("a", _state("evasion", target="SELF",
                                               effect_chance=0.2,
                                               stack_mode="instance"))})
        battle.run()
        self.assertEqual(len(_events(battle, "STATE_APPLIED", "evasion")), 2)

    def test_refreshable_declaration_switches_to_refresh(self) -> None:
        battle = _run({"a": _skill("a", _state("combo", target="SELF",
                                               refreshable=True))})
        battle.run()
        self.assertEqual(len(_events(battle, "STATE_REFRESHED", "combo")), 1)
        self.assertEqual(
            len(_events(battle, "STATE_APPLICATION_REJECTED", "combo")), 0,
        )

    def test_real_data_stack_declarations(self) -> None:
        libraries = load_data_libraries()
        skills = libraries.skills
        self.assertEqual(skills["xian_deng_si_shi"]["triggers"][1]["actions"][0]
                         ["branches"][1]["actions"][0]["stack_mode"], "accumulate")
        self.assertEqual(skills["lin_wei_jiu_zhu"]["triggers"][0]["actions"][1]
                         ["actions"][0]["stack_mode"], "accumulate")
        self.assertEqual(skills["jing_tian_wei_di"]["triggers"][1]["actions"][0]
                         ["actions"][0]["stack_mode"], "instance")
        self.assertEqual(skills["xing_yun_bu_yu"]["triggers"][0]["actions"][0]
                         ["actions"][0]["actions"][1]["stack_mode"], "instance")
        self.assertNotIn(
            "stack_mode",
            skills["xian_zhen_tu_xi"]["triggers"][2]["actions"][1],
            "陷阵突袭不叠加（用户 2026-11-29 确认）",
        )
        self.assertNotIn(
            "max_stacks",
            skills["jie_fan_wei"]["triggers"][0]["actions"][0]["actions"][0],
            "解烦卫 max_stacks:1 已移除（等价覆盖）",
        )
        commander_branch = (
            skills["fu_wei_ding_qing"]["triggers"][0]["actions"][0]["branches"][0]
        )
        self.assertEqual(
            commander_branch["overrides"]["1"]["rate"], 0.42,
            "扶危定倾主将基础值 42%",
        )


class ParserValidationTests(unittest.TestCase):
    def test_max_stacks_requires_stack_mode(self) -> None:
        with self.assertRaises(ConfigError) as ctx:
            parse_config({
                "max_rounds": 1,
                "skill_library": {"bad": _skill(
                    "bad", _state("po_zhan", target="SELF", max_stacks=3))},
                "teams": [
                    {"generals": [_general("甲", skills=["bad"])]},
                    {"generals": [_general("乙", speed=10)]},
                ],
            })
        self.assertIn("stack_mode", str(ctx.exception))

    def test_refreshable_must_be_bool(self) -> None:
        with self.assertRaises(ConfigError):
            parse_config({
                "max_rounds": 1,
                "skill_library": {"bad": _skill(
                    "bad", _state("combo", target="SELF", refreshable="yes"))},
                "teams": [
                    {"generals": [_general("甲", skills=["bad"])]},
                    {"generals": [_general("乙", speed=10)]},
                ],
            })


class AttributeOverwriteTests(unittest.TestCase):
    def _attr(self, amount, **extra):
        return {"type": "attribute", "target": "SINGLE_RANDOM_ENEMY",
                "attribute": "attack", "amount": amount, "duration": 2,
                **extra}

    def _battle(self, actions, *, holder_gang_yi=False, rounds=3):
        library = {"a": _skill("a", actions)}
        defender = {"name": "丙", "position": "COMMANDER", "troops": 50000,
                    "attack": 100, "defense": 100, "speed": 10,
                    "intelligence": 100, "troop_type": "SPEAR",
                    "aptitudes": {"SPEAR": "S"}}
        if holder_gang_yi:
            defender["inherent_skill"] = {
                "id": "gy", "name": "gy", "type": "PASSIVE", "target": "SELF",
                "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                              "actions": [_state("gang_yi", target="SELF",
                                                 duration=99, removable=False,
                                                 effect_chance=1.0)]}],
            }
        config = parse_config({
            "max_rounds": rounds, "seed": 1, "skill_library": library,
            "teams": [
                {"generals": [_general("甲", ["a"], speed=300)]},
                {"generals": [defender]},
            ],
        })
        return build_battle(config, seed=1)

    def test_same_skill_same_kind_overwrites(self) -> None:
        battle = self._battle([self._attr(-30)])
        battle.run()
        self.assertEqual(
            len(_events(battle, "STATE_APPLIED", "runtime_attribute_bonus",
                        "B1")), 1,
        )
        self.assertEqual(
            len(_events(battle, "STATE_REFRESHED", "runtime_attribute_bonus",
                        "B1")), 2,
            "R2/R3 覆盖（刷新）而非叠加",
        )

    def test_different_skills_stack(self) -> None:
        library = {
            "a": _skill("a", self._attr(-30)),
            "b": _skill("b", self._attr(-40)),
        }
        config = parse_config({
            "max_rounds": 1, "seed": 1, "skill_library": library,
            "teams": [
                {"generals": [_general("甲", ["a"], speed=300),
                              _general("乙", ["b"], pos="DEPUTY_1", speed=200)]},
                {"generals": [_general("丙")]},
            ],
        })
        battle = build_battle(config, seed=1)
        battle.run()
        self.assertEqual(
            len(_events(battle, "STATE_APPLIED", "runtime_attribute_bonus")),
            2, "不同来源叠加",
        )

    def test_mode_and_sign_and_group_separate_kinds(self) -> None:
        actions = [
            self._attr(-30),
            self._attr(-0.2, mode="percent"),
            self._attr(30),
            self._attr(-30, stack_group="other"),
        ]
        battle = self._battle(actions, rounds=1)
        battle.run()
        self.assertEqual(
            len(_events(battle, "STATE_APPLIED", "runtime_attribute_bonus")),
            4, "固定值/百分比、增/减、不同 stack_group 互为不同种",
        )

    def test_gang_yi_blocks_new_keeps_old(self) -> None:
        battle = self._battle([self._attr(-30)], holder_gang_yi=True)
        battle.run()
        # 刚毅拦截 R1 的首次施加：全程无实例落地。
        self.assertEqual(
            len(_events(battle, "STATE_APPLIED", "runtime_attribute_bonus")),
            0,
        )
        self.assertEqual(
            len(_events(battle, "STATE_APPLICATION_REJECTED",
                        "runtime_attribute_bonus",
                        reason="GANG_YI_PROTECTION")), 3,
        )

    def test_refresh_keeps_declared_priority(self) -> None:
        actions = [dict(self._attr(-30), priority=1)]
        battle = self._battle(actions)
        battle.run()
        refreshed = _events(battle, "STATE_REFRESHED",
                            "runtime_attribute_bonus")
        self.assertEqual(len(refreshed), 2)
        self.assertTrue(all(
            (e.payload or {}).get("priority") in (None, "HIGH")
            for e in refreshed
        ))
        # 优先级字段进 payload（引擎 refresh 事件带 priority）；至少不能
        # 出现被重置回 NORMAL 的实例级证据——直接查事件负载。
        if refreshed and refreshed[-1].payload.get("priority") is not None:
            self.assertEqual(refreshed[-1].payload["priority"], "HIGH")

    def test_steal_overwrite_conserves(self) -> None:
        # v4.87 修正口径（用户澄清）：偷取默认**同来源覆盖刷新**（夺魂挟魄
        # 语义——"后偷覆盖先偷"，两侧对称）；只有动作声明 max_stacks（描述
        # 写明"可叠加"，如操权御衡）时获得侧才逐次叠加。
        actions = [{"type": "steal", "target": "SINGLE_RANDOM_ENEMY",
                    "attributes": ["attack"], "amount": 20, "duration": 2}]
        battle = self._battle(actions)
        battle.run()
        self.assertEqual(
            len(_events(battle, "STATE_APPLIED", "runtime_attribute_bonus",
                        "B1")), 1, "重复偷取同种属性覆盖",
        )
        self.assertEqual(
            len(_events(battle, "STATE_REFRESHED", "runtime_attribute_bonus",
                        "B1")), 2,
        )
        self.assertEqual(
            len(_events(battle, "STATE_APPLIED", "runtime_attribute_bonus",
                        "A1")), 1, "偷取方获得同样只覆盖一份（守恒）",
        )
        self.assertEqual(
            len(_events(battle, "STATE_REFRESHED", "runtime_attribute_bonus",
                        "B1")), 2,
        )


class PersistentUnchangedTests(unittest.TestCase):
    def test_burn_cross_source_still_overwrites(self) -> None:
        battle = _run({
            "a": _skill("a", dict(_state("burn"),
                                  continuous_damage_coefficient=0.5)),
            "b": _skill("b", dict(_state("burn"),
                                  continuous_damage_coefficient=0.5)),
        })
        battle.run()
        self.assertEqual(
            len(_events(battle, "STATE_APPLIED", "burn")), 1,
        )
        self.assertGreaterEqual(
            len(_events(battle, "STATE_REFRESHED", "burn")), 2,
            "持续性状态：新的覆盖旧的（引擎既有逻辑不变）",
        )


if __name__ == "__main__":
    unittest.main()
