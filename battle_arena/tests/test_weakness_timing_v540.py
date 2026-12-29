# -*- coding:utf-8 -*-
"""v5.40 虚弱判定时机（用户 2026-12-29 裁决，逐字口径）。

- 「虚弱的判定时机在规避之后抵御之前。也就是一个 a 被虚弱，对 b 造成
  伤害，如果 b 规避失败，那么伤害就会被虚弱归 0 且不触发抵御。」
  （对所有伤害统一；施加时不判定虚弱）
- 结果形态沿用 v5.39：prevented=False、final_damage=0、
  zeroed_by_state_id="weakness"、不算规避、DAMAGE_DEALT 照发、
  附加动作照常执行、不消耗抵御层、不掷随机浮动。
- 必中、无来源伤害（铁索传递）、谋略概率免伤、一次性规避 consume_on_hit
  的既有语义不变。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import build_battle  # noqa: E402
from battle_arena.config import parse_config  # noqa: E402
from sgs_v2.battle_core.damage_system import (  # noqa: E402
    DamageRequest,
    DamageSourceType,
    DamageType,
)
from sgs_v2.battle_core.events import EventType  # noqa: E402
from sgs_v2.battle_core.stage11_state_params import (  # noqa: E402
    ResistanceStateParams,
    Stage11TimedFlagParams,
)

_SPECIAL = __import__("json").loads(
    (ROOT / "data" / "skills.json").read_text(encoding="utf-8")
)["special_states"]


def _g(name, speed=100, attack=200, defense=200, intelligence=200,
       troops=30000, **extra):
    base = {"name": name, "attack": attack, "defense": defense,
            "speed": speed, "intelligence": intelligence, "troops": troops}
    base.update(extra)
    return base


def _weak_probe(*, sid="weak_pre", block_probability=None, round_no=None):
    """给自身（施加者 a）上虚弱；可选失手概率。"""
    state = {"type": "state", "state_id": "weakness", "duration": 99,
             "target": "SELF", "removable": False}
    if block_probability is not None:
        state["block_probability"] = block_probability
    if round_no is None:
        return {
            "id": sid, "name": sid, "type": "COMMAND", "target": "SELF",
            "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                          "actions": [state]}],
        }
    return {
        "id": sid, "name": sid, "type": "COMMAND", "target": "SELF",
        "triggers": [{"event": "ROUND_START", "chance": 1.0,
                      "conditions": {"min_round": round_no,
                                     "max_round": round_no},
                      "actions": [state]}],
    }


def _barrier_probe(*, sid="barrier_pre", evade=0.0):
    """给自身（b）上抵御 + 规避（effect_chance = 规避概率，0 = 必失败）。"""
    return {
        "id": sid, "name": sid, "type": "COMMAND", "target": "SELF",
        "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                      "actions": [
                          {"type": "state", "state_id": "barrier",
                           "duration": 9, "target": "SELF",
                           "removable": True},
                          {"type": "state", "state_id": "evasion",
                           "effect_chance": evade, "duration": 9,
                           "target": "SELF", "removable": False},
                      ]}],
    }


def _strike(*, sid="strike", coefficient=1.0, damage_type="WEAPON",
            follow_up=None, round_no=1):
    """a 对 b 的一段确定性战法伤害（可选附加动作）。"""
    action = {"type": "damage", "damage_type": damage_type,
              "coefficient": coefficient,
              "target": "SINGLE_DETERMINISTIC_ENEMY"}
    if follow_up is not None:
        action["follow_up"] = [follow_up]
    return {
        "id": sid, "name": sid, "type": "COMMAND", "target": "SELF",
        "triggers": [{"event": "ROUND_START", "chance": 1.0,
                      "conditions": {"min_round": round_no,
                                     "max_round": round_no},
                      "actions": [action]}],
    }


def _battle(*, a_skills=(), b_skills=(), rounds=2, seed=5):
    skills = {}
    a_carried = []
    for skill in a_skills:
        skills[skill["id"]] = skill
        a_carried.append(skill["id"])
    b_carried = []
    for skill in b_skills:
        skills[skill["id"]] = skill
        b_carried.append(skill["id"])
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": skills,
        "special_states": _SPECIAL,
        "teams": [
            {"generals": [
                _g("A1", speed=300, position="COMMANDER",
                   carried_skills=a_carried),
            ]},
            {"generals": [
                _g("B1", speed=60, position="COMMANDER",
                   carried_skills=b_carried),
            ]},
        ],
    })
    return build_battle(config, seed=seed)


def _events(battle, name):
    return [e for e in battle.context.event_bus.history
            if e.event_type.name == name]


def _barrier_instances(battle):
    return battle.context.states.find(owner_id="B1", state_id="barrier")


def _barrier_consumed_events(battle):
    """战斗过程中（战终清场之前）的抵御消耗事件。"""
    return [
        e for e in _events(battle, "STATE_USE_CONSUMED")
        if (e.payload or {}).get("state_id") == "barrier"
    ]


def _barrier_zero_events(battle):
    return [e for e in _events(battle, "DAMAGE_DEALT")
            if (e.payload or {}).get("barrier_zero")]


class WeaknessAfterEvasionBeforeBarrierTests(unittest.TestCase):
    """规避 → 虚弱 → 抵御：规避失败才判虚弱；归零不消耗抵御层。"""

    def test_evasion_failed_zeroes_and_keeps_barrier(self) -> None:
        battle = _battle(
            a_skills=[_weak_probe(), _strike()],
            b_skills=[_barrier_probe(evade=0.0)],
        )
        battle.run()
        dealt = [
            e for e in _events(battle, "DAMAGE_DEALT")
            if (e.payload or {}).get("source_skill_id") == "strike"
        ]
        self.assertEqual(len(dealt), 1, "伤害事件应照常发布（虚弱归零不算规避）")
        payload = dealt[0].payload or {}
        self.assertEqual(int(payload.get("damage", -1)), 0,
                         f"规避失败后伤害应被虚弱归 0：{payload}")
        self.assertNotIn("barrier_zero", payload,
                         "归零发生在抵御段之前：不应带抵御标记")
        # 抵御层保留（未进入抵御段）：全程无抵御消耗事件。
        self.assertEqual(_barrier_consumed_events(battle), [],
                         "不应有任何抵御消耗事件")

    def test_evasion_succeeded_skips_weakness_and_keeps_barrier(self) -> None:
        battle = _battle(
            a_skills=[_weak_probe(), _strike()],
            b_skills=[_barrier_probe(evade=1.0)],
        )
        battle.run()
        dealt = [
            e for e in _events(battle, "DAMAGE_DEALT")
            if (e.payload or {}).get("source_skill_id") == "strike"
        ]
        self.assertEqual(dealt, [], "被规避的伤害不应发布 DAMAGE_DEALT")
        prevented = _events(battle, "DAMAGE_PREVENTED")
        self.assertTrue(prevented, "应发布 DAMAGE_PREVENTED（规避）")
        self.assertEqual(
            prevented[0].payload.get("reason_state_id"), "evasion",
            f"防止原因应为规避：{prevented[0].payload}")
        # 规避挡下的伤害不判虚弱、不消耗抵御。
        self.assertEqual(_barrier_consumed_events(battle), [])

    def test_zeroed_result_shape_via_direct_calculate(self) -> None:
        """直接调引擎：归零结果形态 = prevented=False、final_damage=0、
        zeroed_by_state_id="weakness"、不算规避。"""
        # 手动施加状态后直接调引擎（绕开战法流程）。
        battle = _battle()
        context = battle.context
        lifecycle = battle.systems.state_lifecycle_system
        lifecycle.apply(context, state_id="weakness", owner_id="A1",
                        source_id="A1",
                        runtime_params=Stage11TimedFlagParams())
        lifecycle.apply(context, state_id="barrier", owner_id="B1",
                        source_id="B1",
                        runtime_params=ResistanceStateParams())
        request = DamageRequest(
            source_id="A1", target_id="B1",
            damage_type=DamageType.WEAPON,
            source_type=DamageSourceType.SKILL,
            source_skill_id="strike",
        )
        result = battle.systems.damage_system.calculate(context, request)
        self.assertFalse(result.prevented, "虚弱归零不算规避")
        self.assertEqual(result.final_damage, 0)
        self.assertEqual(result.zeroed_by_state_id, "weakness")
        self.assertEqual(result.base_damage, 0,
                         "归零发生在伤害计算之前：base_damage 无计算值")

    def test_sourceless_damage_skips_weakness(self) -> None:
        """无来源伤害（铁索传递口径）不判虚弱：抵御照常消耗并抵挡。"""
        battle = _battle()
        context = battle.context
        lifecycle = battle.systems.state_lifecycle_system
        lifecycle.apply(context, state_id="weakness", owner_id="A1",
                        source_id="A1",
                        runtime_params=Stage11TimedFlagParams())
        request = DamageRequest(
            source_id="A1", target_id="B1",
            damage_type=DamageType.WEAPON,
            source_type=DamageSourceType.SKILL,
            sourceless=True,
        )
        result = battle.systems.damage_system.calculate(context, request)
        self.assertIsNone(result.zeroed_by_state_id,
                          "无来源伤害不判虚弱")
        self.assertFalse(result.prevented, "无抵御时无来源伤害照常落地")
        self.assertGreater(result.final_damage, 0)
        # 带抵御：无来源伤害抵御照常（消耗一层、伤害降为 0）。
        battle2 = _battle()
        context2 = battle2.context
        lifecycle2 = battle2.systems.state_lifecycle_system
        lifecycle2.apply(context2, state_id="weakness", owner_id="A1",
                         source_id="A1",
                         runtime_params=Stage11TimedFlagParams())
        lifecycle2.apply(context2, state_id="barrier", owner_id="B1",
                         source_id="B1",
                         runtime_params=ResistanceStateParams())
        request2 = DamageRequest(
            source_id="A1", target_id="B1",
            damage_type=DamageType.WEAPON,
            source_type=DamageSourceType.SKILL,
            sourceless=True,
        )
        result2 = battle2.systems.damage_system.calculate(context2, request2)
        self.assertTrue(result2.prevented, "无来源伤害的抵御照常生效")
        self.assertEqual(result2.prevented_by_state_id, "barrier")
        self.assertIsNone(result2.zeroed_by_state_id)


class WeaknessBlockProbabilityTests(unittest.TestCase):
    """带失手概率的虚弱：掷中归零（抵御层保留）、掷不中抵御照常生效。"""

    def test_probability_one_zeroes_and_keeps_barrier(self) -> None:
        battle = _battle(
            a_skills=[_weak_probe(block_probability=1.0), _strike()],
            b_skills=[_barrier_probe(evade=0.0)],
        )
        battle.run()
        self.assertEqual(_barrier_zero_events(battle), [])
        self.assertEqual(_barrier_consumed_events(battle), [])

    def test_probability_zero_lets_barrier_work(self) -> None:
        battle = _battle(
            a_skills=[_weak_probe(block_probability=0.0), _strike()],
            b_skills=[_barrier_probe(evade=0.0)],
        )
        battle.run()
        # 虚弱不归零 → 进入抵御段：抵御消耗一层、伤害降为 0（barrier_zero）。
        zeros = _barrier_zero_events(battle)
        self.assertEqual(len(zeros), 1, "抵御应照常把伤害降为 0")
        self.assertEqual(
            [e.payload.get("state_id") for e in _barrier_consumed_events(battle)],
            ["barrier"], "抵御层应恰好消耗 1 层")


class SureHitTests(unittest.TestCase):
    """必中语义不变：无视规避与抵御（抵御层照常消耗、伤害落地）。"""

    def test_sure_hit_consumes_barrier_and_lands(self) -> None:
        battle = _battle(
            a_skills=[
                _prebattle_state("sure_hit", sid="surehit_pre"),
                _strike(),
            ],
            b_skills=[_barrier_probe(evade=1.0)],
        )
        battle.run()
        dealt = [
            e for e in _events(battle, "DAMAGE_DEALT")
            if (e.payload or {}).get("source_skill_id") == "strike"
        ]
        self.assertEqual(len(dealt), 1)
        self.assertGreater(int(dealt[0].payload.get("damage", 0)), 0,
                           "必中无视规避与抵御：伤害应落地")
        consumed = [
            e for e in _events(battle, "STATE_USE_CONSUMED")
            if (e.payload or {}).get("state_id") == "barrier"
        ]
        self.assertEqual(len(consumed), 1, "必中下抵御层照常消耗")


def _prebattle_state(state_id, *, sid):
    return {
        "id": sid, "name": sid, "type": "COMMAND", "target": "SELF",
        "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                      "actions": [{"type": "state", "state_id": state_id,
                                   "duration": 9, "target": "SELF",
                                   "removable": False}]}],
    }


class DotAndSettleSameRuleTests(unittest.TestCase):
    """持续伤害跳伤与立即结算同口径：规避之后、抵御之前判虚弱。"""

    BURN = {
        "id": "burn_probe", "name": "灼烧探针", "type": "COMMAND",
        "target": "SELF",
        "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                      "actions": [{"type": "state", "state_id": "burn",
                                   "continuous_damage_coefficient": 1.0,
                                   "target": "FIXED_ALL_ENEMIES",
                                   "duration": 4, "removable": True}]}],
    }
    SETTLE = {
        "id": "settle_probe", "name": "结算探针", "type": "COMMAND",
        "target": "SELF",
        "triggers": [{"event": "ROUND_START", "chance": 1.0,
                      "conditions": {"min_round": 1, "max_round": 1},
                      "actions": [{"type": "settle_dot", "state_id": "burn",
                                   "target": "SINGLE_DETERMINISTIC_ENEMY"}]}],
    }

    def test_dot_tick_zeroed_by_weakness(self) -> None:
        # 施加（战前，施加不判虚弱）后施加者带虚弱：每一跳归零。
        battle = _battle(
            a_skills=[_weak_probe(), self.BURN],
            rounds=2,
        )
        battle.run()
        ticks = [
            e for e in _events(battle, "DAMAGE_DEALT")
            if (e.payload or {}).get("source_state_id") == "burn"
        ]
        self.assertTrue(ticks, "灼烧跳伤应照常走结算流程")
        for e in ticks:
            self.assertEqual(int((e.payload or {}).get("damage", -1)), 0,
                             f"施加者虚弱：跳伤应归零：{e.payload}")
            self.assertNotIn("barrier_zero", e.payload or {})

    def test_settle_zeroed_by_weakness(self) -> None:
        # 立即结算同口径：施加者被虚弱 → 结算伤害归 0，说明行照发。
        # 虚弱在第 1 回合 ROUND_START 由 A1（先注册先执行）施加，随后
        # 同回合 A2 的立即结算已被虚弱覆盖。
        settle_battle = self._settle_battle()
        settle_battle.run()
        settles = [
            e for e in _events(settle_battle, "DAMAGE_DEALT")
            if (e.payload or {}).get("source_state_id") == "burn"
            and getattr(e, "phase", None) == "ROUND_START"
        ]
        self.assertTrue(settles, "立即结算应照常执行（虚弱只影响数值）")
        for e in settles:
            self.assertEqual(int((e.payload or {}).get("damage", -1)), 0,
                             f"施加者虚弱：立即结算应归零：{e.payload}")
        notes = [
            e for e in _events(settle_battle, "BATTLE_NOTE")
            if "立即结算" in str((e.payload or {}).get("message", ""))
        ]
        self.assertTrue(notes, "归零也应出说明行")

    def _settle_battle(self):
        config = parse_config({
            "max_rounds": 2, "seed": 5,
            "skill_library": {
                "burn_probe": self.BURN, "settle_probe": self.SETTLE,
                "weak_r1": _weak_probe(round_no=1),
            },
            "special_states": _SPECIAL,
            "teams": [
                {"generals": [
                    _g("A1", speed=300, position="COMMANDER",
                       carried_skills=["weak_r1", "burn_probe"]),
                    _g("A2", speed=200, position="DEPUTY_1",
                       carried_skills=["settle_probe"]),
                ]},
                {"generals": [
                    _g("B1", speed=60, position="COMMANDER"),
                ]},
            ],
        })
        return build_battle(config, seed=5)


class FollowUpOnWeaknessZeroTests(unittest.TestCase):
    """虚弱归零后附加动作照常执行（prevented=False 口径不变）。"""

    def test_follow_up_executes_after_weakness_zero(self) -> None:
        follow_up_action = {
            "type": "state", "state_id": "arena_outgoing_up", "rate": 0.5,
            "duration": 2, "removable": False,
        }
        battle = _battle(
            a_skills=[_weak_probe(),
                      _strike(follow_up=follow_up_action)],
            rounds=2,
        )
        battle.run()
        dealt = [
            e for e in _events(battle, "DAMAGE_DEALT")
            if (e.payload or {}).get("source_skill_id") == "strike"
        ]
        self.assertEqual(len(dealt), 1)
        self.assertEqual(int(dealt[0].payload.get("damage", -1)), 0,
                         "虚弱应归零")
        applied = [
            e for e in _events(battle, "STATE_APPLIED")
            if (e.payload or {}).get("state_id") == "arena_outgoing_up"
            and e.target_id == "B1"
        ]
        self.assertTrue(applied,
                        "虚弱归零后附加动作应照常执行（状态落到目标 B1）")


class NormalDamageSameRuleTests(unittest.TestCase):
    """普通兵刃/谋略伤害同口径：普攻与战法伤害都在规避后、抵御前判虚弱。"""

    def test_strategy_skill_damage_zeroed_with_barrier_kept(self) -> None:
        battle = _battle(
            a_skills=[_weak_probe(),
                      _strike(damage_type="STRATEGY")],
            b_skills=[_barrier_probe(evade=0.0)],
        )
        battle.run()
        dealt = [
            e for e in _events(battle, "DAMAGE_DEALT")
            if (e.payload or {}).get("source_skill_id") == "strike"
        ]
        self.assertEqual(len(dealt), 1)
        self.assertEqual(int(dealt[0].payload.get("damage", -1)), 0)
        self.assertEqual(_barrier_consumed_events(battle), [],
                         "谋略伤害同口径：虚弱归零不消耗抵御层")

    def test_weakness_only_zeroes_holder_damage(self) -> None:
        # 虚弱只归零「持有者造成的伤害」：敌方（无虚弱）的还击伤害照常。
        enemy_strike = {
            "id": "enemy_strike", "name": "enemy_strike", "type": "COMMAND",
            "target": "SELF",
            "triggers": [{"event": "ROUND_START", "chance": 1.0,
                          "conditions": {"min_round": 1, "max_round": 1},
                          "actions": [{"type": "damage",
                                       "damage_type": "WEAPON",
                                       "coefficient": 0.5,
                                       "target": "SINGLE_DETERMINISTIC_ENEMY"}]}],
        }
        battle = _battle(
            a_skills=[_weak_probe()],
            b_skills=[enemy_strike],
        )
        battle.run()
        enemy_hits = [
            e for e in _events(battle, "DAMAGE_DEALT")
            if (e.payload or {}).get("source_skill_id") == "enemy_strike"
        ]
        self.assertTrue(enemy_hits)
        for e in enemy_hits:
            self.assertGreater(int((e.payload or {}).get("damage", 0)), 0,
                               f"无虚弱的敌方伤害不应归零：{e.payload}")


if __name__ == "__main__":
    unittest.main()
