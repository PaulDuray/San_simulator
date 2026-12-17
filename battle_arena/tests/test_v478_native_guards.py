# -*- coding:utf-8 -*-
"""v4.78 守卫的历史用例集；v4.81 统一执行路径后守卫作废、用例反转为正向。

- 状态 / 治疗条目的未知键 → 仍然报错（v4.78 引入，保留）；
- 动作专属键（叠加 / 多候选 / 逐目标条件 / 治疗率公式 / 累计量加成 /
  final_rate / 特殊状态内联缩放）→ v4.81 起在简写里与动作同一段代码执行，
  解析全部通过（原 v4.78 守卫测试反转为正向）；
- 将门虎女 / 锦囊妙计 / 战前派发顺序 / 三处崩溃回归：与守卫无关，保留。
"""


from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena.config import ConfigError, parse_config, parse_skill_spec
from sgs_v2.battle_core.events import EventType

ROOT = Path(__file__).resolve().parents[1]


# ---------- 取条目 / 组阵容 ----------


def _entry(skill_id: str) -> dict:
    """读真实库里的条目（深拷贝）并补 id——测的就是入库后的数据。"""
    raw = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
    skill = json.loads(json.dumps(raw["skill_library"][skill_id]))
    skill["id"] = skill_id
    return skill


def _special_states() -> dict:
    raw = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
    return raw.get("special_states") or {}


def _general(name: str, position: str = "COMMANDER", **extra) -> dict:
    general = {
        "name": name, "position": position, "troops": 10000,
        "attack": 100, "defense": 100, "speed": 100, "intelligence": 100,
    }
    general.update(extra)
    return general


def _collect(battle, event_type) -> list:
    """订阅一类事件并在战后取回（必须在 run() 之前调用）。"""
    events: list = []
    battle.context.event_bus.subscribe(event_type, lambda e: events.append(e))
    return events


# ---------- 解析期守卫 ----------

# 各类"只有 JSON 动作路径执行"的状态写法：原生条目写了必须报错，动作里写了必须通过。
JSON_ONLY_STATES = [
    ({"state_id": "stun", "stack_mode": "instance", "max_stacks": 3}, "stack_mode"),
    ({"state_ids": ["stun", "silence"], "apply_type": "random"}, "state_ids"),
    (
        {"state_id": "heal_transfer", "rate": 0.3, "transfer_target": "SELF"},
        "transfer_target",
    ),
    ({"state_id": "stun", "target_names": ["张飞"]}, "target_names"),
    (
        {"state_id": "stun", "target_attribute_below_actor": "INTELLIGENCE"},
        "target_attribute_below_actor",
    ),
    (
        {
            "state_id": "arena_outgoing_up", "rate": 0.1,
            "rate_count": {"side": "ENEMY", "skill_types": ["COMMAND"]},
        },
        "rate_count",
    ),
    ({"state_id": "stun", "admission_group": "po_zhan"}, "admission_group"),
    (
        {
            "state_id": "stun", "chance": 0.5,
            "bonus": [{"source": "ADVANCEMENT", "amount": 0.02}],
        },
        "bonus",
    ),
]

# 定义带内联属性缩放的特殊状态（幅度按施加者武力冻结）。
SCALED_SPECIAL_STATES = {
    "test_scaled_up": {
        "name": "测试缩放增伤",
        "side": "buff",
        "effects": [
            {
                "kind": "damage_dealt_up", "rate": 0.1, "damage_type": "WEAPON",
                "rate_scaling_attribute": "ATTACK",
                "rate_scaling_a": 300, "rate_scaling_b": 300, "rate_scaling_c": 1,
            }
        ],
    }
}


class NativeEntryGuardTests(unittest.TestCase):
    """v4.81 统一执行路径：简写条目获得全部动作能力（旧 v4.78 守卫作废）。

    原生写法（apply_states / effects / prepare_effects / damages / recovery）
    在构建期翻译成动作、由动作执行器结算——动作专属键（叠加 / 多候选 /
    逐目标条件 / 治疗率公式 / 累计量加成 / final_rate / 特殊状态内联缩放）
    写进简写与写进 actions 完全同一段代码。未知键仍然报错。
    """

    @staticmethod
    def _skill(skill_type: str, **fields) -> dict:
        return {"id": "probe", "type": skill_type, "target": "SELF", **fields}

    def _assert_rejected(self, skill: dict, *fragments: str) -> None:
        with self.assertRaises(ConfigError) as caught:
            parse_skill_spec(skill, "$.skill")
        message = str(caught.exception)
        for fragment in fragments:
            self.assertIn(fragment, message)

    def test_unknown_state_key_rejected_on_both_paths(self) -> None:
        # 原生 apply_states
        self._assert_rejected(
            self._skill("PASSIVE", apply_states=[{"state_id": "stun", "durations": 2}]),
            "$.skill.apply_states[0]", "未知状态键：durations",
        )
        # JSON 动作同样拒绝（写错键名不会静默忽略）
        self._assert_rejected(
            self._skill(
                "PASSIVE",
                triggers=[{
                    "event": "PRE_BATTLE_SKILL", "chance": 1.0,
                    "actions": [{"type": "state", "state_id": "stun",
                                 "target": "SELF", "durations": 2}],
                }],
            ),
            "$.skill.triggers[0].actions[0]", "未知状态键：durations",
        )
        # 旧键先给出精确的改名提示，不会被"未知键"盖掉
        self._assert_rejected(
            self._skill("PASSIVE", apply_states=[{"state_id": "first_aid", "heal_rate": 0.5}]),
            "治疗率已改名 heal_coefficient",
        )

    def test_stack_group_on_state_entry_rejected_with_hint(self) -> None:
        # 状态条目上的 stack_group：v5.10 起 arena_* 增减伤支持（叠层
        # 归属组），其余状态仍拒绝（经天纬地 / 先登死士曾写了不生效）。
        self._assert_rejected(
            self._skill("PASSIVE", apply_states=[{"state_id": "stun", "stack_group": "g"}]),
            "只有 arena_* 增减伤状态支持 stack_group",
        )

    def test_unknown_recovery_key_rejected(self) -> None:
        self._assert_rejected(
            self._skill("ACTIVE", recovery={"amount": 100, "heal_coeficient": 0.5}),
            "$.skill.recovery[0]", "未知治疗键：heal_coeficient",
        )
        self._assert_rejected(
            self._skill(
                "ACTIVE",
                triggers=[{
                    "event": "ACTIVE_SKILL_AFTER", "chance": 1.0,
                    "actions": [{"type": "recovery", "target": "SELF",
                                 "amount": 100, "amount_bonus": 0.1}],
                }],
            ),
            "未知治疗键：amount_bonus",
        )

    def test_action_only_state_keys_now_parse_natively(self) -> None:
        # v4.81：这些键在简写里与 state 动作同一段代码执行——解析全部通过。
        for state, key in JSON_ONLY_STATES:
            with self.subTest(key=key):
                parse_skill_spec(
                    self._skill("PASSIVE", apply_states=[state]), "$.skill"
                )

    def test_same_keys_allowed_in_state_actions(self) -> None:
        # 同样的写法放进 actions 的 state 动作：全部通过
        for state, key in JSON_ONLY_STATES:
            with self.subTest(key=key):
                action = {"type": "state", "target": "SELF", **state}
                parse_skill_spec(self._skill("PASSIVE", actions=[action]), "$.skill")

    def test_removable_declaration_takes_effect_everywhere(self) -> None:
        # v4.81：removable 声明值直接生效，不再校验与战法类型推导一致。
        for skill_type, removable, extra in (
            ("PASSIVE", True, {}),
            ("ACTIVE", False, {}),
            ("ASSAULT", True, {}),
            ("COMMAND", False, {}),
            ("TROOP", True, {"required_troop_type": "SPEAR", "special_troop_id": "probe_troop"}),
            ("FORMATION", True, {"applicable_troop_types": ["SPEAR"]}),
        ):
            with self.subTest(skill_type=skill_type, removable=removable):
                spec = parse_skill_spec(
                    self._skill(
                        skill_type,
                        apply_states=[{"state_id": "stun", "removable": removable}],
                        **extra,
                    ),
                    "$.skill",
                )
                self.assertEqual(spec.states[0].removable, removable)

    def test_noop_stack_values_allowed_natively(self) -> None:
        parse_skill_spec(
            self._skill("PASSIVE", apply_states=[{
                "state_id": "stun", "stack_mode": "refresh", "refreshable": False,
            }]),
            "$.skill",
        )

    def test_action_only_damage_keys_now_parse_natively(self) -> None:
        cases = [
            ({"damage_type": "WEAPON", "coefficient": 1.0, "ignore_defense": True}, "ignore_defense"),
            ({"damage_type": "WEAPON", "coefficient": 1.0, "attacker_attribute": "INTELLIGENCE"}, "attacker_attribute"),
            ({"damage_type": "WEAPON", "coefficient": 1.0, "additive_damage": 100}, "additive_damage"),
            (
                {
                    "damage_type": "WEAPON", "coefficient": 1.0,
                    "coefficient_bonus": {"meter": "state_applied", "per_unit": 0.1, "state_id": "intimidation"},
                },
                "coefficient_bonus",
            ),
            # 只有 damage 动作支持的伤害类型：简写同样可用
            ({"damage_type": "ATTRIBUTELESS", "coefficient": 1.0}, "ATTRIBUTELESS"),
            # 属性差缩放：统一路径逐目标对照，不再退化
            (
                {"damage_type": "WEAPON", "coefficient": 1.0,
                 "scaling": {"attribute": "SPEED_DIFFERENCE", "a": 0, "b": 100, "c": 1}},
                "SPEED_DIFFERENCE",
            ),
        ]
        for damage, key in cases:
            with self.subTest(key=key):
                spec = parse_skill_spec(
                    self._skill("ACTIVE", damage=damage), "$.skill"
                )
                self.assertTrue(spec.damages)

    def test_recovery_formula_now_parses_natively(self) -> None:
        # v4.81：治疗率公式在简写里与 recovery 动作同一段代码。
        spec = parse_skill_spec(
            self._skill(
                "ACTIVE",
                recovery={"heal_coefficient": 0.5, "attribute": "INTELLIGENCE"},
            ),
            "$.skill",
        )
        self.assertEqual(spec.recoveries[0].heal_coefficient, 0.5)
        parse_skill_spec(self._skill("ACTIVE", recovery={"amount": 100}), "$.skill")

    def test_effects_and_prepare_effects_accept_action_keys(self) -> None:
        spec = parse_skill_spec(
            self._skill("ACTIVE", effects=[
                {"type": "damage", "damage_type": "WEAPON", "coefficient": 1.0},
                {"type": "state", "state_id": "stun", "stack_mode": "instance", "max_stacks": 2},
            ]),
            "$.skill",
        )
        self.assertEqual(spec.states[0].stack_mode, "instance")
        parse_skill_spec(
            self._skill(
                "ACTIVE", preparation="REQUIRED",
                damage={"type": "WEAPON", "coefficient": 1.0},
                prepare_effects=[{
                    "type": "damage", "damage_type": "WEAPON", "coefficient": 1.0,
                    "ignore_defense": True,
                }],
            ),
            "$.skill",
        )

    def test_final_rate_parses_on_both_paths(self) -> None:
        # v4.81：final_rate（逐效果最终增减伤）在 damage 动作里直接生效
        #（动作执行器写入 damage_rules 读取的同一通道），简写同样读取。
        parse_skill_spec(
            self._skill(
                "ACTIVE",
                triggers=[{
                    "event": "ACTIVE_SKILL_AFTER", "chance": 1.0,
                    "actions": [{"type": "damage", "target": "TRIGGER_TARGET",
                                 "damage_type": "WEAPON", "coefficient": 0.5, "final_rate": 0.1}],
                }],
            ),
            "$.skill",
        )
        spec = parse_skill_spec(
            self._skill("ACTIVE", damage={"damage_type": "WEAPON", "coefficient": 1.0, "final_rate": 0.1}),
            "$.skill",
        )
        self.assertEqual(spec.damages[0].final_rate, 0.1)

    def test_special_state_inline_scaling_parses_natively(self) -> None:
        def config(state_field: str) -> dict:
            skill = {"id": "probe", "type": "PASSIVE", "target": "SELF", state_field: [
                {"type": "state", "state_id": "test_scaled_up", "target": "SELF"}
                if state_field == "actions" else {"state_id": "test_scaled_up"},
            ]}
            return {
                "max_rounds": 1,
                "special_states": SCALED_SPECIAL_STATES,
                "skill_library": {"probe": skill},
                "teams": [
                    {"generals": [_general("甲", inherent_skill="probe")]},
                    {"generals": [_general("敌")]},
                ],
            }

        # v4.81：简写施加特殊状态时同样按施加者属性冻结内联缩放——解析通过。
        parse_config(config("apply_states"))
        parse_config(config("actions"))


# ---------- 将门虎女 ----------


def _hu_chen_applier(skill_id: str) -> dict:
    """每回合对同一个敌人施加 1 层虎嗔的探针主动（JSON 动作路径）。"""
    return {
        "id": skill_id, "type": "ACTIVE", "activation_chance": 1.0,
        "target": "SINGLE_DETERMINISTIC_ENEMY",
        "actions": [{
            "type": "state", "state_id": "hu_chen",
            "target": "SINGLE_DETERMINISTIC_ENEMY",
            "duration": 2, "stack_mode": "instance", "max_stacks": 3,
            "rate": 0.2, "rate_kind": "action_start_damage", "removable": True,
        }],
    }


class JiangMenHuNiangTests(unittest.TestCase):
    """真实条目：虎嗔经 group 的 state 动作施加，叠满 3 层触发结算。

    v4.79 起虎嗔 keep 模式：行动开始只结算未结算层、不移除；叠满需要同一
    回合内 3 次施加——这里两个探针主动先叠 2 层，关银屏（速度最慢）的
    将门虎女叠第 3 层，叠满立即结算（一击伤害率 0.6，管线再加虎嗔 0.9）。
    """

    def _battle(self, enemy: dict):
        skill = _entry("jiang_men_hu_niang")
        skill["activation_chance"] = 1.0      # 每回合必发动
        skill["target_count"] = 1             # 只打 1 人 → 与探针叠在同一目标
        config = parse_config({
            "max_rounds": 1, "seed": 5,
            "skill_library": {
                "jiang_men_hu_niang": skill,
                "hu_chen_fast": _hu_chen_applier("hu_chen_fast"),
                "hu_chen_slow": _hu_chen_applier("hu_chen_slow"),
            },
            "special_states": _special_states(),
            "teams": [
                {"generals": [
                    _general("关银屏", speed=100, defense=400,
                             inherent_skill="jiang_men_hu_niang"),
                    _general("甲二", "DEPUTY_1", speed=300, inherent_skill="hu_chen_fast"),
                    _general("甲三", "DEPUTY_2", speed=200, inherent_skill="hu_chen_slow"),
                ]},
                {"generals": [enemy]},
            ],
        })
        battle = build_battle(config, seed=5)
        collected = {
            name: _collect(battle, getattr(EventType, name))
            for name in ("DAMAGE_DEALT", "STATE_APPLIED", "STATE_REMOVED")
        }
        battle.run()
        return battle, collected

    @staticmethod
    def _settle_hits(events: dict) -> list:
        """叠满触发器的立即结算：一击 60%（v4.79：虎嗔 90% 由引擎伤害率
        加成另加，payload 为请求伤害率 0.6），来源战法是将门虎女且不来自状态。"""
        return [
            e for e in events["DAMAGE_DEALT"]
            if e.payload.get("source_skill_id") == "jiang_men_hu_niang"
            and e.payload.get("coefficient") == 0.6
            and e.payload.get("source_state_id") is None
        ]

    @staticmethod
    def _applied(events: dict, state_id: str) -> list:
        return [
            e for e in events["STATE_APPLIED"]
            if e.payload.get("state_id") == state_id
            and e.payload.get("source_skill_id") == "jiang_men_hu_niang"
        ]

    def test_three_stacks_settle_stun_buff_and_clear(self) -> None:
        _battle, events = self._battle(_general("敌", speed=10, defense=300))
        hu_chen = [
            e for e in events["STATE_APPLIED"]
            if e.payload.get("state_id") == "hu_chen"
        ]
        self.assertEqual(
            [e.payload.get("source_skill_id") for e in hu_chen],
            ["hu_chen_fast", "hu_chen_slow", "jiang_men_hu_niang"],
            "同一回合内叠满 3 层（第 3 层由将门虎女施加）",
        )
        # 叠满：立即结算一击（伤害率 0.6，持有者 3 层再加 90% → 实际 1.5）
        settles = self._settle_hits(events)
        self.assertEqual(len(settles), 1, "叠满 3 层应立即结算一次（伤害率 0.6 + 虎嗔 0.9）")
        self.assertEqual({(e.actor_id, e.target_id) for e in settles}, {("A1", "B1")})
        # 震慑目标、8% 增伤归自己
        stuns = self._applied(events, "stun")
        self.assertEqual([(e.round_no, e.target_id) for e in stuns], [(1, "B1")])
        buffs = self._applied(events, "arena_outgoing_up")
        self.assertEqual([(e.round_no, e.target_id) for e in buffs], [(1, "A1")])
        rate = buffs[0].payload["runtime_params"]["rate"]
        self.assertAlmostEqual(float(rate), 0.08, places=9)
        # 结算过的虎嗔被移除：持有者行动开始不再二次结算
        removed = [
            e for e in events["STATE_REMOVED"]
            if e.payload.get("state_id") == "hu_chen"
        ]
        self.assertEqual(len(removed), 3, "立即结算后应移除 3 层虎嗔")
        regular = [
            e for e in events["DAMAGE_DEALT"]
            if e.payload.get("source_state_id") == "hu_chen"
        ]
        self.assertEqual(regular, [], "已结算的虎嗔不应在行动开始再结算一次")

    def test_mirror_match_does_not_leak_to_enemy_owner(self) -> None:
        # 敌方关银屏也带将门虎女：我方叠满时，敌方不得得到 8% 增伤、更不能自己打自己
        _battle, events = self._battle(
            _general("敌方虎女", speed=10, defense=400, inherent_skill="jiang_men_hu_niang"),
        )
        buffs = self._applied(events, "arena_outgoing_up")
        self.assertEqual([e.target_id for e in buffs], ["A1"], "增伤只归叠满他人的那个关银屏")
        settles = self._settle_hits(events)
        self.assertTrue(settles, "我方叠满应结算")
        self.assertEqual({(e.actor_id, e.target_id) for e in settles}, {("A1", "B1")})
        self.assertEqual(
            [(e.round_no, e.target_id) for e in self._applied(events, "stun")], [(1, "B1")],
        )


# ---------- 行动开始结算与多目标伤害的健壮性 ----------


class ActionStartDamageSettleRobustnessTests(unittest.TestCase):
    """v4.78 冒烟 / 浸泡发现的三处原有崩溃（虎嗔两处在镜像关银屏阵容 60 种子
    复现 3 次、40 种子复现 18 次；层数伤害在随机阵容 812 场复现 2 次）。"""

    def _battle(self, team_a: list, team_b: list, skills: dict):
        config = parse_config({
            "max_rounds": 2, "seed": 5, "skill_library": skills,
            "special_states": _special_states(),
            "teams": [{"generals": team_a}, {"generals": team_b}],
        })
        battle = build_battle(config, seed=5)
        collected = {
            name: _collect(battle, getattr(EventType, name))
            for name in ("DAMAGE_DEALT", "STATE_APPLIED")
        }
        return battle, collected

    # 自我缴械的被动探针：让施加者只施加虎嗔、不用普攻打死持有者。
    SELF_DISARM = {
        "id": "self_disarm", "type": "PASSIVE", "target": "SELF",
        "triggers": [{
            "event": "PRE_BATTLE_SKILL", "chance": 1.0,
            "actions": [{"type": "state", "state_id": "disarm",
                         "target": "SELF", "duration": 99}],
        }],
    }

    def test_settle_killing_holder_does_not_raise(self) -> None:
        # 虎嗔结算伤害击杀持有者（主将阵亡 → 战斗结束清场）：不能再移除已清掉的实例
        battle, events = self._battle(
            [_general("施加者", speed=300, inherent_skill="hu_chen_only",
                      carried_skills=["self_disarm"])],
            [_general("敌主将", speed=100, troops=60)],
            {"hu_chen_only": _hu_chen_applier("hu_chen_only"),
             "self_disarm": self.SELF_DISARM},
        )
        battle.run()   # 修复前：KeyError: unknown state instance
        self.assertFalse(battle.context.get_unit("B1").is_alive)
        settles = [
            e for e in events["DAMAGE_DEALT"]
            if e.payload.get("source_state_id") == "hu_chen"
        ]
        self.assertEqual(len(settles), 1, "击杀持有者的那一次结算应照常打出")

    def test_settle_skipped_when_applier_is_dead(self) -> None:
        # 施加者先于持有者行动阵亡：结算跳过（与锦囊判定 / dot_penalty 同口径），不抛错
        battle, events = self._battle(
            [_general("主将", speed=50, defense=5000),
             _general("施加者", "DEPUTY_1", speed=300, troops=100,
                      inherent_skill="hu_chen_only")],
            [_general("敌主将", speed=100, defense=5000),
             _general("敌副将", "DEPUTY_1", speed=200, attack=3000,
                      inherent_skill="finisher")],
            {
                "hu_chen_only": _hu_chen_applier("hu_chen_only"),
                "finisher": {
                    "id": "finisher", "type": "ACTIVE", "activation_chance": 1.0,
                    "target": "SINGLE_LOWEST_TROOPS_ENEMY",
                    "actions": [{"type": "damage", "damage_type": "WEAPON",
                                 "coefficient": 3.0, "target": "SINGLE_LOWEST_TROOPS_ENEMY"}],
                },
            },
        )
        battle.run()   # 修复前：InvalidDamageParticipantError: damage source is dead
        self.assertFalse(battle.context.get_unit("A2").is_alive, "施加者应已被击杀")
        self.assertEqual(
            [e for e in events["DAMAGE_DEALT"]
             if e.payload.get("source_state_id") == "hu_chen"],
            [], "施加者已阵亡，虎嗔不再结算",
        )

    def test_stack_layer_damage_stops_after_finalization(self) -> None:
        # 江天长焰类层数伤害逐目标结算：打死敌方主将（判负锁存）后不再打下一个目标
        flame_giver = {
            "id": "flame_giver", "type": "PASSIVE", "target": "SELF",
            "triggers": [{
                "event": "PRE_BATTLE_SKILL", "chance": 1.0,
                "actions": [{"type": "state", "state_id": "chang_yan",
                             "target": "FIXED_ALL_ENEMIES", "duration": 99,
                             "stack_mode": "instance", "max_stacks": 5,
                             "removable": True}],
            }],
        }
        pyromaniac = {
            "id": "pyromaniac", "type": "PASSIVE", "target": "SELF",
            "triggers": [{
                "event": "ACTION_START_SKILLS", "chance": 1.0,
                "actions": [{
                    "type": "stack_layer_damage", "state_id": "chang_yan",
                    "layers_min": 1,
                    "damage": {"type": "STRATEGY", "coefficient": 50.0},
                    "target": "FIXED_ALL_ENEMIES",
                }],
            }],
        }
        battle, events = self._battle(
            [_general("纵火者", speed=300, inherent_skill="flame_giver",
                      carried_skills=["pyromaniac"])],
            [_general("敌主将", speed=100, troops=60),
             _general("敌副将", "DEPUTY_1", speed=90)],
            {"flame_giver": flame_giver, "pyromaniac": pyromaniac},
        )
        battle.run()   # 修复前：RuntimeError: Cannot admit new DamageInstance while termination state is FINALIZED
        self.assertFalse(battle.context.get_unit("B1").is_alive)
        hits = [
            e for e in events["DAMAGE_DEALT"]
            if e.payload.get("source_skill_id") == "pyromaniac"
        ]
        self.assertEqual([e.target_id for e in hits], ["B1"], "主将阵亡判负后不再结算下一个目标")
        self.assertEqual(battle.context.get_unit("B2").troops, 10000)


# ---------- 锦囊妙计 ----------


class JinNangMiaoJiTests(unittest.TestCase):
    """真实条目（原生 apply_states 施加锦囊）：主将治疗按来源智力计算。"""

    def _run(self, intelligence: float):
        config = parse_config({
            "max_rounds": 2, "seed": 7,
            "skill_library": {"jin_nang_miao_ji": _entry("jin_nang_miao_ji")},
            "teams": [
                {"generals": [
                    _general("主将", speed=300, intelligence=intelligence,
                             inherent_skill="jin_nang_miao_ji"),
                    _general("副将", "DEPUTY_1", speed=200, troops=6000),
                ]},
                {"generals": [_general("敌", speed=10, attack=600)]},
            ],
        })
        battle = build_battle(config, seed=7)
        battle.context.random.chance = lambda _p: True   # 奇偶判定必成功
        heals = _collect(battle, EventType.TROOPS_RECOVERED)
        source_troops: list[int] = []
        battle.context.event_bus.subscribe(
            EventType.UNIT_ACTION_STARTED,
            lambda e: source_troops.append(battle.context.get_unit("A1").troops)
            if e.actor_id == "A1" and e.round_no == 2 else None,
        )
        battle.run()
        jin_nang_heals = [
            e for e in heals if e.payload.get("source_state_id") == "jin_nang"
        ]
        return battle, jin_nang_heals, source_troops[0]

    def test_commander_heal_uses_source_intelligence(self) -> None:
        expected: dict[int, int] = {}
        for intelligence in (100, 500):
            with self.subTest(intelligence=intelligence):
                battle, heals, troops = self._run(intelligence)
                self.assertTrue(heals, "主将分支应治疗我军兵力最低单体")
                nominal = battle.systems.treatment_formula_system.calculate(
                    rate=1.0, source_troops=troops,
                    source_attribute=float(intelligence),
                ).nominal_recovery
                expected[intelligence] = int(nominal)
                self.assertEqual(heals[0].payload["base_recovery"], expected[intelligence])
        self.assertGreater(expected[500], expected[100], "治疗量应随来源智力提高")


# ---------- 战前触发器派发顺序 ----------


def _marker_passive(skill_id: str, state_id: str) -> dict:
    return {
        "id": skill_id, "type": "PASSIVE", "target": "SELF",
        "triggers": [{
            "event": "PRE_BATTLE_SKILL", "chance": 1.0,
            "actions": [{"type": "state", "state_id": state_id,
                         "target": "SELF", "duration": 99}],
        }],
    }


class PreBattleTriggerOrderTests(unittest.TestCase):
    """PRE_BATTLE_SKILL 触发器按战前速度顺序派发（v4.78 之前按注册顺序）。"""

    SKILLS = {
        "mark_evasion": _marker_passive("mark_evasion", "evasion"),
        "mark_first_strike": _marker_passive("mark_first_strike", "first_strike"),
        "mark_insight": _marker_passive("mark_insight", "insight"),
    }

    def _run(self, team_a: list, team_b: list):
        config = parse_config({
            "max_rounds": 1, "skill_library": self.SKILLS,
            "teams": [{"generals": team_a}, {"generals": team_b}],
        })
        battle = build_battle(config, seed=3)
        applied = _collect(battle, EventType.STATE_APPLIED)
        battle.run()
        order = [
            (e.payload.get("state_id"), e.target_id)
            for e in applied
            if e.payload.get("state_id") in ("evasion", "first_strike", "insight")
        ]
        return battle, order

    def test_faster_owner_dispatches_first_across_teams(self) -> None:
        # A 队主将速度 100、B 队副将速度 300：B 队的被动先派发（此前按注册顺序 A 队永远先）
        _battle, order = self._run(
            [_general("甲", speed=100, inherent_skill="mark_first_strike")],
            [_general("乙主", speed=50),
             _general("乙", "DEPUTY_1", speed=300, inherent_skill="mark_evasion")],
        )
        self.assertEqual(order, [("evasion", "B2"), ("first_strike", "A1")])

    def test_equal_speed_attacker_first_then_lineup_order(self) -> None:
        # 跨队同速：攻击方（第一支队伍）优先；队内主将 → 副将1
        _battle, order = self._run(
            [_general("甲", speed=100, inherent_skill="mark_first_strike"),
             _general("甲副", "DEPUTY_1", speed=100, inherent_skill="mark_insight")],
            [_general("乙", speed=100, inherent_skill="mark_evasion")],
        )
        self.assertEqual(
            order,
            [("first_strike", "A1"), ("insight", "A2"), ("evasion", "B1")],
        )

    def test_same_unit_keeps_registration_order(self) -> None:
        _battle, order = self._run(
            [_general("甲", speed=300, inherent_skill="mark_evasion",
                      carried_skills=["mark_first_strike", "mark_insight"])],
            [_general("乙", speed=50)],
        )
        self.assertEqual(order, [("evasion", "A1"), ("first_strike", "A1"), ("insight", "A1")])

    def test_attacker_metadata_and_equal_speed_native_passives(self) -> None:
        # 框架写入 attacker_team_id；跨队同速的原生被动不再在战前排序时抛 ValueError
        native = {
            "id": "native_passive", "type": "PASSIVE", "target": "SELF",
            "apply_states": [{"state_id": "first_strike", "duration": 99}],
        }
        config = parse_config({
            "max_rounds": 1, "skill_library": {"native_passive": native},
            "teams": [
                {"generals": [_general("甲", speed=100, inherent_skill="native_passive")]},
                {"generals": [_general("乙", speed=100, inherent_skill="native_passive")]},
            ],
        })
        battle = build_battle(config, seed=3)
        self.assertEqual(battle.context.metadata.get("attacker_team_id"), "A")
        battle.run()   # v4.78 之前：valid attacker_team_id metadata required for ...


if __name__ == "__main__":
    unittest.main()
